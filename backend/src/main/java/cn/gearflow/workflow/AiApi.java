package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.net.InetAddress;
import java.net.URI;
import java.net.http.HttpClient;
import java.sql.Statement;
import java.time.Duration;
import java.util.*;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;

@RestController
@RequestMapping("/api")
class AiApi {
    private static final Logger log = LoggerFactory.getLogger(AiApi.class);

    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final AiPlanner planner;
    private final String defaultBaseUrl;
    private final String model;
    private final int dailyQuota;
    private final Set<String> allowedHosts;

    AiApi(Workflow wf, JdbcTemplate db, ObjectMapper json,
          @Value("${AI_BASE_URL:https://api.deepseek.com}") String baseUrl,
          @Value("${AI_MODEL:deepseek-chat}") String model,
          @Value("${AI_TIMEOUT_SECONDS:15}") int timeoutSeconds,
          @Value("${AI_DAILY_QUOTA:20}") int dailyQuota,
          @Value("${AI_ALLOWED_HOSTS:api.deepseek.com}") String allowedHostsCsv,
          @Value("${AI_CONNECT_TIMEOUT_SECONDS:5}") int connectTimeoutSeconds) {
        this.wf = wf;
        this.db = db;
        this.json = json;
        this.defaultBaseUrl = baseUrl == null || baseUrl.isBlank() ? "https://api.deepseek.com" : baseUrl.strip();
        this.model = model == null || model.isBlank() ? "deepseek-chat" : model.strip();
        this.dailyQuota = dailyQuota;
        this.allowedHosts = splitHosts(allowedHostsCsv);
        HttpClient http = HttpClient.newBuilder()
            .connectTimeout(Duration.ofSeconds(Math.max(1, Math.min(15, connectTimeoutSeconds))))
            .followRedirects(HttpClient.Redirect.NEVER)
            .build();
        this.planner = new AiPlanner(json, http, timeoutSeconds);
    }

    /**
     * UC-11 read-only suggestion gateway. The client must bring its own gateway
     * settings (api_key, optionally base_url / model); without a key the endpoint
     * refuses to run AI. The caller must be the equipment lead of a draft project
     * (BR-27 / CR-16), and the base_url is constrained to an https allowlist so a
     * client can never point the server at an internal address. Any runtime failure
     * degrades to the deterministic catalogue-only planner without blocking manual
     * selection, and the reserved quota row is always closed.
     */
    @PostMapping("/ai/suggestions")
    Object suggest(@RequestBody JsonNode body) {
        wf.actor();

        // 0. CR-16: system admins cannot create projects or act as equipment lead.
        if (wf.isAdmin()) {
            throw new ApiError(403, "FORBIDDEN", "系统管理员不能使用 AI 建议");
        }

        String rawDescription = Workflow.text(body, "description", 2000);
        String description = rawDescription.toLowerCase(Locale.ROOT);

        // 1. BYOK settings, validated before any quota is reserved.
        String apiKey = Workflow.optText(body, "api_key", 200);
        if (apiKey == null) {
            throw new ApiError(400, "AI_KEY_REQUIRED", "未配置 AI API Key，请先在「API 设置」中填写");
        }
        if (!isVisibleAscii(apiKey)) {
            throw new ApiError(400, "FORM_INVALID", "AI API Key 含非法字符");
        }
        String baseUrl = Workflow.optText(body, "base_url", 500);
        String requestModel = Workflow.optText(body, "model", 64);
        URI endpoint = resolveEndpoint(baseUrl != null ? baseUrl : defaultBaseUrl);

        // 2. UC-11 gate: when a project is named, the caller must be its equipment lead
        //    and the project must be in an editable state (draft / append / pending edit).
        //    Omitted project_id means a brand-new project form still being filled in.
        String projectId = Workflow.optText(body, "project_id", 64);
        if (projectId != null) {
            Map<String,Object> project = wf.project(projectId);
            wf.requireLead(project);
            if (!Set.of("draft", "active", "pending_approval")
                    .contains(project.get("project_status").toString())) {
                throw new ApiError(409, "PROJECT_STATE_INVALID", "当前项目状态不可生成 AI 建议");
            }
        }

        List<Map<String,Object>> types = db.queryForList("""
            SELECT type_id,category_code,name,model,structured_specs,spec_revision
            FROM equipment_type ORDER BY category_code,type_id
            """);
        if (types.isEmpty()) {
            Map<String,Object> out = new LinkedHashMap<>();
            out.put("suggestions", List.of());
            out.put("degraded", true);
            out.put("degrade_reason", "器材目录为空，请先由器材管理员建档");
            return out;
        }

        // 3. Quota: check and reserve atomically in one short transaction.
        String userId = wf.uid();
        long callId = reserveCall(userId, requestModel != null ? requestModel : model);

        long started = System.nanoTime();
        try {
            List<Map<String,Object>> picks = planner.suggest(rawDescription, types,
                apiKey, endpoint, requestModel != null ? requestModel : model);
            finishCall(callId, "success", 200, elapsedMs(started));
            return response(picks, false, null, quotaRemaining(userId));
        } catch (AiPlanner.PlanFailure failure) {
            finishCall(callId, failure.outcome, failure.httpStatus, elapsedMs(started));
            List<Map<String,Object>> fallback = deterministic(description, types);
            return response(fallback, true, failure.degradeReason, quotaRemaining(userId));
        } catch (RuntimeException e) {
            // Unexpected transport/config bug: never leave a dangling `pending` row or
            // surface a 500 — close the reservation and degrade to the local planner.
            log.warn("AI suggestion failed unexpectedly", e);
            finishCall(callId, "error", null, elapsedMs(started));
            List<Map<String,Object>> fallback = deterministic(description, types);
            return response(fallback, true, "AI 服务暂不可用，已降级为本地目录推荐，请人工核对", quotaRemaining(userId));
        }
    }

