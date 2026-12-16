package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import jakarta.servlet.http.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.time.*;
import java.time.format.DateTimeFormatter;
import java.util.*;
import java.util.function.Supplier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.PlatformTransactionManager;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.transaction.support.TransactionTemplate;
import tools.jackson.databind.*;
import tools.jackson.databind.node.ObjectNode;

/**
 * Shared building blocks for the Assignment 3 workflow modules.
 *
 * Idempotency, optimistic versions and audit rows reuse the V2 tables so that the
 * behaviour is identical across the asset and workflow controllers (#36 P3/P4).
 */
@Service
public class Workflow {
    public static final ZoneId ZONE = ZoneId.of("Asia/Shanghai");
    public static final Set<String> TERMINAL_LINES =
        Set.of("inspected", "cancelled", "closed_lost", "rejected");
    public static final Set<String> OPEN_LINES =
        Set.of("pending_review", "awaiting_confirmation", "ready_for_checkout",
            "checked_out", "awaiting_inspection");

    static final String LINE_SELECT = """
        SELECT l.line_id,l.request_id,l.instance_id,
        DATE_FORMAT(l.planned_start,'%Y-%m-%d') AS planned_start,
        DATE_FORMAT(l.planned_end,'%Y-%m-%d') AS planned_end,
        l.line_status,l.review_result,l.lead_confirmation,l.revision,
        l.previous_instance_id,
        DATE_FORMAT(l.previous_planned_start,'%Y-%m-%d') AS previous_planned_start,
        DATE_FORMAT(l.previous_planned_end,'%Y-%m-%d') AS previous_planned_end,
        l.change_reason,l.return_id,
        DATE_FORMAT(l.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at,
        r.project_id,p.equipment_lead_id,u.display_name AS lead_name
        FROM borrow_line l
        JOIN borrow_request r USING(request_id)
        JOIN project p USING(project_id)
        JOIN account u ON u.user_id=p.equipment_lead_id
        """;

    static final String REQUEST_SELECT = """
        SELECT request_id,project_id,request_type,request_status,submitted_by,
        DATE_FORMAT(submitted_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS submitted_at,
        approved_by,
        DATE_FORMAT(decided_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS decided_at,
        reject_reason,version,note
        FROM borrow_request
        """;

    static final String PROJECT_SELECT = """
        SELECT project_id,project_code,name,creator_id,equipment_lead_id,
        DATE_FORMAT(planned_start,'%Y-%m-%d') AS planned_start,
        DATE_FORMAT(planned_end,'%Y-%m-%d') AS planned_end,
        project_status,description,
        DATE_FORMAT(created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at
        FROM project
        """;

    static final String ASSET_SELECT = """
        SELECT i.instance_id,i.asset_code,i.type_id,i.physical_status,i.storage_location,
        i.`condition`,i.serial_number,
        DATE_FORMAT(i.commissioned_at,'%Y-%m-%d') AS commissioned_at,i.note,
        t.name AS type_name,t.category_code,t.fixed_category_attributes,
        t.structured_specs,t.spec_revision
        FROM equipment_instance i JOIN equipment_type t USING(type_id)
        WHERE i.instance_id=?
        """;

    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final HttpServletRequest request;
    private final HttpServletResponse response;
    private final TransactionTemplate tx;

    public Workflow(JdbcTemplate db, ObjectMapper json,
                    HttpServletRequest request, HttpServletResponse response,
                    PlatformTransactionManager transactionManager) {
        this.db = db;
        this.json = json;
        this.request = request;
        this.response = response;
        this.tx = new TransactionTemplate(transactionManager);
    }

    // ---------------------------------------------------------------- actor

    public Map<?,?> actor() { return (Map<?,?>) request.getAttribute("actor"); }

    public String uid() { return actor().get("user_id").toString(); }

    public String role() { return actor().get("system_role").toString(); }

    public boolean isManager() { return "equipment_manager".equals(role()); }

    public boolean isAdmin() { return "system_admin".equals(role()); }

    public void requireManager() {
        if (!isManager()) throw new ApiError(403, "FORBIDDEN", "需要器材管理员权限");
    }

    public void requireSystemAdmin() {
        if (!isAdmin()) throw new ApiError(403, "FORBIDDEN", "仅系统管理员可以管理账号");
    }

    public void requireNonLeadManager(Map<String,Object> project) {
        requireManager();
        if (project.get("equipment_lead_id").toString().equals(uid()))
            throw new ApiError(403, "FORBIDDEN", "你是本项目设备负责人，不能核查、调配或审批本项目");
    }

    public void requireLead(Map<String,Object> project) {
        if (!project.get("equipment_lead_id").toString().equals(uid()))
            throw new ApiError(403, "FORBIDDEN", "仅本项目设备负责人可以执行该操作");
    }

    // ------------------------------------------------------------ commands

    @Transactional
    public Object cmd(String action, String target, JsonNode body, Supplier<Object> work) {
        return cmd(action, target, body, () -> {}, work);
    }

