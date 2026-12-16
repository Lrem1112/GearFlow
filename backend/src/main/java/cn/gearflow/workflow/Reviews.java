package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;
import static cn.gearflow.workflow.Workflow.*;

@RestController
@RequestMapping("/api")
class Reviews {
    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;

    Reviews(Workflow wf, JdbcTemplate db, ObjectMapper json) {
        this.wf = wf;
        this.db = db;
        this.json = json;
    }

    @PostMapping("/lines/{id}/review")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void review(@PathVariable String id, @RequestBody(required = false) JsonNode body) {
        JsonNode input = body == null ? json.createObjectNode() : body;
        wf.cmd("record_review", id, input,
            () -> requireNonLeadManagerForLine(id),
            () -> {
            String requestId = wf.line(id).get("request_id").toString();
            Map<String,Object> request = wf.lockRequest(requestId);
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批批次可以核查",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(requestId)));
            if ("awaiting_confirmation".equals(line.get("line_status")))
                throw new ApiError(409, "GATE_CONFIRMATION_PENDING", "该明细等待负责人确认，暂不能核查");
            if ("passed".equals(line.get("review_result")))
                throw new ApiError(409, "LINE_STATE_INVALID", "该明细已核查通过");
            wf.requireVersion(input, "expected_revision",
                ((Number) line.get("revision")).intValue(), wf.batch(requestId));
            db.update("UPDATE borrow_line SET review_result='passed' WHERE line_id=?", id);
            wf.audit("record_review", id, input);
            return null;
        });
    }