    private static Set<String> splitHosts(String csv) {
        Set<String> hosts = new HashSet<>();
        if (csv != null) {
            for (String part : csv.split(",")) {
                String host = part.trim().toLowerCase(Locale.ROOT);
                if (!host.isEmpty()) hosts.add(host);
            }
        }
        return hosts;
    }

    private URI resolveEndpoint(String baseUrl) {
        String base = baseUrl.strip();
        if (base.endsWith("/")) base = base.substring(0, base.length() - 1);
        URI uri;
        try {
            uri = URI.create(base.endsWith("/chat/completions") ? base : base + "/chat/completions");
        } catch (IllegalArgumentException e) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址不合法，请检查 Base URL");
        }
        if (!"https".equalsIgnoreCase(uri.getScheme())) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址必须使用 HTTPS");
        }
        if (uri.getUserInfo() != null || uri.getQuery() != null || uri.getFragment() != null) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址不得包含用户信息、查询参数或片段");
        }
        if (uri.getPort() != -1 && uri.getPort() != 443) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址只能使用标准 HTTPS 端口");
        }
        String host = uri.getHost();
        if (host == null || host.isBlank()) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址缺少主机名");
        }
        String lowered = host.toLowerCase(Locale.ROOT);
        if (!allowedHosts.contains(lowered) || isUnsafeLiteralIp(lowered)) {
            throw new ApiError(400, "FORM_INVALID", "AI 接口地址不在允许的范围内");
        }
        return uri;
    }

    /** Visible ASCII (0x21..0x7E) only, so it is always safe as an HTTP header value. */
    private static boolean isVisibleAscii(String value) {
        for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c < 0x21 || c > 0x7E) return false;
        }
        return true;
    }

    /** Reject a literal IP that is loopback/private/link-local; hostnames rely on the allowlist. */
    private static boolean isUnsafeLiteralIp(String host) {
        if (!isLiteralIp(host)) return false;
        try {
            InetAddress address = InetAddress.getByName(host);
            return address.isAnyLocalAddress() || address.isLoopbackAddress()
                || address.isLinkLocalAddress() || address.isSiteLocalAddress();
        } catch (Exception e) {
            return true;
        }
    }

    private static boolean isLiteralIp(String host) {
        if (host.indexOf(':') >= 0) return true;
        String[] parts = host.split("\\.");
        if (parts.length != 4) return false;
        for (String part : parts) {
            if (!part.matches("[0-9]{1,3}")) return false;
        }
        return true;
    }

    private Map<String,Object> response(List<Map<String,Object>> suggestions, boolean degraded,
                                        String degradeReason, Long quotaRemaining) {
        Map<String,Object> out = new LinkedHashMap<>();
        out.put("suggestions", suggestions);
        out.put("degraded", degraded);
        if (degradeReason != null) out.put("degrade_reason", degradeReason);
        if (quotaRemaining != null) out.put("quota_remaining", quotaRemaining);
        return out;
    }

    // ------------------------------------------------------------ quota & log

    private long dailyUsage(String userId) {
        Long count = db.queryForObject("""
            SELECT COUNT(*) FROM ai_call_log WHERE user_id=? AND created_at >= CURDATE()
            """, Long.class, userId);
        return count == null ? 0 : count;
    }

    /**
     * Checks the daily quota and reserves a call row in a single short transaction:
     * the account row lock serialises concurrent requests for the same user, so two
     * in-flight calls cannot both pass the check (§4.5.6 TOCTOU). The external HTTP
     * call happens only after this transaction commits.
     */
    private long reserveCall(String userId, String model) {
        return wf.inTx(() -> {
            db.queryForList("SELECT user_id FROM account WHERE user_id=? FOR UPDATE", userId);
            if (dailyQuota > 0 && dailyUsage(userId) >= dailyQuota) {
                throw new ApiError(429, "AI_QUOTA_EXCEEDED", "今日 AI 建议次数已达上限，请手动选择器材或明天再试");
            }
            var keys = new GeneratedKeyHolder();
            db.update(connection -> {
                var ps = connection.prepareStatement(
                    "INSERT INTO ai_call_log(user_id,model,outcome) VALUES(?,?, 'pending')",
                    Statement.RETURN_GENERATED_KEYS);
                ps.setString(1, userId);
                ps.setString(2, model);
                return ps;
            }, keys);
            Number key = keys.getKey();
            return key == null ? 0L : key.longValue();
        });
    }

    private void finishCall(long callId, String outcome, Integer httpStatus, int latencyMs) {
        try {
            db.update("UPDATE ai_call_log SET outcome=?, http_status=?, latency_ms=? WHERE call_id=?",
                outcome, httpStatus, latencyMs, callId);
        } catch (RuntimeException e) {
            // Logging failure must not discard an otherwise valid suggestion result.
            log.warn("failed to update ai_call_log outcome");
        }
    }

    private int elapsedMs(long startedNanos) {
        long ms = (System.nanoTime() - startedNanos) / 1_000_000;
        return (int) Math.min(Integer.MAX_VALUE, ms);
    }

    private Long quotaRemaining(String userId) {
        if (dailyQuota <= 0) return null;
        return Math.max(0L, dailyQuota - dailyUsage(userId));
    }

    // ------------------------------------------------- deterministic planner

    /**
     * Deterministic, catalogue-only planner (UC-11). It never invents model ids:
     * every suggestion is resolved against equipment_type, and `matched` records
     * whether the catalogue actually contains the category (BR-27). Compatibility
     * keeps `unknown` rows so the front-end adoption gate treats them identically to
     * the LLM path.
     */
    private List<Map<String,Object>> deterministic(String description, List<Map<String,Object>> types) {
        List<Map<String,Object>> picks = new ArrayList<>();
        boolean night = description.contains("夜") || description.contains("灯")
            || description.contains("暗");
        boolean interview = description.contains("访谈") || description.contains("采访")
            || description.contains("人声") || description.contains("口播");
        boolean motion = description.contains("运动") || description.contains("远")
            || description.contains("长焦") || description.contains("舞台");
        boolean stable = description.contains("稳定") || description.contains("三脚架")
            || description.contains("固定");

        add(picks, types, "CAM", 1, "主机位：适配多数拍摄场景");
        add(picks, types, "LGT", 1, night ? "夜景补光：可调色温灯体" : "室内补光：标准灯体");
        if (interview) add(picks, types, "AUD", 1, "人物收音：无线领夹");
        add(picks, types, "LEN", 1, motion ? "远摄机位：覆盖运动与舞台" : "标准变焦：覆盖中近景与空镜");
        if (stable) add(picks, types, "SUP", 1, "支撑：液压云台三脚架");
        add(picks, types, "BAT", 2, "防漏配件：按机身数量配双电");
        add(picks, types, "DAT", 2, "防漏配件：高速存储卡");
        AiPlanner.enrichCompatibility(picks, types, json, true);
        return picks;
    }

    private void add(List<Map<String,Object>> picks, List<Map<String,Object>> types,
                     String category, int quantity, String reason) {
        Map<String,Object> type = types.stream()
            .filter(item -> category.equals(item.get("category_code").toString()))
            .findFirst().orElse(null);
        if (type == null) return;
        Map<String,Object> pick = new LinkedHashMap<>();
        pick.put("suggestion_id", "SUG-" + String.format("%02d", picks.size() + 1));
        pick.put("type_id", type.get("type_id"));
        pick.put("type_name", type.get("name"));
        pick.put("category_code", type.get("category_code"));
        pick.put("quantity", quantity);
        pick.put("reason", reason);
        pick.put("matched", true);
        picks.add(pick);
    }
}