    @Transactional
    public Object cmd(String action, String target, JsonNode body, Runnable authorize,
                      Supplier<Object> work) {
        String key = idempotencyKey();
        String hash = fingerprint(target, body);
        db.update("""
            INSERT INTO asset_command(actor_id,action,operation_id,fingerprint) VALUES(?,?,?,?)
            ON DUPLICATE KEY UPDATE operation_id=operation_id
            """, uid(), action, key, hash);
        var prior = db.queryForMap("""
            SELECT fingerprint,result FROM asset_command
            WHERE actor_id=? AND action=? AND operation_id=? FOR UPDATE
            """, uid(), action, key);
        if (!hash.equals(prior.get("fingerprint").toString()))
            throw new ApiError(409, "IDEMPOTENCY_CONFLICT", "同一操作编号的内容或目标发生变化");
        // Re-check identity on every invocation, including replays, so a demoted actor
        // cannot reuse an old Idempotency-Key to obtain a cached result.
        authorize.run();
        if (prior.get("result") != null) {
            response.setHeader("X-Idempotency-Replayed", "true");
            JsonNode value = json.readTree(prior.get("result").toString()).get("value");
            return value == null || value.isNull() ? null : value;
        }
        Object result = work.get();
        cacheResult(action, key, result);
        return result;
    }

    /**
     * Idempotent command whose internal phases commit independently (emergency swap).
     * Idempotency bookkeeping and each phase run in their own transaction so that a
     * later-phase failure does not roll back an already-committed phase. A phased
     * command may persist its result inside the final phase with
     * {@link #cacheCurrentResult}; the write below remains a fallback.
     */
    public Object cmdIndependent(String action, String target, JsonNode body, Supplier<Object> work) {
        return cmdIndependent(action, target, body, () -> {}, work);
    }

    public Object cmdIndependent(String action, String target, JsonNode body, Runnable authorize,
                                 Supplier<Object> work) {
        String key = idempotencyKey();
        String hash = fingerprint(target, body);
        JsonNode cached = tx.execute(status -> {
            // Identity must be checked before writing asset_command or returning a
            // cached result, so rejected callers leave no idempotency rows behind.
            authorize.run();
            db.update("""
                INSERT INTO asset_command(actor_id,action,operation_id,fingerprint) VALUES(?,?,?,?)
                ON DUPLICATE KEY UPDATE operation_id=operation_id
                """, uid(), action, key, hash);
            var prior = db.queryForMap("""
                SELECT fingerprint,result FROM asset_command
                WHERE actor_id=? AND action=? AND operation_id=? FOR UPDATE
                """, uid(), action, key);
            if (!hash.equals(prior.get("fingerprint").toString()))
                throw new ApiError(409, "IDEMPOTENCY_CONFLICT", "同一操作编号的内容或目标发生变化");
            if (prior.get("result") == null) return null;
            return json.readTree(prior.get("result").toString()).get("value");
        });
        if (cached != null) {
            response.setHeader("X-Idempotency-Replayed", "true");
            return cached.isNull() ? null : cached;
        }
        Object result = work.get();
        tx.executeWithoutResult(status -> cacheResult(action, key, result));
        return result;
    }

    /** Runs work in its own transaction; used by phased commands. */
    public <T> T inTx(Supplier<T> work) {
        return tx.execute(status -> work.get());
    }

    /** Replay result committed for the current actor and idempotency key, if any. */
    public Object cachedCurrentResult(String action) {
        var rows = db.queryForList("""
            SELECT result FROM asset_command
            WHERE actor_id=? AND action=? AND operation_id=? FOR UPDATE
            """, uid(), action, idempotencyKey());
        if (rows.isEmpty() || rows.getFirst().get("result") == null) return null;
        JsonNode value = json.readTree(rows.getFirst().get("result").toString()).get("value");
        if (value == null || value.isNull()) return null;
        // A concurrent same-key request replays a result committed by the winner;
        // signal it exactly like the outer cache-hit path in cmdIndependent.
        response.setHeader("X-Idempotency-Replayed", "true");
        return value;
    }

    /**
     * Writes the replay result inside the caller's transaction, so a phased command's
     * final phase and its idempotent result commit atomically.
     */
    public void cacheCurrentResult(String action, Object result) {
        cacheResult(action, idempotencyKey(), result);
    }

    private String idempotencyKey() {
        String key = request.getHeader("Idempotency-Key");
        if (key == null || !key.matches(
            "(?i)[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"))
            throw ApiError.invalid();
        return key;
    }

    private String fingerprint(String target, JsonNode body) {
        JsonNode input = body == null ? json.createObjectNode() : body;
        return digest(target + "\n" + json.writeValueAsString(canonical(input)));
    }

    private void cacheResult(String action, String key, Object result) {
        var envelope = json.createObjectNode();
        envelope.set("value", redactResult(json.valueToTree(result)));
        db.update("UPDATE asset_command SET result=? WHERE actor_id=? AND action=? AND operation_id=?",
            envelope.toString(), uid(), action, key);
    }

    /** Secrets must never be persisted in the idempotency replay cache. */
    private JsonNode redactResult(JsonNode value) {
        if (value != null && value.isObject()) {
            ObjectNode object = (ObjectNode) value;
            object.remove("initial_password");
            object.remove("password");
            object.remove("password_hash");
        }
        return value;
    }

    @Transactional
    public Object cmdNoKey(String action, String target, JsonNode body, Supplier<Object> work) {
        Object result = work.get();
        audit(action, target, body);
        return result;
    }