    @DeleteMapping("/lines/{id}/review")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void clearReview(@PathVariable String id,
                     @RequestParam(name = "expected_revision") Integer expectedRevision) {
        wf.cmdNoKey("record_review", id, json.createObjectNode(), () -> {
            String requestId = wf.line(id).get("request_id").toString();
            Map<String,Object> request = wf.lockRequest(requestId);
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批批次可以取消核查",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(requestId)));
            if (expectedRevision != ((Number) line.get("revision")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "数据已更新，请刷新",
                    Map.of("current_version", line.get("revision"),
                        "latest_state", wf.batch(requestId)));
            db.update("UPDATE borrow_line SET review_result='unreviewed' WHERE line_id=?", id);
            return null;
        });
    }

    @PostMapping("/requests/{id}/batch-review")
    Object batchReview(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("batch_review", id, body,
            () -> requireNonLeadManagerForRequest(id),
            () -> {
            Map<String,Object> request = wf.lockRequest(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批批次可以批量核查",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            int version = intField(body, "expected_version");
            if (version != ((Number) request.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "申请版本已变化，请刷新",
                    Map.of("current_version", request.get("version"), "latest_state", wf.batch(id)));
            int affected = db.update("""
                UPDATE borrow_line SET review_result='passed'
                WHERE request_id=? AND line_status<>'cancelled'
                  AND review_result='unreviewed' AND lead_confirmation='not_applicable'
                """, id);
            wf.audit("batch_review", id, body);
            return Map.of("affected", affected);
        });
    }

    @PostMapping("/lines/{id}/propose-change")
    Object proposeChange(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("propose_change", id, body,
            () -> requireNonLeadManagerForLine(id),
            () -> {
            String requestId = wf.line(id).get("request_id").toString();
            Map<String,Object> request = wf.lockRequest(requestId);
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批批次可以调配实例",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(requestId)));
            String newInstance = text(body, "new_instance_id", 36);
            if (newInstance.equals(line.get("instance_id").toString()))
                throw new ApiError(409, "LINE_STATE_INVALID", "新实例与当前实例相同");
            wf.requireVersion(body, "expected_revision",
                ((Number) line.get("revision")).intValue(), wf.batch(requestId));
            Map<String,Object> spare = wf.asset(newInstance);
            Map<String,Object> current = wf.asset(line.get("instance_id").toString());
            if (!current.get("type_id").equals(spare.get("type_id")))
                throw new ApiError(422, "SPEC_INVALID", "调配换机必须使用同型号（SPU 一致）设备");
            if (!db.queryForList("""
                SELECT 1 FROM borrow_line WHERE request_id=? AND line_id<>?
                AND instance_id=? AND line_status<>'cancelled'
                """, line.get("request_id"), id, newInstance).isEmpty())
                throw new ApiError(409, "LINE_STATE_INVALID", "该设备已在本批次中，请选择其他实例");
            if (!"available".equals(spare.get("physical_status")))
                throw new ApiError(409, "GATE_AVAILABILITY",
                    spare.get("asset_code") + " 当前不可借用");
            String from = line.get("instance_id").toString();
            String reason = optText(body, "reason", 2000);
            db.update("""
                UPDATE borrow_line SET previous_instance_id=?,previous_planned_start=planned_start,
                previous_planned_end=planned_end,instance_id=?,revision=revision+1,
                review_result='unreviewed',lead_confirmation='pending',
                line_status='awaiting_confirmation',change_reason=?
                WHERE line_id=?
                """, from, newInstance,
                reason == null ? "管理员调配 " + spare.get("asset_code") : reason, id);
            db.update("UPDATE borrow_request SET version=version+1 WHERE request_id=?",
                line.get("request_id"));
            wf.audit("propose_change", id, body);
            return wf.lineView(wf.line(id));
        });
    }

    @PostMapping("/confirmations/{confirmationId}/decision")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void decide(@PathVariable String confirmationId, @RequestBody JsonNode body) {
        wf.cmd("confirm_change", confirmationId, body,
            () -> requireLeadForLine(confirmationLineId(confirmationId)),
            () -> {
            String lineId = confirmationLineId(confirmationId);
            String requestId = wf.line(lineId).get("request_id").toString();
            Map<String,Object> request = wf.lockRequest(requestId);
            wf.lockLine(lineId);
            Map<String,Object> line = wf.line(lineId);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireLead(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "该申请已不在待审批状态",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(requestId)));
            if (!"pending".equals(line.get("lead_confirmation")))
                throw new ApiError(409, "LINE_STATE_INVALID", "该变更已处理或无需确认");
            String decision = text(body, "decision", 16);
            if (!Set.of("accepted", "rejected").contains(decision)) throw ApiError.invalid();
            wf.assertVersion(body, "expected_revision", ((Number) line.get("revision")).intValue());
            String confirmation = wf.nextCode("CONF");
            String note = optText(body, "note", 2000);
            db.update("""
                INSERT INTO lead_confirmation(confirmation_id,line_id,line_revision,decision,
                decided_by,decided_at,note) VALUES(?,?,?,?,?,NOW(3),?)
                """, confirmation, lineId, line.get("revision"), decision, wf.uid(),
                note == null ? ("accepted".equals(decision) ? "负责人接受调配" : "负责人拒绝调配") : note);
            db.update("""
                UPDATE borrow_line SET lead_confirmation=?,line_status='pending_review',
                review_result='unreviewed' WHERE line_id=?
                """, decision, lineId);
            db.update("UPDATE borrow_request SET version=version+1 WHERE request_id=?",
                line.get("request_id"));
            wf.audit("confirm_change", lineId, body);
            return null;
        });
    }

    @PostMapping("/requests/{id}/approve")
    Object approve(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("approve", id, body,
            () -> requireNonLeadManagerForRequest(id),
            () -> {
            Map<String,Object> request = wf.lockRequest(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "该申请当前不能批准",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            int version = intField(body, "expected_version");
            if (version != ((Number) request.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "清单已变更，请重新核查",
                    Map.of("current_version", request.get("version"), "latest_state", wf.batch(id)));
            List<Map<String,Object>> active = db.queryForList("""
                SELECT line_id,instance_id,
                DATE_FORMAT(planned_start,'%Y-%m-%d') AS planned_start,
                DATE_FORMAT(planned_end,'%Y-%m-%d') AS planned_end
                FROM borrow_line WHERE request_id=? AND line_status<>'cancelled' ORDER BY line_id
                """, id);
            if (active.isEmpty())
                throw new ApiError(422, "GATE_EMPTY", "该批次有效明细已全部取消，不能批准");
            Map<String,Object> batch = wf.batch(id);
            Map<?,?> gate = (Map<?,?>) batch.get("gate");
            if (!Boolean.TRUE.equals(gate.get("ok"))) {
                Map<?,?> item = ((List<?>) gate.get("items")).stream()
                    .map(raw -> (Map<?,?>) raw)
                    .filter(raw -> Boolean.FALSE.equals(raw.get("ok"))).findFirst().orElseThrow();
                String key = item.get("key").toString();
                String code = switch (key) {
                    case "review" -> "GATE_REVIEW_INCOMPLETE";
                    case "confirmation" -> "GATE_CONFIRMATION_PENDING";
                    default -> "GATE_AVAILABILITY";
                };
                throw new ApiError(409, code, item.get("detail").toString());
            }
            List<String> instances = active.stream().map(line -> line.get("instance_id").toString())
                .sorted().toList();
            lockInstances(instances);
            for (String instanceId : instances) {
                Map<String,Object> asset = wf.asset(instanceId);
                if (!"available".equals(asset.get("physical_status")))
                    throw new ApiError(409, "GATE_AVAILABILITY",
                        asset.get("asset_code") + " 当前不可借用");
            }
            for (var line : active) {
                var conflicts = wf.conflicts(wf.line(line.get("line_id").toString()));
                if (!conflicts.isEmpty())
                    throw new ApiError(409, "GATE_CONFLICT",
                        "批准时发现档期冲突：" + conflicts.size() + " 条重叠占用");
            }
            db.update("""
                UPDATE borrow_request SET request_status='approved',approved_by=?,
                decided_at=NOW(3),version=version+1 WHERE request_id=?
                """, wf.uid(), id);
            for (var line : active) {
                db.update("UPDATE borrow_line SET line_status='ready_for_checkout' WHERE line_id=?",
                    line.get("line_id"));
                db.update("""
                    INSERT INTO reservation(reservation_id,line_id,instance_id,project_id,project_code,
                    project_name,lead_id,planned_start,planned_end,status)
                    VALUES(?,?,?,?,?,?,?,?,?,'valid')
                    ON DUPLICATE KEY UPDATE instance_id=VALUES(instance_id),project_id=VALUES(project_id),
                    project_code=VALUES(project_code),project_name=VALUES(project_name),
                    lead_id=VALUES(lead_id),planned_start=VALUES(planned_start),
                    planned_end=VALUES(planned_end),status='valid'
                    """, wf.nextCode("RES"), line.get("line_id"), line.get("instance_id"),
                    project.get("project_id"), project.get("project_code"), project.get("name"),
                    project.get("equipment_lead_id"), line.get("planned_start"), line.get("planned_end"));
            }
            if ("initial".equals(request.get("request_type")))
                db.update("UPDATE project SET project_status='active' WHERE project_id=?",
                    project.get("project_id"));
            wf.audit("approve", id, body);
            return wf.batch(id);
        });
    }

    @PostMapping("/requests/{id}/reject")
    Object reject(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("reject", id, body,
            () -> requireNonLeadManagerForRequest(id),
            () -> {
            Map<String,Object> request = wf.lockRequest(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批批次可以驳回",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            int version = intField(body, "expected_version");
            if (version != ((Number) request.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "清单已变更，请刷新",
                    Map.of("current_version", request.get("version"), "latest_state", wf.batch(id)));
            String reason = requiredReason(body, "reason");
            db.update("""
                UPDATE borrow_request SET request_status='rejected',reject_reason=?,
                decided_at=NOW(3),version=version+1 WHERE request_id=?
                """, reason, id);
            db.update("""
                UPDATE borrow_line SET line_status='rejected'
                WHERE request_id=? AND line_status<>'cancelled'
                """, id);
            if ("initial".equals(request.get("request_type")))
                db.update("UPDATE project SET project_status='rejected' WHERE project_id=?",
                    project.get("project_id"));
            wf.audit("reject", id, body);
            return wf.batch(id);
        });
    }

    private void lockInstances(List<String> instanceIds) {
        if (instanceIds.isEmpty()) return;
        String marks = String.join(",", Collections.nCopies(instanceIds.size(), "?"));
        db.queryForList("SELECT instance_id FROM equipment_instance WHERE instance_id IN ("
            + marks + ") ORDER BY instance_id FOR UPDATE", instanceIds.toArray());
    }

    private void requireNonLeadManagerForRequest(String requestId) {
        wf.requireManager();
        wf.requireNonLeadManager(
            wf.project(wf.request(requestId).get("project_id").toString()));
    }

    private void requireNonLeadManagerForLine(String lineId) {
        wf.requireManager();
        requireNonLeadManagerForRequest(wf.line(lineId).get("request_id").toString());
    }

    private void requireLeadForLine(String lineId) {
        String requestId = wf.line(lineId).get("request_id").toString();
        wf.requireLead(wf.project(wf.request(requestId).get("project_id").toString()));
    }

    private String confirmationLineId(String confirmationId) {
        var lineRows = db.queryForList(
            "SELECT line_id FROM borrow_line WHERE line_id=?", confirmationId);
        if (!lineRows.isEmpty()) return confirmationId;
        return wf.one(db.queryForList(
            "SELECT line_id FROM lead_confirmation WHERE confirmation_id=?", confirmationId))
            .get("line_id").toString();
    }
}
