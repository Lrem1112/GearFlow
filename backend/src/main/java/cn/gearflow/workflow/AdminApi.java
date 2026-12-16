package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.nio.charset.StandardCharsets;
import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;
import static cn.gearflow.workflow.Workflow.*;

@RestController
@RequestMapping("/api")
class AdminApi {
    private static final Set<String> SYSTEM_ROLES =
        Set.of("system_admin", "equipment_manager", "member");
    private static final String USER_SELECT = """
        SELECT user_id,account,display_name,system_role,enabled,
        DATE_FORMAT(last_login_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS last_login_at
        FROM account
        """;

    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder(12);

    AdminApi(Workflow wf, JdbcTemplate db, ObjectMapper json) {
        this.wf = wf;
        this.db = db;
        this.json = json;
    }

    // -------------------------------------------------------------- users

    @GetMapping("/admin/users")
    List<?> users() {
        wf.requireSystemAdmin();
        return db.queryForList(USER_SELECT + " ORDER BY account");
    }

    @PostMapping("/admin/users")
    @ResponseStatus(HttpStatus.CREATED)
    Object createUser(@RequestBody JsonNode body) {
        return wf.cmd("create_account", "users", body,
            wf::requireSystemAdmin,
            () -> {
            wf.requireSystemAdmin();
            String account = account(body);
            String display = text(body, "display_name", 100);
            String role = systemRole(body);
            String password = optText(body, "password", 72);
            String initial = null;
            if (password == null) {
                initial = UUID.randomUUID().toString().replace("-", "").substring(0, 20);
                password = initial;
            }
            checkPassword(password);
            String userId = UUID.randomUUID().toString();
            try {
                db.update("""
                    INSERT INTO account(user_id,account,display_name,system_role,enabled,password_hash)
                    VALUES(?,?,?,?,TRUE,?)
                    """, userId, account, display, role, encoder.encode(password));
            } catch (DuplicateKeyException e) {
                throw new ApiError(409, "CONFLICT", "账号已存在");
            }
            var audit = json.createObjectNode();
            audit.put("account", account);
            audit.put("display_name", display);
            audit.put("system_role", role);
            audit.put("password_provided", initial == null);
            audit.put("password_generated", initial != null);
            wf.audit("create_account", userId, audit);
            Map<String,Object> created = wf.one(db.queryForList(USER_SELECT + " WHERE user_id=?", userId));
            if (initial != null) created.put("initial_password", initial);
            return created;
        });
    }

    @PutMapping("/admin/users/{id}")
    Object updateUser(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("update_account", id, body,
            wf::requireSystemAdmin,
            () -> {
            wf.requireSystemAdmin();
            Map<String,Object> user = wf.one(db.queryForList(USER_SELECT + " WHERE user_id=?", id));
            String account = account(body);
            String display = text(body, "display_name", 100);
            String role = systemRole(body);
            boolean enabled = boolField(body, "enabled");
            if (id.equals(wf.uid()) && !enabled)
                throw new ApiError(403, "FORBIDDEN", "不能停用当前登录账号");
            String password = optText(body, "password", 72);
            if (password != null) checkPassword(password);
            try {
                db.update("""
                    UPDATE account SET account=?,display_name=?,system_role=?,enabled=? WHERE user_id=?
                    """, account, display, role, enabled, id);
                if (password != null)
                    db.update("UPDATE account SET password_hash=? WHERE user_id=?",
                        encoder.encode(password), id);
            } catch (DuplicateKeyException e) {
                throw new ApiError(409, "CONFLICT", "账号已存在");
            }
            var audit = json.createObjectNode();
            audit.put("account", account);
            audit.put("display_name", display);
            audit.put("system_role", role);
            audit.put("enabled", enabled);
            audit.put("password_changed", password != null);
            wf.audit("update_account", id, audit);
            return wf.one(db.queryForList(USER_SELECT + " WHERE user_id=?", id));
        });
    }

    // ------------------------------------------------------------ overview

    @GetMapping("/admin/overview")
    Object overview() {
        wf.requireManager();
        Map<String,Object> out = new LinkedHashMap<>();
        out.put("pending_approval_projects", wf.count("""
            SELECT COUNT(DISTINCT project_id) FROM borrow_request WHERE request_status='pending_approval'
            """));
        out.put("pending_approval_requests", wf.count("""
            SELECT COUNT(*) FROM borrow_request WHERE request_status='pending_approval'
            """));
        out.put("checkout_today_projects", wf.count("""
            SELECT COUNT(DISTINCT r.project_id) FROM borrow_line l
            JOIN borrow_request r USING(request_id)
            WHERE l.line_status='ready_for_checkout'
              AND CURRENT_DATE BETWEEN l.planned_start AND l.planned_end
            """));
        out.put("checkout_today_lines", wf.count("""
            SELECT COUNT(*) FROM borrow_line WHERE line_status='ready_for_checkout'
              AND CURRENT_DATE BETWEEN planned_start AND planned_end
            """));
        out.put("awaiting_inspection_projects", wf.count("""
            SELECT COUNT(DISTINCT r.project_id) FROM borrow_line l
            JOIN borrow_request r USING(request_id) WHERE l.line_status='awaiting_inspection'
            """));
        out.put("awaiting_inspection_lines", wf.count("""
            SELECT COUNT(*) FROM borrow_line WHERE line_status='awaiting_inspection'
            """));
        out.put("overdue_return_projects", wf.count("""
            SELECT COUNT(DISTINCT r.project_id) FROM borrow_line l
            JOIN borrow_request r USING(request_id)
            WHERE l.line_status='checked_out' AND l.planned_end<CURRENT_DATE
            """));
        out.put("overdue_return_lines", wf.count("""
            SELECT COUNT(*) FROM borrow_line WHERE line_status='checked_out' AND planned_end<CURRENT_DATE
            """));
        out.put("open_disruptions", wf.count("""
            SELECT COUNT(*) FROM reservation_disruption WHERE status='open'
            """));
        out.put("computed_at", nowStamp());
        return out;
    }