    public void audit(String action, String target, JsonNode input) {
        db.update("INSERT INTO asset_audit(actor_id,action,target_id,payload) VALUES(?,?,?,?)",
            uid(), action, target, input == null ? "{}" : input.toString());
    }

    public String nextCode(String prefix) {
        db.update("UPDATE id_sequence SET seq_value=LAST_INSERT_ID(seq_value+1) WHERE name=?", prefix);
        Integer value = db.queryForObject("SELECT LAST_INSERT_ID()", Integer.class);
        return prefix + "-" + String.format("%04d", value);
    }

    // ------------------------------------------------------------- decoding

    public static Map<String,Object> one(List<Map<String,Object>> rows) {
        if (rows.isEmpty()) throw new ApiError(404, "NOT_FOUND", "目标不存在");
        return new LinkedHashMap<>(rows.getFirst());
    }

    public static Map<String,Object> copy(Map<String,Object> row) {
        return new LinkedHashMap<>(row);
    }

    public Map<String,Object> decode(Map<String,Object> row) {
        for (var key : List.of("fixed_category_attributes", "structured_specs",
            "missing_items", "damage", "evidence_ids", "supplement_evidence_ids")) {
            Object value = row.get(key);
            if (value != null) row.put(key, json.readTree(value.toString()));
        }
        return row;
    }

    public JsonNode parse(Object value) {
        return value == null ? null : json.readTree(value.toString());
    }

    // ---------------------------------------------------------------- input

    public static String text(JsonNode body, String field, int limit) {
        JsonNode value = body.path(field);
        if (!value.isString() || value.asString().isBlank() || value.asString().length() > limit)
            throw ApiError.invalid();
        return value.asString().strip();
    }

    public static String optText(JsonNode body, String field, int limit) {
        JsonNode value = body.get(field);
        if (value == null || value.isNull()) return null;
        if (!value.isString() || value.asString().length() > limit) throw ApiError.invalid();
        String text = value.asString().strip();
        return text.isEmpty() ? null : text;
    }

    public static int intField(JsonNode body, String field) {
        JsonNode value = body.get(field);
        if (value == null || !value.isInt()) throw ApiError.invalid();
        return value.asInt();
    }

    public static Integer optInt(JsonNode body, String field) {
        JsonNode value = body.get(field);
        if (value == null || value.isNull()) return null;
        if (!value.isInt()) throw ApiError.invalid();
        return value.asInt();
    }

    public static boolean boolField(JsonNode body, String field) {
        JsonNode value = body.get(field);
        if (value == null || !value.isBoolean()) throw ApiError.invalid();
        return value.asBoolean();
    }

    public static String requiredReason(JsonNode body, String field) {
        String value = optText(body, field, 4000);
        if (value == null)
            throw new ApiError(400, "REASON_REQUIRED", "请填写原因说明");
        return value;
    }

    public static List<String> arrayStrings(JsonNode body, String field) {
        JsonNode value = body.get(field);
        if (value == null || value.isNull()) return List.of();
        if (!value.isArray()) throw ApiError.invalid();
        List<String> out = new ArrayList<>();
        for (JsonNode item : value) {
            if (!item.isString() || item.asString().isBlank()) throw ApiError.invalid();
            out.add(item.asString());
        }
        return out;
    }

    public static List<String> uniqueNonEmpty(JsonNode body, String field) {
        LinkedHashSet<String> set = new LinkedHashSet<>(arrayStrings(body, field));
        if (set.isEmpty())
            throw new ApiError(422, "GATE_EMPTY", "选中列表不能为空");
        return new ArrayList<>(set);
    }

    public static List<String> uniqueList(JsonNode body, String field) {
        return new ArrayList<>(new LinkedHashSet<>(arrayStrings(body, field)));
    }

    public static String today() { return LocalDate.now(ZONE).toString(); }

    public static boolean validDate(String value) {
        if (value == null || !value.matches("\\d{4}-\\d{2}-\\d{2}")) return false;
        try { LocalDate.parse(value); return true; } catch (RuntimeException e) { return false; }
    }

    public static void validateDates(String start, String end) {
        if (!validDate(start) || !validDate(end)) throw ApiError.invalid();
        if (LocalDate.parse(start).isBefore(LocalDate.now(ZONE)))
            throw ApiError.invalid();
        if (LocalDate.parse(end).isBefore(LocalDate.parse(start)))
            throw ApiError.invalid();
    }

    // ------------------------------------------------------------- evidence

    public List<String> evidenceIds(JsonNode body) {
        LinkedHashSet<String> ids = new LinkedHashSet<>(arrayStrings(body, "evidence_ids"));
        JsonNode single = body.get("evidence_id");
        if (single != null && single.isString() && !single.asString().isBlank())
            ids.add(single.asString());
        return new ArrayList<>(ids);
    }

