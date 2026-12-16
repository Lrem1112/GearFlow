package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.sql.Statement;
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
    private final String defaultBaseUrl;
    private final String model;
    private final int timeoutSeconds;
    private final int dailyQuota;

    AiApi(Workflow wf, JdbcTemplate db, ObjectMapper json,
          @Value("${AI_BASE_URL:https://api.deepseek.com}") String baseUrl,
          @Value("${AI_MODEL:deepseek-chat}") String model,
          @Value("${AI_TIMEOUT_SECONDS:15}") int timeoutSeconds,
          @Value("${AI_DAILY_QUOTA:20}") int dailyQuota) {
        this.wf = wf;
        this.db = db;
        this.json = json;
        this.defaultBaseUrl = baseUrl;
        this.model = model == null || model.isBlank() ? "deepseek-chat" : model.strip();
        this.timeoutSeconds = timeoutSeconds;
        this.dailyQuota = dailyQuota;
    }

    /**
     * UC-11 read-only suggestion gateway. The client must bring its own gateway
     * settings (api_key, optionally base_url / model); without a key the endpoint
     * refuses to run AI. Any runtime failure degrades to the deterministic
     * catalogue-only planner without blocking manual selection.
     */
    @PostMapping("/ai/suggestions")
    Object suggest(@RequestBody JsonNode body) {
        wf.actor();
        String rawDescription = Workflow.text(body, "description", 2000);
        String description = rawDescription.toLowerCase(Locale.ROOT);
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
        String apiKey = optText(body, "api_key", 200);
        if (apiKey == null) {
            throw new ApiError(400, "AI_KEY_REQUIRED", "未配置 AI API Key，请先在「API 设置」中填写");
        }
        String baseUrl = optText(body, "base_url", 500);
        String requestModel = optText(body, "model", 100);
        AiPlanner planner = resolvePlanner(apiKey,
            baseUrl != null ? baseUrl : defaultBaseUrl,
            requestModel != null ? requestModel : model);
        if (planner == null) {
            throw new ApiError(400, "AI_KEY_REQUIRED", "AI 配置无效，请检查 API Key、接口地址与模型名称");
        }
        String userId = wf.uid();
        if (dailyQuota > 0 && dailyUsage(userId) >= dailyQuota) {
            throw new ApiError(429, "AI_QUOTA_EXCEEDED", "今日 AI 建议次数已达上限，请手动选择器材或明天再试");
        }
        long callId = reserveCall(userId);
        long started = System.nanoTime();
        try {
            List<Map<String,Object>> picks = planner.suggest(rawDescription, types);
            finishCall(callId, "success", 200, elapsedMs(started));
            return response(picks, false, null, quotaRemaining(userId));
        } catch (AiPlanner.PlanFailure failure) {
            finishCall(callId, failure.outcome, failure.httpStatus, elapsedMs(started));
            List<Map<String,Object>> fallback = deterministic(description, types);
            return response(fallback, true, failure.degradeReason, quotaRemaining(userId));
        }
    }

    private AiPlanner resolvePlanner(String apiKey, String baseUrl, String model) {
        if (apiKey == null || apiKey.isBlank()) return null;
        try {
            return new AiPlanner(json, apiKey, baseUrl, model, timeoutSeconds);
        } catch (RuntimeException e) {
            // Misconfiguration must never block manual selection; keep the local planner.
            log.warn("AI settings are invalid; falling back to the local catalogue planner");
            return null;
        }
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

    private static String optText(JsonNode body, String field, int limit) {
        JsonNode value = body.path(field);
        if (!value.isString()) return null;
        String text = value.asString().strip();
        return text.isEmpty() || text.length() > limit ? null : text;
    }

    private long dailyUsage(String userId) {
        Long count = db.queryForObject("""
            SELECT COUNT(*) FROM ai_call_log WHERE user_id=? AND created_at >= CURDATE()
            """, Long.class, userId);
        return count == null ? 0 : count;
    }

    private long reserveCall(String userId) {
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
     * whether the catalogue actually contains the category (BR-27).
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
        AiPlanner.enrichCompatibility(picks, types, json, false);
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