    @GetMapping("/admin/todos")
    Object todos(@RequestParam String kind,
                 @RequestParam(required = false) String cursor,
                 @RequestParam(required = false) Integer limit) {
        wf.requireManager();
        if (!Set.of("pending_approval", "checkout_today", "awaiting_inspection",
            "overdue_return").contains(kind))
            throw ApiError.invalid();
        int size = limit == null ? 20 : Math.max(1, Math.min(50, limit));
        int offset = 0;
        if (cursor != null && !cursor.isBlank()) {
            try { offset = Math.max(0, Integer.parseInt(cursor)); }
            catch (NumberFormatException e) { throw ApiError.invalid(); }
        }
        String sql = switch (kind) {
            case "pending_approval" -> """
                SELECT p.project_id,p.project_code,p.name AS project_name,
                u.display_name AS lead_name,COUNT(l.line_id) AS item_count,
                r.request_id,r.request_type,r.version AS request_version,
                DATE_FORMAT(MIN(l.planned_start),'%Y-%m-%d') AS earliest_date
                FROM borrow_request r
                JOIN project p USING(project_id)
                JOIN account u ON u.user_id=p.equipment_lead_id
                LEFT JOIN borrow_line l ON l.request_id=r.request_id AND l.line_status<>'cancelled'
                WHERE r.request_status='pending_approval'
                GROUP BY p.project_id,p.project_code,p.name,u.display_name,
                  r.request_id,r.request_type,r.version
                ORDER BY MIN(r.submitted_at),p.project_code
                LIMIT ? OFFSET ?
                """;
            case "checkout_today" -> """
                SELECT p.project_id,p.project_code,p.name AS project_name,
                u.display_name AS lead_name,COUNT(*) AS item_count,
                NULL AS request_id,NULL AS request_type,NULL AS request_version,
                DATE_FORMAT(MIN(l.planned_start),'%Y-%m-%d') AS earliest_date
                FROM borrow_line l
                JOIN borrow_request r USING(request_id)
                JOIN project p USING(project_id)
                JOIN account u ON u.user_id=p.equipment_lead_id
                WHERE l.line_status='ready_for_checkout'
                  AND CURRENT_DATE BETWEEN l.planned_start AND l.planned_end
                GROUP BY p.project_id,p.project_code,p.name,u.display_name
                ORDER BY MIN(l.planned_start),p.project_code
                LIMIT ? OFFSET ?
                """;
            case "awaiting_inspection" -> """
                SELECT p.project_id,p.project_code,p.name AS project_name,
                u.display_name AS lead_name,COUNT(*) AS item_count,
                NULL AS request_id,NULL AS request_type,NULL AS request_version,
                DATE_FORMAT(MIN(l.planned_start),'%Y-%m-%d') AS earliest_date
                FROM borrow_line l
                JOIN borrow_request r USING(request_id)
                JOIN project p USING(project_id)
                JOIN account u ON u.user_id=p.equipment_lead_id
                WHERE l.line_status='awaiting_inspection'
                GROUP BY p.project_id,p.project_code,p.name,u.display_name
                ORDER BY MIN(l.planned_end),p.project_code
                LIMIT ? OFFSET ?
                """;
            default -> """
                SELECT p.project_id,p.project_code,p.name AS project_name,
                u.display_name AS lead_name,COUNT(*) AS item_count,
                NULL AS request_id,NULL AS request_type,NULL AS request_version,
                DATE_FORMAT(MIN(l.planned_start),'%Y-%m-%d') AS earliest_date
                FROM borrow_line l
                JOIN borrow_request r USING(request_id)
                JOIN project p USING(project_id)
                JOIN account u ON u.user_id=p.equipment_lead_id
                WHERE l.line_status='checked_out' AND l.planned_end<CURRENT_DATE
                GROUP BY p.project_id,p.project_code,p.name,u.display_name
                ORDER BY MIN(l.planned_end),p.project_code
                LIMIT ? OFFSET ?
                """;
        };
        List<Map<String,Object>> rows = db.queryForList(sql, size + 1, offset);
        String next = null;
        if (rows.size() > size) {
            rows = rows.subList(0, size);
            next = String.valueOf(offset + size);
        }
        Map<String,Object> out = new LinkedHashMap<>();
        out.put("kind", kind);
        out.put("items", rows);
        out.put("next_cursor", next);
        out.put("computed_at", nowStamp());
        return out;
    }

    // ------------------------------------------------------------ helpers

    private String account(JsonNode body) {
        String account = text(body, "account", 20).toLowerCase(Locale.ROOT);
        if (!account.matches("[a-z0-9]{2,20}"))
            throw new ApiError(400, "FORM_INVALID", "账号为 2–20 位小写字母或数字");
        return account;
    }

    private String systemRole(JsonNode body) {
        JsonNode value = body.path("system_role");
        if (!value.isString()) throw new ApiError(400, "FORM_INVALID", "角色不合法");
        String role = value.asString().strip();
        if (!SYSTEM_ROLES.contains(role))
            throw new ApiError(400, "FORM_INVALID", "角色不合法");
        return role;
    }

    private void checkPassword(String password) {
        if (password.length() < 8
            || password.getBytes(StandardCharsets.UTF_8).length > 72)
            throw new ApiError(400, "FORM_INVALID", "密码需至少 8 位且不超过 72 字节");
    }
}