    /** Uploaded but unbound evidence owned by the caller (managers may bind on behalf). */
    public void checkEvidence(List<String> ids, String requiredPurpose) {
        for (String id : ids) {
            var rows = db.queryForList("""
                SELECT owner_id,purpose,target_id,
                (uploaded_at>NOW()-INTERVAL 24 HOUR) AS fresh
                FROM asset_evidence WHERE evidence_id=?
                """, id);
            if (rows.isEmpty())
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片不存在，请重新上传");
            var row = rows.getFirst();
            if (row.get("target_id") != null)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片已绑定其他业务，请重新上传");
            if (!truthy(row.get("fresh")))
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片已超过 24 小时，请重新上传");
            if (!uid().equals(row.get("owner_id").toString()) && !isManager())
                throw new ApiError(403, "FORBIDDEN", "不能使用他人上传的照片");
            if (requiredPurpose != null && !requiredPurpose.equals(row.get("purpose").toString()))
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片用途与当前业务不符");
        }
    }

    public void bindEvidence(String id, String targetType, String targetId) {
        int updated = db.update("""
            UPDATE asset_evidence SET target_type=?,target_id=?
            WHERE evidence_id=? AND target_id IS NULL AND uploaded_at>NOW()-INTERVAL 24 HOUR
            """, targetType, targetId, id);
        if (updated != 1)
            throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片已过期或已被绑定，请重新上传");
    }

    /** Batch evidence may be referenced by several handover records; bind it once. */
    public void checkEvidenceExists(List<String> ids, String requiredPurpose) {
        for (String id : ids) {
            var rows = db.queryForList("""
                SELECT owner_id,purpose,target_id,(uploaded_at>NOW()-INTERVAL 24 HOUR) AS fresh
                FROM asset_evidence WHERE evidence_id=?
                """, id);
            if (rows.isEmpty())
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片不存在，请重新上传");
            var row = rows.getFirst();
            if (row.get("target_id") == null && !truthy(row.get("fresh")))
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片已超过 24 小时，请重新上传");
            if (!uid().equals(row.get("owner_id").toString()) && !isManager())
                throw new ApiError(403, "FORBIDDEN", "不能使用他人上传的照片");
            if (requiredPurpose != null && !requiredPurpose.equals(row.get("purpose").toString()))
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片用途与当前业务不符");
        }
    }

