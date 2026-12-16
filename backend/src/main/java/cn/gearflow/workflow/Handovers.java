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
class Handovers {
    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;

    Handovers(Workflow wf, JdbcTemplate db, ObjectMapper json) {
        this.wf = wf;
        this.db = db;
        this.json = json;
    }

    // ----------------------------------------------------------- checkout

    @PostMapping("/handovers/checkout")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void checkout(@RequestBody JsonNode body) {
        wf.cmd("checkout", "handovers", body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            List<String> lineIds = uniqueNonEmpty(body, "line_ids");
            JsonNode proof = body.path("proof");
            if (!proof.isObject()) throw ApiError.invalid();
            List<String> evidence = wf.evidenceIds(proof);
            String location = optText(proof, "location_description", 500);
            if (evidence.isEmpty() && location == null)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "出库需总体照片或位置描述（二选一）");

            lockRequests(requestIdsForLines(lineIds));
            lockLines(lineIds);
            List<Map<String,Object>> rows = lineIds.stream().map(wf::line).toList();
            Map<String,String> instances = new TreeMap<>();
            for (Map<String,Object> line : rows) {
                String instanceId = line.get("instance_id").toString();
                if (instances.put(instanceId, line.get("line_id").toString()) != null)
                    throw new ApiError(422, "GATE_CONFLICT", "同一设备不能在同一批次重复出库");
            }
            lockInstances(new ArrayList<>(instances.keySet()));
            wf.checkEvidence(evidence, "handover_general");

            String today = today();
            String projectId = null;
            for (Map<String,Object> line : rows) {
                String lineId = line.get("line_id").toString();
                Map<String,Object> request = wf.request(line.get("request_id").toString());
                Map<String,Object> project = wf.project(request.get("project_id").toString());
                if (projectId == null) projectId = project.get("project_id").toString();
                else if (!projectId.equals(project.get("project_id").toString()))
                    throw new ApiError(400, "FORM_INVALID", "一次出库只能包含同一项目的设备");
                if (!"active".equals(project.get("project_status")))
                    throw new ApiError(409, "PROJECT_STATE_INVALID", "项目当前不能出库");
                if (!Set.of("approved", "in_progress").contains(request.get("request_status")))
                    throw new ApiError(409, "BATCH_STATE_INVALID", "申请当前不能出库");
                if (!"ready_for_checkout".equals(line.get("line_status")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "设备当前不是待出库状态");
                if (wf.disruptionForLine(lineId) != null)
                    throw new ApiError(409, "RESERVATION_DISRUPTED", "原预约处于受阻状态，需复核放行或取消换机");
                if (today.compareTo(line.get("planned_start").toString()) < 0)
                    throw new ApiError(422, "OUT_OF_BOOKING_WINDOW", "未到取机日期，禁止提前出库");
                if (today.compareTo(line.get("planned_end").toString()) > 0)
                    throw new ApiError(422, "OUT_OF_BOOKING_WINDOW", "已超过预约结束日，逾期不可出库");
                Map<String,Object> asset = wf.asset(line.get("instance_id").toString());
                if (!"available".equals(asset.get("physical_status")))
                    throw new ApiError(409, "GATE_AVAILABILITY", asset.get("asset_code") + " 当前不可出库");
                Map<String,Object> reservation = wf.reservationView(lineId);
                if (reservation == null || !"valid".equals(reservation.get("reservation_status")))
                    throw new ApiError(409, "GATE_AVAILABILITY", asset.get("asset_code") + " 缺少有效预约");
            }

            JsonNode notes = proof.path("line_notes");
            String anchor = null;
            for (String lineId : lineIds) {
                Map<String,Object> line = wf.line(lineId);
                String instanceId = line.get("instance_id").toString();
                db.update("UPDATE borrow_line SET line_status='checked_out' WHERE line_id=?", lineId);
                db.update("""
                    UPDATE equipment_instance SET physical_status='in_use',version=version+1
                    WHERE instance_id=?
                    """, instanceId);
                db.update("UPDATE reservation SET status='checked_out' WHERE line_id=? AND status='valid'",
                    lineId);
                db.update("""
                    UPDATE borrow_request SET request_status='in_progress'
                    WHERE request_id=? AND request_status='approved'
                    """, line.get("request_id"));
                String recordId = wf.nextCode("HND");
                String note = notes.isObject() && notes.has(lineId) && notes.get(lineId).isString()
                    ? notes.get(lineId).asString().strip() : null;
                insertRecord(recordId, lineId, "checkout", location, note, evidence);
                snapshot(recordId, lineId, instanceId);
                if (anchor == null) anchor = recordId;
                wf.audit("checkout", lineId, body);
            }
            for (String evidenceId : evidence) wf.bindEvidence(evidenceId, "handover", anchor);
            return null;
        });
    }

    @PostMapping("/handovers/emergency-swap")
    Object emergencySwap(@RequestBody JsonNode body) {
        return wf.cmdIndependent("emergency_swap", "handovers", body,
            () -> {
                wf.requireManager();
                Map<String,Object> faultyLine = wf.line(text(body, "faulty_line_id", 64));
                Map<String,Object> request =
                    wf.request(faultyLine.get("request_id").toString());
                wf.requireNonLeadManager(
                    wf.project(request.get("project_id").toString()));
            },
            () -> {
            Map<String,Object> faultyLine = wf.line(text(body, "faulty_line_id", 64));
            String faultyLineId = faultyLine.get("line_id").toString();
            String faultyInstanceId = faultyLine.get("instance_id").toString();
            Map<String,Object> request = wf.request(faultyLine.get("request_id").toString());
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            wf.requireNonLeadManager(project);
            String reason = requiredReason(body, "fault_reason");
            if (!boolField(body, "lead_confirmed"))
                throw new ApiError(409, "GATE_CONFIRMATION_PENDING", "应急换机须取得项目设备负责人现场确认");
            Map<String,Object> faulty = wf.asset(faultyInstanceId);
            String spareId = text(body, "spare_instance_id", 36);
            if (spareId.equals(faultyInstanceId))
                throw new ApiError(400, "FORM_INVALID", "备用机不能与原故障机相同");
            JsonNode receiveProof = body.path("receive_proof");
            List<String> receiveEvidence = receiveProof.isObject() ? wf.evidenceIds(receiveProof) : List.of();
            String receiveLocation = receiveProof.isObject()
                ? optText(receiveProof, "location_description", 500) : null;

            // Phase 1: receive the faulty device. This phase commits by itself so that a
            // later spare failure cannot roll the receipt back (contract #36 item 9).
            wf.inTx(() -> {
                Map<String,Object> locked = wf.lockLine(faultyLineId);
                if (emergencyReceiveRecord(faultyLineId) != null) return null;
                if (!"checked_out".equals(locked.get("line_status")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "只有已出库设备可发起现场应急换机");
                if (!db.queryForList("""
                    SELECT 1 FROM loss_closure WHERE line_id=? AND status='pending'
                    """, faultyLineId).isEmpty())
                    throw new ApiError(409, "LINE_STATE_INVALID", "该设备已登记遗失，等待负责人确认");
                String lockedInstanceId = locked.get("instance_id").toString();
                Map<String,Object> lockedAsset = wf.lockInstance(lockedInstanceId);
                if (!"in_use".equals(lockedAsset.get("physical_status")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "故障设备当前不是使用中状态");
                wf.checkEvidence(receiveEvidence, "handover_general");

                db.update("UPDATE borrow_line SET line_status='awaiting_inspection' WHERE line_id=?",
                    faultyLineId);
                db.update("""
                    UPDATE equipment_instance SET physical_status='awaiting_inspection',version=version+1
                    WHERE instance_id=?
                    """, lockedInstanceId);
                String receiveRecord = wf.nextCode("HND");
                insertRecord(receiveRecord, faultyLineId, "receive",
                    receiveLocation == null ? "现场应急换机交回待检区" : receiveLocation,
                    EMERGENCY_RECEIVE_PREFIX + reason, receiveEvidence);
                for (String evidenceId : receiveEvidence)
                    wf.bindEvidence(evidenceId, "handover", receiveRecord);
                return null;
            });

            // Phase 2: check out the spare. Failure leaves the phase-1 receipt committed;
            // retries find the receipt marker and only re-run this phase. Every check
            // that concerns the spare lives here, so a missing or unusable spare can
            // never prevent the faulty device from being received (contract #36 item 9).
            return wf.inTx(() -> {
                wf.lockLine(faultyLineId);
                // A concurrent same-key request may have committed the swap and its
                // replay result in the same transaction; return that result. A new key
                // for an already completed line must not receive the old success.
                Object cached = wf.cachedCurrentResult("emergency_swap");
                if (cached != null) return cached;
                if (completedSwap(faultyLineId))
                    throw new ApiError(409, "LINE_STATE_INVALID", "该设备已完成应急换机");
                Map<String,Object> lockedSpare = wf.lockInstance(spareId);
                if (!faulty.get("type_id").equals(lockedSpare.get("type_id")))
                    throw new ApiError(422, "SPEC_INVALID", "应急换机仅限同型号（SPU 一致）备用机");
                JsonNode checkoutProof = body.path("checkout_proof");
                if (!checkoutProof.isObject()) throw ApiError.invalid();
                List<String> evidence = wf.evidenceIds(checkoutProof);
                String location = optText(checkoutProof, "location_description", 500);
                if (evidence.isEmpty() && location == null)
                    throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "备用机出库需总体照片或位置描述");
                String today = today();
                String end = faultyLine.get("planned_end").toString();
                if (today.compareTo(end) > 0)
                    throw new ApiError(422, "OUT_OF_BOOKING_WINDOW", "原借用周期已结束，请重新提交追加申请");
                if (!"available".equals(lockedSpare.get("physical_status")))
                    throw new ApiError(409, "GATE_AVAILABILITY", "备用机当前不可出库");
                wf.validateSelection(List.of(spareId), today, end, null);
                wf.checkEvidence(evidence, "handover_general");

                String spareLineId = wf.nextCode("LINE");
                db.update("""
                    INSERT INTO borrow_line(line_id,request_id,instance_id,planned_start,planned_end,
                    line_status,review_result,lead_confirmation,revision,previous_instance_id,
                    previous_planned_start,previous_planned_end,change_reason)
                    VALUES(?,?,?,?,?,'checked_out','passed','accepted',1,?,?,?,?)
                    """, spareLineId, faultyLine.get("request_id"), spareId, today, end,
                    faultyInstanceId, faultyLine.get("planned_start"),
                    faultyLine.get("planned_end"), "应急换机替代 " + faulty.get("asset_code") + "：" + reason);
                db.update("""
                    INSERT INTO reservation(reservation_id,line_id,instance_id,project_id,project_code,
                    project_name,lead_id,planned_start,planned_end,status)
                    VALUES(?,?,?,?,?,?,?,?,?,'checked_out')
                    """, wf.nextCode("RES"), spareLineId, spareId, project.get("project_id"),
                    project.get("project_code"), project.get("name"), project.get("equipment_lead_id"),
                    today, end);
                db.update("""
                    UPDATE equipment_instance SET physical_status='in_use',version=version+1
                    WHERE instance_id=?
                    """, spareId);

                String checkoutRecord = wf.nextCode("HND");
                insertRecord(checkoutRecord, spareLineId, "checkout", location,
                    "应急换机出库（替 " + faulty.get("asset_code") + "）", evidence);
                snapshot(checkoutRecord, spareLineId, spareId);
                for (String evidenceId : evidence)
                    wf.bindEvidence(evidenceId, "handover", checkoutRecord);

                String swapId = wf.nextCode("SWP");
                db.update("""
                    INSERT INTO emergency_swap(swap_id,project_id,faulty_line_id,faulty_instance_id,
                    spare_line_id,spare_instance_id,operator_id,fault_reason,occurred_at)
                    VALUES(?,?,?,?,?,?,?,?,NOW(3))
                    """, swapId, project.get("project_id"), faultyLineId,
                    faultyInstanceId, spareLineId, spareId, wf.uid(), reason);
                wf.audit("emergency_swap", faultyLineId, body);
                Map<String,Object> result = new LinkedHashMap<>();
                result.put("swap_id", swapId);
                result.put("faulty_line_id", faultyLineId);
                result.put("spare_line_id", spareLineId);
                result.put("spare_reservation_id", db.queryForObject(
                    "SELECT reservation_id FROM reservation WHERE line_id=?", String.class, spareLineId));
                // Commit the replay result together with the swap so a crash between
                // the phase-2 commit and a separate cache write cannot strand the caller.
                wf.cacheCurrentResult("emergency_swap", result);
                return result;
            });
        });
    }

    private static final String EMERGENCY_RECEIVE_PREFIX = "现场故障应急换机接收：";

    private String emergencyReceiveRecord(String lineId) {
        var rows = db.queryForList("""
            SELECT record_id FROM handover_record
            WHERE line_id=? AND kind='receive' AND note LIKE ?
            ORDER BY occurred_at DESC,record_id DESC LIMIT 1
            """, lineId, EMERGENCY_RECEIVE_PREFIX + "%");
        return rows.isEmpty() ? null : rows.getFirst().get("record_id").toString();
    }

    private boolean completedSwap(String faultyLineId) {
        return !db.queryForList(
            "SELECT 1 FROM emergency_swap WHERE faulty_line_id=?", faultyLineId).isEmpty();
    }

    // ------------------------------------------------------------- return

    @PostMapping("/projects/{code}/return-declarations")
    @ResponseStatus(HttpStatus.CREATED)
    Object declareReturn(@PathVariable String code, @RequestBody JsonNode body) {
        return wf.cmd("declare_return", code, body,
            () -> wf.requireLead(wf.project(code)),
            () -> {
            Map<String,Object> project = wf.project(code);
            wf.requireLead(project);
            if ("archived".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "项目已归档，不能再归还设备");
            List<String> lineIds = uniqueNonEmpty(body, "line_ids");
            JsonNode input = body.path("input");
            if (!input.isObject()) throw ApiError.invalid();
            List<String> evidence = wf.evidenceIds(input);
            String location = optText(input, "location_description", 500);
            if (evidence.isEmpty() && location == null)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "归还需一张总体照片或一个归还地点（二选一）");
            wf.checkEvidence(evidence, "handover_general");
            lockLines(lineIds);
            boolean early = false;
            for (String lineId : lineIds) {
                Map<String,Object> line = wf.line(lineId);
                Map<String,Object> request = wf.request(line.get("request_id").toString());
                if (!project.get("project_id").equals(request.get("project_id")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "只能归还本项目的设备");
                if (!"checked_out".equals(line.get("line_status")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "设备当前不是已出库状态");
                if (!db.queryForList("""
                    SELECT 1 FROM loss_closure WHERE line_id=? AND status='pending'
                    """, lineId).isEmpty())
                    throw new ApiError(409, "LINE_STATE_INVALID", "该设备已登记遗失，等待负责人确认");
                if (line.get("return_id") != null)
                    throw new ApiError(409, "LINE_STATE_INVALID", "该设备已经提交过归还，等待库房签收");
                if (today().compareTo(line.get("planned_end").toString()) < 0) early = true;
            }
            String returnId = wf.nextCode("RET");
            db.update("""
                INSERT INTO return_declaration(return_id,project_id,submitted_by,submitted_at,
                location_description,evidence_ids,is_early) VALUES(?,?,?,NOW(3),?,?,?)
                """, returnId, project.get("project_id"), wf.uid(), location,
                json.valueToTree(evidence).toString(), early);
            for (String lineId : lineIds) {
                db.update("INSERT INTO return_declaration_line(return_id,line_id) VALUES(?,?)",
                    returnId, lineId);
                db.update("UPDATE borrow_line SET return_id=? WHERE line_id=?", returnId, lineId);
            }
            wf.audit("declare_return", code, body);
            Map<String,Object> result = new LinkedHashMap<>();
            result.put("return_id", returnId);
            result.put("count", lineIds.size());
            result.put("is_early", early);
            return result;
        });
    }

    @PostMapping("/handovers/receive")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void receive(@RequestBody JsonNode body) {
        wf.cmd("receive", "handovers", body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            List<String> lineIds = uniqueNonEmpty(body, "line_ids");
            JsonNode input = body.path("input");
            List<String> inputEvidence = input.isObject() ? wf.evidenceIds(input) : List.of();
            String inputLocation = input.isObject()
                ? optText(input, "location_description", 500) : null;
            lockLines(lineIds);
            String receiveProject = null;
            for (String lineId : lineIds) {
                Map<String,Object> line = wf.line(lineId);
                if (!"checked_out".equals(line.get("line_status")))
                    throw new ApiError(409, "LINE_STATE_INVALID", "设备当前不是已出库状态");
                if (!db.queryForList("""
                    SELECT 1 FROM loss_closure WHERE line_id=? AND status='pending'
                    """, lineId).isEmpty())
                    throw new ApiError(409, "LINE_STATE_INVALID", "该设备已登记遗失，等待负责人确认");
                Map<String,Object> request = wf.request(line.get("request_id").toString());
                if (receiveProject == null) receiveProject = request.get("project_id").toString();
                else if (!receiveProject.equals(request.get("project_id").toString()))
                    throw new ApiError(400, "FORM_INVALID", "一次签收只能包含同一项目的设备");
                Map<String,Object> declaration = wf.returnDeclarationView(
                    line.get("return_id") == null ? null : line.get("return_id").toString());
                List<String> evidence = new ArrayList<>(inputEvidence);
                String location = inputLocation;
                if (evidence.isEmpty() && declaration != null) {
                    JsonNode ids = (JsonNode) declaration.get("evidence_ids");
                    if (ids != null) for (JsonNode id : ids) evidence.add(id.asString());
                    if (location == null) location = (String) declaration.get("location_description");
                }
                if (evidence.isEmpty() && location == null)
                    throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "签名前请补一个归还地点或照片");
                wf.checkEvidenceExists(evidence, "handover_general");
                String instanceId = line.get("instance_id").toString();
                String recordId = wf.nextCode("HND");
                insertRecord(recordId, lineId, "receive", location, null, evidence);
                for (String evidenceId : evidence)
                    wf.bindEvidenceIfNeeded(evidenceId, "handover", recordId);
                db.update("UPDATE borrow_line SET line_status='awaiting_inspection' WHERE line_id=?", lineId);
                db.update("""
                    UPDATE equipment_instance SET physical_status='awaiting_inspection',version=version+1
                    WHERE instance_id=?
                    """, instanceId);
                wf.audit("receive", lineId, body);
            }
            return null;
        });
    }

    @PostMapping("/handovers/return-evidence")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void returnEvidence(@RequestBody JsonNode body) {
        wf.cmd("return_evidence", "handovers", body,
            wf::requireManager,
            () -> {
            wf.requireManager();
            List<String> lineIds = uniqueNonEmpty(body, "line_ids");
            JsonNode input = body.path("input");
            if (!input.isObject()) throw ApiError.invalid();
            List<String> evidence = wf.evidenceIds(input);
            String location = optText(input, "location_description", 500);
            if (evidence.isEmpty() && location == null)
                throw new ApiError(422, "GATE_EVIDENCE_REQUIRED", "请上传照片或填写位置描述");
            wf.checkEvidenceExists(evidence, "handover_general");
            boolean touched = false;
            String evidenceProject = null;
            for (String lineId : lineIds) {
                Map<String,Object> line = wf.line(lineId);
                Map<String,Object> request = wf.request(line.get("request_id").toString());
                if (evidenceProject == null) evidenceProject = request.get("project_id").toString();
                else if (!evidenceProject.equals(request.get("project_id").toString()))
                    throw new ApiError(400, "FORM_INVALID", "一次补录只能包含同一项目的设备");
                var rows = db.queryForList("""
                    SELECT record_id FROM handover_record
                    WHERE line_id=? AND kind='receive' ORDER BY occurred_at DESC,record_id DESC LIMIT 1
                    """, lineId);
                if (rows.isEmpty()) continue;
                String recordId = rows.getFirst().get("record_id").toString();
                db.update("UPDATE handover_record SET location_description=? WHERE record_id=?",
                    location, recordId);
                if (!evidence.isEmpty()) {
                    db.update("DELETE FROM handover_evidence WHERE record_id=?", recordId);
                    for (String evidenceId : evidence) {
                        db.update("INSERT INTO handover_evidence(record_id,evidence_id) VALUES(?,?)",
                            recordId, evidenceId);
                        wf.bindEvidenceIfNeeded(evidenceId, "handover", recordId);
                    }
                }
                touched = true;
            }
            if (!touched)
                throw new ApiError(404, "NOT_FOUND", "没有可补录的归还交接记录");
            wf.audit("receive", lineIds.getFirst(), body);
            return null;
        });
    }

    // ------------------------------------------------------------ helpers

    private List<String> requestIdsForLines(List<String> lineIds) {
        if (lineIds.isEmpty()) return List.of();
        String marks = String.join(",", Collections.nCopies(lineIds.size(), "?"));
        return db.queryForList(
            "SELECT DISTINCT request_id FROM borrow_line WHERE line_id IN (" + marks
                + ") ORDER BY request_id",
            String.class, lineIds.toArray());
    }

    private void lockRequests(List<String> requestIds) {
        if (requestIds.isEmpty()) return;
        String marks = String.join(",", Collections.nCopies(requestIds.size(), "?"));
        db.queryForList("SELECT request_id FROM borrow_request WHERE request_id IN (" + marks
            + ") ORDER BY request_id FOR UPDATE", requestIds.toArray());
    }

    private void lockLines(List<String> lineIds) {
        String marks = String.join(",", Collections.nCopies(lineIds.size(), "?"));
        db.queryForList("SELECT line_id FROM borrow_line WHERE line_id IN (" + marks
            + ") ORDER BY line_id FOR UPDATE", lineIds.toArray());
    }

    private void lockInstances(List<String> instanceIds) {
        if (instanceIds.isEmpty()) return;
        String marks = String.join(",", Collections.nCopies(instanceIds.size(), "?"));
        db.queryForList("SELECT instance_id FROM equipment_instance WHERE instance_id IN (" + marks
            + ") ORDER BY instance_id FOR UPDATE", instanceIds.toArray());
    }

    private void insertRecord(String recordId, String lineId, String kind, String location,
                              String note, List<String> evidence) {
        db.update("""
            INSERT INTO handover_record(record_id,line_id,kind,operator_id,occurred_at,
            location_description,note) VALUES(?,?,?,?,NOW(3),?,?)
            """, recordId, lineId, kind, wf.uid(), location, note);
        for (String evidenceId : evidence)
            db.update("INSERT IGNORE INTO handover_evidence(record_id,evidence_id) VALUES(?,?)",
                recordId, evidenceId);
    }

    private void snapshot(String recordId, String lineId, String instanceId) {
        var accessories = db.queryForList(
            "SELECT accessory_id,name,unit,expected_qty FROM accessory WHERE instance_id=? ORDER BY name",
            instanceId);
        for (var item : accessories) {
            db.update("""
                INSERT INTO accessory_snapshot(snapshot_id,line_id,accessory_id,name,unit,
                expected_qty,actual_qty,note) VALUES(?,?,?,?,?,?,?,'')
                """, wf.nextCode("SNAP"), lineId, item.get("accessory_id"), item.get("name"),
                item.get("unit"), item.get("expected_qty"), item.get("expected_qty"));
        }
    }
}
