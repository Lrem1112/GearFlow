package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;
import static cn.gearflow.workflow.Workflow.*;

@RestController
@RequestMapping("/api")
class Inspections {
    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;

    Inspections(Workflow wf, JdbcTemplate db, ObjectMapper json) {
        this.wf = wf;
        this.db = db;
        this.json = json;
    }

    @PostMapping("/lines/{id}/inspect")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void inspect(@PathVariable String id, @RequestBody JsonNode body) {
        wf.cmd("inspect", id, body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            doInspect(id, body);
            return null;
        });
    }

    @PostMapping("/lines/inspect-batch")
    Object inspectBatch(@RequestBody JsonNode body) {
        return wf.cmd("inspect_batch", "lines", body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            List<String> lineIds = uniqueNonEmpty(body, "line_ids");
            JsonNode result = body.path("result");
            if (!result.isObject()) throw ApiError.invalid();
            List<Map<String,Object>> failed = new ArrayList<>();
            for (String lineId : lineIds) {
                try {
                    doInspect(lineId, result);
                } catch (ApiError error) {
                    Map<String,Object> item = new LinkedHashMap<>();
                    item.put("line_id", lineId);
                    item.put("message", error.getMessage());
                    failed.add(item);
                }
            }
            Map<String,Object> out = new LinkedHashMap<>();
            out.put("done", lineIds.size() - failed.size());
            out.put("failed", failed);
            return out;
        });
    }

    @PostMapping("/inspections/{id}/amend")
    Object amend(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("amend_inspection", id, body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            var rows = db.queryForList("""
                SELECT * FROM inspection_record WHERE inspection_id=? AND is_current FOR UPDATE
                """, id);
            if (rows.isEmpty())
                throw new ApiError(404, "NOT_FOUND", "验收记录不存在或已被后续版本替代");
            Map<String,Object> current = rows.getFirst();
            int expected = intField(body, "expected_version");
            if (expected != ((Number) current.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "验收记录已更新，请刷新",
                    Map.of("current_version", current.get("version")));
            String reason = requiredReason(body, "reason");
            List<String> supplement = arrayStrings(body, "supplement_evidence_ids");
            wf.checkEvidence(supplement, null);

            JsonNode missing = json.readTree(current.get("missing_items").toString());
            JsonNode damage = current.get("damage") == null ? null
                : json.readTree(current.get("damage").toString());
            if (damage != null) {
                Map<String,Object> updated = new LinkedHashMap<>();
                updated.put("damage_id", damage.path("damage_id").asString(""));
                updated.put("severity", damage.path("severity").asString(""));
                updated.put("description", optText(body, "description", 4000) != null
                    ? optText(body, "description", 4000)
                    : damage.path("description").asString(""));
                String responsibility = optText(body, "responsibility_kind", 16);
                if (responsibility == null)
                    responsibility = damage.path("responsibility_kind").asString("");
                if (responsibility.isBlank() || !Set.of("user", "no_fault").contains(responsibility))
                    throw new ApiError(422, "GATE_RESPONSIBILITY_REQUIRED", "请给出责任结论");
                updated.put("responsibility_kind", responsibility);
                String responsible;
                if (body.has("responsible_user_id")) {
                    responsible = body.get("responsible_user_id").isNull()
                        ? null
                        : optText(body, "responsible_user_id", 64);
                } else {
                    responsible = damage.hasNonNull("responsible_user_id")
                        ? damage.get("responsible_user_id").asString() : null;
                }
                if ("no_fault".equals(responsibility)) {
                    responsible = null;
                } else if ("user".equals(responsibility)) {
                    if (responsible == null)
                        throw new ApiError(422, "GATE_RESPONSIBILITY_REQUIRED", "请选择具体责任人");
                    if (db.queryForList(
                        "SELECT 1 FROM account WHERE user_id=?", responsible).isEmpty())
                        throw new ApiError(404, "NOT_FOUND", "责任人不存在");
                }
                updated.put("responsible_user_id", responsible);
                updated.put("created_at", damage.path("created_at").asString(nowStamp()));
                damage = json.valueToTree(updated);
            }
            List<String> oldEvidence = new ArrayList<>();
            for (JsonNode idNode : json.readTree(current.get("evidence_ids").toString()))
                oldEvidence.add(idNode.asString());
            List<String> evidence = new ArrayList<>(oldEvidence);
            evidence.addAll(supplement);
            String note = optText(body, "note", 4000);
            if (note == null) note = current.get("note").toString();
            String newId = wf.nextCode("INS");
            db.update("UPDATE inspection_record SET is_current=FALSE WHERE inspection_id=?", id);
            db.update("""
                INSERT INTO inspection_record(inspection_id,line_id,result,inspector_id,inspected_at,
                version,is_current,previous_inspection_id,note,missing_items,damage,evidence_ids,
                amended_at,amended_by,amend_reason,supplement_evidence_ids)
                VALUES(?,?,?,?,?,?,1,?,?,?,?,?,NOW(3),?,?,?)
                """, newId, current.get("line_id"), current.get("result"),
                current.get("inspector_id"), current.get("inspected_at"),
                ((Number) current.get("version")).intValue() + 1, id, note,
                missing.toString(), damage == null ? null : damage.toString(),
                json.valueToTree(evidence).toString(), wf.uid(), reason,
                json.valueToTree(supplement).toString());
            for (String evidenceId : supplement)
                wf.bindEvidence(evidenceId, "inspection", newId);
            wf.audit("amend_inspection", newId, body);
            return inspectionView(newId);
        });
    }

    @PostMapping("/lines/{id}/loss-closure")
    @ResponseStatus(HttpStatus.CREATED)
    Object closeLoss(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("close_loss", id, body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            String reason = requiredReason(body, "reason");
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            Map<String,Object> request = wf.request(line.get("request_id").toString());
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            String projectId = text(body, "project_id", 64);
            if (!project.get("project_id").toString().equals(projectId)
                && !project.get("project_code").toString().equals(projectId))
                throw new ApiError(404, "NOT_FOUND", "该明细不属于这个项目");
            if (!"checked_out".equals(line.get("line_status")))
                throw new ApiError(409, "LINE_STATE_INVALID", "只有已出库的设备可以登记遗失");
            if (line.get("return_id") != null)
                throw new ApiError(409, "LINE_STATE_INVALID", "该设备已提交归还，不能再登记遗失");
            if (!db.queryForList("""
                SELECT 1 FROM loss_closure WHERE line_id=? AND status='pending'
                """, id).isEmpty())
                throw new ApiError(409, "LINE_STATE_INVALID", "这台设备已提交遗失，等待负责人确认");
            String closureId = wf.nextCode("LOS");
            try {
                db.update("""
                    INSERT INTO loss_closure(closure_id,line_id,reason,admin_id,lead_id,status)
                    VALUES(?,?,?,?,?,'pending')
                    """, closureId, id, reason, wf.uid(), project.get("equipment_lead_id"));
            } catch (DuplicateKeyException e) {
                throw new ApiError(409, "LINE_STATE_INVALID", "这台设备已提交遗失，等待负责人确认");
            }
            wf.audit("close_loss", id, body);
            return lossView(closureId);
        });
    }

    @PostMapping("/lines/{id}/loss-confirmation")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void confirmLoss(@PathVariable String id, @RequestBody JsonNode body) {
        wf.cmd("confirm_loss", id, body,
            () -> {
                String requestId = wf.line(id).get("request_id").toString();
                wf.requireLead(
                    wf.project(wf.request(requestId).get("project_id").toString()));
            },
            () -> {
            String requestId = wf.line(id).get("request_id").toString();
            wf.lockRequest(requestId);
            var rows = db.queryForList("""
                SELECT * FROM loss_closure WHERE line_id=? AND status='pending'
                ORDER BY created_at DESC LIMIT 1 FOR UPDATE
                """, id);
            if (rows.isEmpty())
                throw new ApiError(404, "NOT_FOUND", "没有找到这条遗失记录");
            Map<String,Object> closure = rows.getFirst();
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            wf.lockInstance(line.get("instance_id").toString());
            Map<String,Object> request = wf.request(requestId);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireLead(project);
            if (!closure.get("lead_id").toString().equals(wf.uid()))
                throw new ApiError(403, "FORBIDDEN", "只有本项目负责人可以确认遗失");
            if ("archived".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "项目已归档，不能再确认遗失");
            if (!"checked_out".equals(line.get("line_status")))
                throw new ApiError(409, "LINE_STATE_INVALID", "设备已不在已出库状态，不能确认遗失");
            String decision = text(body, "decision", 16);
            if (!Set.of("confirmed", "rejected").contains(decision)) throw ApiError.invalid();
            db.update("""
                UPDATE loss_closure SET status=?,confirmed_at=NOW(3) WHERE closure_id=?
                """, decision, closure.get("closure_id"));
            if ("confirmed".equals(decision)) {
                db.update("UPDATE borrow_line SET line_status='closed_lost' WHERE line_id=?", id);
                db.update("""
                    UPDATE equipment_instance SET physical_status='retired',version=version+1
                    WHERE instance_id=?
                    """, line.get("instance_id"));
                wf.releaseReservation(id);
                wf.markAffected(line.get("instance_id").toString(), "loss",
                    closure.get("reason").toString());
                wf.maybeCompleteRequest(line.get("request_id").toString());
            }
            wf.audit("close_loss", id, body);
            return null;
        });
    }

    // ------------------------------------------------------------ helpers

    private void doInspect(String lineId, JsonNode body) {
        String requestId = wf.line(lineId).get("request_id").toString();
        wf.lockRequest(requestId);
        wf.lockLine(lineId);
        Map<String,Object> line = wf.line(lineId);
        wf.lockInstance(line.get("instance_id").toString());
        Map<String,Object> instance = wf.asset(line.get("instance_id").toString());
        if (!"awaiting_inspection".equals(line.get("line_status")))
            throw new ApiError(409, "LINE_STATE_INVALID", "只有待验收的明细可以提交验收");
        if (!"awaiting_inspection".equals(instance.get("physical_status")))
            throw new ApiError(409, "LINE_STATE_INVALID", "设备当前不是待验收状态");
        if (!db.queryForList("""
            SELECT 1 FROM loss_closure WHERE line_id=? AND status='pending'
            """, lineId).isEmpty())
            throw new ApiError(409, "LINE_STATE_INVALID", "该设备已登记遗失，等待负责人确认");

        if (!body.has("evidence_ids") || !body.get("evidence_ids").isArray())
            throw ApiError.invalid();
        List<String> evidence = new ArrayList<>(new LinkedHashSet<>(arrayStrings(body, "evidence_ids")));
        wf.checkEvidence(evidence, null);
        boolean hasCloseup = false;
        for (String evidenceId : evidence)
            if ("damage_closeup".equals(wf.evidencePurpose(evidenceId))) hasCloseup = true;

        JsonNode damageInput = body.get("damage");
        Map<String,Object> damage = null;
        if (damageInput != null && !damageInput.isNull()) {
            if (!damageInput.isObject()) throw ApiError.invalid();
            String severity = optText(damageInput, "severity", 16);
            if (severity == null || !Set.of("minor", "moderate", "severe").contains(severity))
                throw new ApiError(422, "GATE_DAMAGE_INCOMPLETE", "请选择损坏等级");
            String description = optText(damageInput, "description", 4000);
            if (description == null)
                throw new ApiError(422, "GATE_DAMAGE_INCOMPLETE", "请填写损坏部位与具体故障描述");
            String responsibility = optText(damageInput, "responsibility_kind", 16);
            if (responsibility == null
                || !Set.of("user", "no_fault").contains(responsibility))
                throw new ApiError(422, "GATE_RESPONSIBILITY_REQUIRED", "请给出责任结论");
            String responsible = null;
            if (responsibility.equals("user")) {
                JsonNode holder = damageInput.get("responsible_user_id");
                if (holder == null || !holder.isString() || holder.asString().isBlank())
                    throw new ApiError(422, "GATE_RESPONSIBILITY_REQUIRED", "请选择具体责任人");
                responsible = holder.asString().strip();
            }
            if (responsible != null && db.queryForList(
                "SELECT 1 FROM account WHERE user_id=?", responsible).isEmpty())
                throw new ApiError(404, "NOT_FOUND", "责任人不存在");
            if (!hasCloseup)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "损坏定损必须上传至少一张特写");
            damage = new LinkedHashMap<>();
            damage.put("damage_id", wf.nextCode("DMG"));
            damage.put("severity", severity);
            damage.put("description", description);
            damage.put("responsibility_kind", responsibility);
            damage.put("responsible_user_id", responsible);
            damage.put("created_at", nowStamp());
        }

        List<Map<String,Object>> missing = new ArrayList<>();
        JsonNode missingInput = body.get("missing_items");
        if (missingInput == null || !missingInput.isArray()) throw ApiError.invalid();
        for (JsonNode item : missingInput) {
            if (!item.isObject()) throw ApiError.invalid();
            int expected = intField(item, "expected_qty");
            int actual = intField(item, "actual_qty");
            if (actual >= expected) continue;
            Map<String,Object> row = new LinkedHashMap<>();
            row.put("accessory_id", text(item, "accessory_id", 36));
            row.put("name", text(item, "name", 100));
            row.put("unit", text(item, "unit", 32));
            row.put("expected_qty", expected);
            row.put("actual_qty", actual);
            missing.add(row);
        }
        String requested = text(body, "result", 16);
        if (!Set.of("intact", "abnormal").contains(requested)) throw ApiError.invalid();
        if ("abnormal".equals(requested) && damage == null && missing.isEmpty())
            throw new ApiError(422, "GATE_DAMAGE_INCOMPLETE", "异常验收至少选一项：损坏 / 配件缺失");
        if (damage == null && missing.isEmpty() && evidence.isEmpty()
            && optText(body, "location_description", 500) == null) {
            var receipt = db.queryForList("""
                SELECT r.record_id FROM handover_record r
                WHERE r.line_id=? AND r.kind='receive'
                ORDER BY r.occurred_at DESC,r.record_id DESC LIMIT 1
                """, lineId);
            boolean hasReceipt = false;
            if (!receipt.isEmpty()) {
                String recordId = receipt.getFirst().get("record_id").toString();
                hasReceipt = !db.queryForList(
                    "SELECT 1 FROM handover_evidence WHERE record_id=?", recordId).isEmpty()
                    || !db.queryForList("""
                        SELECT 1 FROM handover_record WHERE record_id=?
                        AND location_description IS NOT NULL AND location_description<>''
                        """, recordId).isEmpty();
            }
            if (!hasReceipt)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "本批缺归还留证：补一张总体照片或位置描述");
        }

        boolean abnormal = damage != null || !missing.isEmpty();
        List<String> notes = new ArrayList<>();
        if (damage != null) notes.add(damage.get("description").toString());
        if (!missing.isEmpty()) notes.add("缺件 " + missing.size() + " 项");
        String note = abnormal ? String.join("；", notes) : "外观与功能正常";
        String inspectionId = wf.nextCode("INS");
        for (String evidenceId : evidence)
            wf.bindEvidence(evidenceId, "inspection", inspectionId);
        db.update("""
            INSERT INTO inspection_record(inspection_id,line_id,result,inspector_id,inspected_at,
            version,is_current,previous_inspection_id,note,missing_items,damage,evidence_ids)
            VALUES(?,?,?,?,NOW(3),1,1,NULL,?,?,?,?)
            """, inspectionId, lineId, abnormal ? "abnormal" : "intact", wf.uid(), note,
            json.valueToTree(missing).toString(),
            damage == null ? null : json.valueToTree(damage).toString(),
            json.valueToTree(evidence).toString());

        db.update("UPDATE borrow_line SET line_status='inspected' WHERE line_id=?", lineId);
        db.update("""
            UPDATE equipment_instance SET physical_status=?,version=version+1
            WHERE instance_id=?
            """, damage != null ? "under_repair" : "available", line.get("instance_id"));
        wf.releaseReservation(lineId);
        if (damage != null)
            wf.markAffected(line.get("instance_id").toString(), "damage_inspection",
                damage.get("description").toString());
        wf.maybeCompleteRequest(line.get("request_id").toString());
        wf.audit("inspect", lineId, body);
    }

    private Map<String,Object> inspectionView(String id) {
        Map<String,Object> row = wf.one(db.queryForList("""
            SELECT i.inspection_id,i.line_id,i.result,i.inspector_id,
            DATE_FORMAT(i.inspected_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS inspected_at,
            i.version,i.is_current,i.previous_inspection_id,i.note,i.missing_items,i.damage,
            i.evidence_ids,
            DATE_FORMAT(i.amended_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS amended_at,
            i.amended_by,i.amend_reason,i.supplement_evidence_ids,
            u.display_name AS inspector_name,
            a.display_name AS amended_by_name
            FROM inspection_record i
            JOIN account u ON u.user_id=i.inspector_id
            LEFT JOIN account a ON a.user_id=i.amended_by
            WHERE i.inspection_id=?
            """, id));
        wf.decode(row);
        return row;
    }

    private Map<String,Object> lossView(String id) {
        return wf.one(db.queryForList("""
            SELECT closure_id,line_id,reason,admin_id,lead_id,
            DATE_FORMAT(confirmed_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS confirmed_at,status
            FROM loss_closure WHERE closure_id=?
            """, id));
    }
}