    public void bindEvidenceIfNeeded(String id, String targetType, String targetId) {
        int updated = db.update("""
            UPDATE asset_evidence SET target_type=?,target_id=?
            WHERE evidence_id=? AND target_id IS NULL AND uploaded_at>NOW()-INTERVAL 24 HOUR
            """, targetType, targetId, id);
        if (updated == 0) {
            var rows = db.queryForList(
                "SELECT target_type FROM asset_evidence WHERE evidence_id=?", id);
            if (rows.isEmpty() || !targetType.equals(rows.getFirst().get("target_type")))
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "照片已过期或已被其他业务占用");
        }
    }

    public static boolean truthy(Object value) {
        if (value instanceof Boolean flag) return flag;
        if (value instanceof Number number) return number.intValue() != 0;
        return false;
    }

    public String evidencePurpose(String id) {
        return db.queryForObject("SELECT purpose FROM asset_evidence WHERE evidence_id=?", String.class, id);
    }

    // -------------------------------------------------------- reservations

    public void releaseReservation(String lineId) {
        db.update("UPDATE reservation SET status='released' WHERE line_id=? AND status<>'released'", lineId);
    }

    public void cancelDisruptions(String lineId) {
        db.update("""
            UPDATE reservation_disruption d JOIN reservation r USING(reservation_id)
            SET d.status='cancelled',d.resolved_by=?,d.resolved_at=NOW(3),
                d.resolution_note='原未出库明细已取消'
            WHERE r.line_id=? AND d.status='open'
            """, uid(), lineId);
    }

    public int markAffected(String instanceId, String event, String reason) {
        return db.update("""
            INSERT INTO reservation_disruption(disruption_id,reservation_id,trigger_event_type,reason)
            SELECT UUID(),rv.reservation_id,?,?
            FROM reservation rv JOIN borrow_line l ON l.line_id=rv.line_id
            WHERE rv.instance_id=? AND rv.status='valid' AND rv.planned_end>=CURRENT_DATE
              AND l.line_status='ready_for_checkout'
            ON DUPLICATE KEY UPDATE trigger_event_type=?,reason=?
            """, event, reason, instanceId, event, reason);
    }

    public void maybeCompleteRequest(String requestId) {
        List<String> statuses = db.queryForList(
            "SELECT line_status FROM borrow_line WHERE request_id=?", String.class, requestId);
        if (statuses.isEmpty()) return;
        if (!statuses.stream().allMatch(TERMINAL_LINES::contains)) return;
        boolean allCancelled = statuses.stream().allMatch("cancelled"::equals);
        db.update("UPDATE borrow_request SET request_status=? WHERE request_id=?",
            allCancelled ? "cancelled" : "completed", requestId);
    }

    // --------------------------------------------------------------- reads

    public Map<String,Object> project(String code) {
        return one(db.queryForList(PROJECT_SELECT + " WHERE project_code=?", code));
    }

    public Map<String,Object> lockProject(String code) {
        return one(db.queryForList(PROJECT_SELECT + " WHERE project_code=? FOR UPDATE", code));
    }

    public Map<String,Object> request(String id) {
        return one(db.queryForList(REQUEST_SELECT + " WHERE request_id=?", id));
    }

    public Map<String,Object> lockRequest(String id) {
        return one(db.queryForList(REQUEST_SELECT + " WHERE request_id=? FOR UPDATE", id));
    }

    public Map<String,Object> lockLine(String id) {
        return one(db.queryForList("SELECT * FROM borrow_line WHERE line_id=? FOR UPDATE", id));
    }

    public Map<String,Object> lockInstance(String id) {
        return one(db.queryForList(
            "SELECT * FROM equipment_instance WHERE instance_id=? FOR UPDATE", id));
    }

    public Map<String,Object> line(String id) {
        return one(db.queryForList(LINE_SELECT + " WHERE l.line_id=?", id));
    }

    public List<Map<String,Object>> lines(String requestId) {
        return db.queryForList(LINE_SELECT + " WHERE l.request_id=? ORDER BY l.line_id", requestId);
    }

    public boolean isMember(String projectId, String userId) {
        return !db.queryForList(
            "SELECT 1 FROM project_member WHERE project_id=? AND user_id=?", projectId, userId).isEmpty();
    }

    public boolean projectHasOpenBusiness(String projectId) {
        // 已完成但尚未归档的项目仍待设备库管理员在归还验收页完成归档，属于在办业务。
        if (!db.queryForList("""
            SELECT 1 FROM project WHERE project_id=? AND project_status='completed'
            """, projectId).isEmpty()) return true;
        if (!db.queryForList("""
            SELECT 1 FROM borrow_request WHERE project_id=? AND request_status='pending_approval'
            """, projectId).isEmpty()) return true;
        return !db.queryForList("""
            SELECT 1 FROM borrow_line l JOIN borrow_request r USING(request_id)
            WHERE r.project_id=? AND l.line_status IN
            ('pending_review','awaiting_confirmation','ready_for_checkout','checked_out','awaiting_inspection')
            LIMIT 1
            """, projectId).isEmpty();
    }

    public Map<String,Object> requireAccess(String code) {
        Map<String,Object> project = project(code);
        if (isMember(project.get("project_id").toString(), uid())) return project;
        if (isManager() && projectHasOpenBusiness(project.get("project_id").toString())) return project;
        throw new ApiError(403, "FORBIDDEN", "你不是该项目成员；项目没有在办业务时，设备库管理员也不能查看");
    }

    public Map<String,Object> asset(String instanceId) {
        Map<String,Object> row = one(db.queryForList(ASSET_SELECT, instanceId));
        return decode(row);
    }

    public Map<String,Object> reservationView(String lineId) {
        var rows = db.queryForList("""
            SELECT reservation_id,
            DATE_FORMAT(planned_start,'%Y-%m-%d') AS start_date,
            DATE_FORMAT(planned_end,'%Y-%m-%d') AS end_date,
            status AS reservation_status
            FROM reservation WHERE line_id=?
            ORDER BY (status<>'released') DESC,reservation_id DESC LIMIT 1
            """, lineId);
        return rows.isEmpty() ? null : copy(rows.getFirst());
    }

    public List<Map<String,Object>> handovers(String lineId) {
        var rows = db.queryForList("""
            SELECT h.record_id,h.kind,u.display_name AS operator_name,
            DATE_FORMAT(h.occurred_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS occurred_at,
            h.location_description,h.note
            FROM handover_record h JOIN account u ON u.user_id=h.operator_id
            WHERE h.line_id=? ORDER BY h.occurred_at DESC,h.record_id DESC
            """, lineId);
        List<Map<String,Object>> out = new ArrayList<>();
        for (var row : rows) {
            Map<String,Object> item = copy(row);
            var evidence = db.queryForList("""
                SELECT e.evidence_id,CONCAT('/api/files/',e.evidence_id) AS object_reference
                FROM handover_evidence he JOIN asset_evidence e USING(evidence_id)
                WHERE he.record_id=? ORDER BY e.uploaded_at
                """, item.get("record_id").toString());
            List<Map<String,Object>> photos = new ArrayList<>();
            List<String> ids = new ArrayList<>();
            for (var photo : evidence) {
                photos.add(copy(photo));
                ids.add(photo.get("evidence_id").toString());
            }
            item.put("evidence", photos);
            item.put("evidence_ids", ids);
            item.put("evidence_id", ids.isEmpty() ? null : ids.getFirst());
            var snapshots = db.queryForList(
                "SELECT * FROM accessory_snapshot WHERE line_id=? ORDER BY snapshot_id", lineId);
            if (!snapshots.isEmpty()) item.put("accessory_checks", snapshots);
            out.add(item);
        }
        return out;
    }

    public Map<String,Object> returnDeclarationView(String returnId) {
        if (returnId == null) return null;
        var rows = db.queryForList("""
            SELECT return_id,project_id,submitted_by,
            DATE_FORMAT(submitted_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS submitted_at,
            location_description,evidence_ids,is_early
            FROM return_declaration WHERE return_id=?
            """, returnId);
        if (rows.isEmpty()) return null;
        Map<String,Object> item = copy(rows.getFirst());
        JsonNode ids = parse(item.get("evidence_ids"));
        item.put("evidence_ids", ids);
        List<Map<String,Object>> photos = new ArrayList<>();
        if (ids != null) for (JsonNode id : ids) {
            photos.add(Map.of("evidence_id", id.asString(),
                "object_reference", "/api/files/" + id.asString()));
        }
        item.put("evidence", photos);
        List<String> lineIds = db.queryForList(
            "SELECT line_id FROM return_declaration_line WHERE return_id=? ORDER BY line_id",
            String.class, returnId);
        item.put("line_ids", lineIds);
        return item;
    }

    public List<Map<String,Object>> accessories(String lineId, String instanceId) {
        var snapshots = db.queryForList("""
            SELECT accessory_id,? AS instance_id,name,unit,expected_qty
            FROM accessory_snapshot WHERE line_id=? ORDER BY snapshot_id
            """, instanceId, lineId);
        if (!snapshots.isEmpty()) return snapshots;
        return db.queryForList("""
            SELECT accessory_id,instance_id,name,unit,expected_qty
            FROM accessory WHERE instance_id=? ORDER BY name
            """, instanceId);
    }

    public Map<String,Object> disruptionForLine(String lineId) {
        var rows = db.queryForList("""
            SELECT d.disruption_id,d.reservation_id,r.line_id,r.instance_id,r.project_id,
            r.project_code,r.project_name,
            DATE_FORMAT(r.planned_start,'%Y-%m-%d') AS planned_start,
            DATE_FORMAT(r.planned_end,'%Y-%m-%d') AS planned_end,
            d.trigger_event_type,d.reason,d.status,
            DATE_FORMAT(d.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at,
            d.resolved_by,
            DATE_FORMAT(d.resolved_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS resolved_at,
            d.resolution_note
            FROM reservation_disruption d JOIN reservation r USING(reservation_id)
            WHERE r.line_id=? AND d.status='open'
            ORDER BY d.created_at DESC LIMIT 1
            """, lineId);
        return rows.isEmpty() ? null : copy(rows.getFirst());
    }

    public List<Map<String,Object>> conflicts(Map<String,Object> line) {
        String instanceId = line.get("instance_id").toString();
        String lineId = line.get("line_id").toString();
        String start = line.get("planned_start").toString();
        String end = line.get("planned_end").toString();
        List<Map<String,Object>> hits = new ArrayList<>();
        var reservations = db.queryForList("""
            SELECT rv.instance_id,p.project_id,p.name AS project_name,
            DATE_FORMAT(rv.planned_start,'%Y-%m-%d') AS start_date,
            DATE_FORMAT(rv.planned_end,'%Y-%m-%d') AS end_date,'reservation' AS kind
            FROM reservation rv
            JOIN borrow_line l ON l.line_id=rv.line_id
            JOIN borrow_request r ON r.request_id=l.request_id
            JOIN project p ON p.project_id=r.project_id
            WHERE rv.instance_id=? AND rv.status<>'released' AND rv.line_id<>?
              AND rv.planned_start<=? AND rv.planned_end>=?
            """, instanceId, lineId, end, start);
        hits.addAll(reservations);
        var pending = db.queryForList("""
            SELECT l.instance_id,p.project_id,p.name AS project_name,
            DATE_FORMAT(l.planned_start,'%Y-%m-%d') AS start_date,
            DATE_FORMAT(l.planned_end,'%Y-%m-%d') AS end_date,'request' AS kind
            FROM borrow_line l JOIN borrow_request r USING(request_id)
            JOIN project p USING(project_id)
            WHERE l.request_id=? AND l.line_id<>? AND l.instance_id=?
              AND r.request_status='pending_approval'
              AND l.line_status IN ('pending_review','awaiting_confirmation')
              AND l.planned_start<=? AND l.planned_end>=?
            """, line.get("request_id"), lineId, instanceId, end, start);
        hits.addAll(pending);
        return hits;
    }

    public Map<String,Object> lineView(Map<String,Object> row) {
        Map<String,Object> item = copy(row);
        String instanceId = row.get("instance_id").toString();
        item.put("asset", asset(instanceId));
        item.put("conflicts", conflicts(row));
        item.put("handovers", handovers(row.get("line_id").toString()));
        item.put("reservation", reservationView(row.get("line_id").toString()));
        item.put("return_declaration", returnDeclarationView(
            row.get("return_id") == null ? null : row.get("return_id").toString()));
        item.put("accessories", accessories(row.get("line_id").toString(), instanceId));
        item.put("disruption", disruptionForLine(row.get("line_id").toString()));
        return item;
    }

    public Map<String,Object> gate(Map<String,Object> request, List<Map<String,Object>> lines) {
        List<Map<String,Object>> items = new ArrayList<>();
        var unreviewed = lines.stream()
            .filter(line -> !"passed".equals(line.get("review_result"))).toList();
        items.add(gateItem("review", "本批核查完成", unreviewed.isEmpty(),
            unreviewed.isEmpty() ? "全部明细核查通过"
                : "还有 " + unreviewed.size() + " 件未完成核查：" +
                unreviewed.stream().map(line -> assetCode(line)).reduce((a, b) -> a + "、" + b).orElse("")));
        var pending = lines.stream().filter(line ->
            "pending".equals(line.get("lead_confirmation")) ||
            "rejected".equals(line.get("lead_confirmation"))).toList();
        items.add(gateItem("confirmation", "调配 / 增补已确认", pending.isEmpty(),
            pending.isEmpty() ? "无需负责人确认的变更"
                : "有 " + pending.size() + " 项调配等待负责人确认"));
        var unavailable = lines.stream().filter(line ->
            !"available".equals(((Map<?,?>) line.get("asset")).get("physical_status"))).toList();
        var conflicted = lines.stream().filter(line ->
            !((List<?>) line.get("conflicts")).isEmpty()).toList();
        String availabilityDetail;
        if (!unavailable.isEmpty()) {
            Map<?,?> asset = (Map<?,?>) unavailable.getFirst().get("asset");
            availabilityDetail = asset.get("asset_code") + " 当前为 " + asset.get("physical_status") + "，暂不可借用";
        } else if (!conflicted.isEmpty()) {
            availabilityDetail = conflicted.size() + " 件设备档期冲突：" +
                conflicted.stream().map(this::assetCode).reduce((a, b) -> a + "、" + b).orElse("");
        } else {
            availabilityDetail = "全部实例可使用且档期不重叠";
        }
        items.add(gateItem("availability", "零重叠冲突",
            unavailable.isEmpty() && conflicted.isEmpty(), availabilityDetail));
        items.add(gateItem("version", "版本一致", true,
            "提交时比对清单版本 v" + request.get("version")));
        Map<String,Object> gate = new LinkedHashMap<>();
        gate.put("ok", items.stream().allMatch(item -> Boolean.TRUE.equals(item.get("ok"))));
        gate.put("version", request.get("version"));
        gate.put("items", items);
        return gate;
    }

    private Map<String,Object> gateItem(String key, String label, boolean ok, String detail) {
        Map<String,Object> item = new LinkedHashMap<>();
        item.put("key", key);
        item.put("label", label);
        item.put("ok", ok);
        item.put("detail", detail);
        return item;
    }

    private String assetCode(Map<String,Object> line) {
        Map<?,?> asset = (Map<?,?>) line.get("asset");
        return String.valueOf(asset.get("asset_code"));
    }

    public Map<String,Object> batch(String requestId) {
        Map<String,Object> request = request(requestId);
        List<Map<String,Object>> views = lines(requestId).stream().map(this::lineView).toList();
        List<Map<String,Object>> active = views.stream()
            .filter(line -> !"cancelled".equals(line.get("line_status"))).toList();
        Map<String,Object> batch = new LinkedHashMap<>();
        batch.put("request", request);
        batch.put("lines", views);
        batch.put("review_done", active.stream()
            .filter(line -> "passed".equals(line.get("review_result"))).count());
        batch.put("review_total", active.size());
        batch.put("conflict_count", active.stream()
            .mapToInt(line -> ((List<?>) line.get("conflicts")).size()).sum());
        batch.put("gate", gate(request, active));
        return batch;
    }

    public List<Map<String,Object>> batches(String projectId) {
        String ids = db.queryForList("""
            SELECT request_id FROM borrow_request WHERE project_id=?
            ORDER BY FIELD(request_status,'pending_approval','approved','in_progress','rejected',
                'completed','cancelled','draft'),submitted_at DESC,created_at DESC
            """, String.class, projectId).stream().reduce((a, b) -> a + "," + b).orElse("");
        if (ids.isEmpty()) return List.of();
        List<Map<String,Object>> out = new ArrayList<>();
        for (String id : ids.split(",")) out.add(batch(id));
        return out;
    }

    public Map<String,Object> projectDetail(String code) {
        Map<String,Object> project = requireAccess(code);
        String projectId = project.get("project_id").toString();
        var members = db.queryForList("""
            SELECT m.project_id,m.user_id,m.member_role,u.display_name,u.system_role
            FROM project_member m JOIN account u ON u.user_id=m.user_id
            WHERE m.project_id=? ORDER BY m.member_role,m.user_id
            """, projectId);
        long pending = db.queryForList("""
            SELECT 1 FROM borrow_line l JOIN borrow_request r USING(request_id)
            WHERE r.project_id=? AND l.lead_confirmation='pending'
              AND r.request_status='pending_approval'
            """, projectId).size();
        Map<String,Object> detail = new LinkedHashMap<>();
        detail.put("project", project);
        detail.put("members", members);
        detail.put("batches", batches(projectId));
        detail.put("pending_confirmations", pending);
        detail.put("next_action", nextAction(project));
        return detail;
    }

    public String nextAction(Map<String,Object> project) {
        String status = project.get("project_status").toString();
        String projectId = project.get("project_id").toString();
        switch (status) {
            case "draft": return "继续填报清单并提交申请";
            case "pending_approval": return "等待设备库管理员审批";
            case "rejected": return "在「申请」分区重开原单后重新提交审批";
            case "archived": return "项目已归档，只读";
            case "completed": return "等待设备库管理员在归还验收页完成归档";
            case "active": {
                if (!db.queryForList("""
                    SELECT 1 FROM borrow_line l JOIN borrow_request r USING(request_id)
                    WHERE r.project_id=? AND l.line_status='awaiting_inspection' LIMIT 1
                    """, projectId).isEmpty()) return "前往归还验收页完成归还验收";
                if (!db.queryForList("""
                    SELECT 1 FROM borrow_line l JOIN borrow_request r USING(request_id)
                    WHERE r.project_id=? AND l.line_status='ready_for_checkout' LIMIT 1
                    """, projectId).isEmpty()) return "前往交接台确认出库交接";
                List<String> statuses = db.queryForList("""
                    SELECT l.line_status FROM borrow_line l JOIN borrow_request r USING(request_id)
                    WHERE r.project_id=?
                    """, String.class, projectId);
                if (!statuses.isEmpty() && statuses.stream().allMatch(TERMINAL_LINES::contains))
                    return "设备已全部归还，可标记拍摄完毕";
                return "拍摄执行中，按单件归还";
            }
            default: return "—";
        }
    }

    // ------------------------------------------------------------ validation

    public Map<String,Object> instance(String id) {
        return one(db.queryForList("""
            SELECT instance_id,asset_code,type_id,physical_status FROM equipment_instance
            WHERE instance_id=?
            """, id));
    }

    public void validateSelection(List<String> instanceIds, String start, String end,
                                  String excludeRequestId) {
        validateDates(start, end);
        if (instanceIds.isEmpty())
            throw new ApiError(422, "GATE_EMPTY", "至少选择一件设备才能提交");
        if (new HashSet<>(instanceIds).size() != instanceIds.size())
            throw new ApiError(400, "FORM_INVALID", "同一实例不能重复选择");
        List<String> conflictDetails = new ArrayList<>();
        for (String id : instanceIds) {
            Map<String,Object> instance = instance(id);
            if (!"available".equals(instance.get("physical_status")))
                throw new ApiError(409, "GATE_AVAILABILITY",
                    instance.get("asset_code") + " 当前不可借用");
            var reserved = db.queryForList("""
                SELECT p.name,rv.planned_start,rv.planned_end,i.asset_code
                FROM reservation rv
                JOIN borrow_line l ON l.line_id=rv.line_id
                JOIN borrow_request r ON r.request_id=l.request_id
                JOIN project p ON p.project_id=r.project_id
                JOIN equipment_instance i ON i.instance_id=rv.instance_id
                WHERE rv.instance_id=? AND rv.status<>'released'
                  AND rv.planned_start<=? AND rv.planned_end>=?
                  AND (? IS NULL OR r.request_id<>?)
                """, id, end, start, excludeRequestId, excludeRequestId);
            var requested = db.queryForList("""
                SELECT p.name,l.planned_start,l.planned_end,i.asset_code
                FROM borrow_line l
                JOIN borrow_request r USING(request_id)
                JOIN project p USING(project_id)
                JOIN equipment_instance i ON i.instance_id=l.instance_id
                WHERE l.instance_id=? AND r.request_status IN ('approved','in_progress')
                  AND l.line_status IN ('pending_review','awaiting_confirmation','ready_for_checkout',
                    'checked_out','awaiting_inspection')
                  AND l.planned_start<=? AND l.planned_end>=?
                  AND (? IS NULL OR r.request_id<>?)
                  AND NOT EXISTS (SELECT 1 FROM reservation v
                    WHERE v.line_id=l.line_id AND v.status<>'released')
                """, id, end, start, excludeRequestId, excludeRequestId);
            for (var hit : reserved) conflictDetails.add(hit.get("asset_code") + "（" + hit.get("name") + "）");
            for (var hit : requested) conflictDetails.add(hit.get("asset_code") + "（" + hit.get("name") + "）");
        }
        if (!conflictDetails.isEmpty()) {
            String detail = String.join("、", conflictDetails.stream().limit(4).toList());
            throw new ApiError(409, "GATE_CONFLICT",
                "有 " + conflictDetails.size() + " 件设备档期冲突：" + detail + "；请更换实例或调整档期");
        }
    }

    public void assertVersion(JsonNode body, String field, int current) {
        Integer expected = optInt(body, field);
        if (expected != null && expected != current)
            throw new ApiError(409, "CONFLICT_VERSION", "数据已更新，请刷新",
                Map.of("current_version", current));
    }

    public void requireVersion(JsonNode body, String field, int current, Object latestState) {
        Integer expected = optInt(body, field);
        if (expected == null) throw ApiError.invalid();
        if (expected != current)
            throw new ApiError(409, "CONFLICT_VERSION", "数据已更新，请刷新",
                Map.of("current_version", current, "latest_state", latestState));
    }

    // ------------------------------------------------------------- helpers

    public Map<String,Object> requestOfLine(String lineId) {
        return request(line(lineId).get("request_id").toString());
    }

    public Map<String,Object> projectOfRequest(String requestId) {
        return project(request(requestId).get("project_id").toString());
    }

    public long count(String sql, Object... args) {
        Long value = db.queryForObject(sql, Long.class, args);
        return value == null ? 0 : value;
    }

    public void sql(String sql, Object... args) {
        db.update(sql, args);
    }

    private Object canonical(JsonNode node) {
        if (node.isObject()) {
            Map<String,Object> sorted = new TreeMap<>();
            node.properties().forEach(entry -> sorted.put(entry.getKey(), canonical(entry.getValue())));
            return sorted;
        }
        if (node.isArray()) return node.valueStream().map(this::canonical).toList();
        return node;
    }

    private String digest(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(value.getBytes(StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }

    public static String nowStamp() {
        return OffsetDateTime.now(ZONE)
            .format(DateTimeFormatter.ofPattern("yyyy-MM-dd'T'HH:mm:ss.SSSXXX"));
    }
}
