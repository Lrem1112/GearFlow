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
class Projects {
    private final Workflow wf;
    private final JdbcTemplate db;
    private final ObjectMapper json;

    Projects(Workflow wf, JdbcTemplate db, ObjectMapper json) {
        this.wf = wf;
        this.db = db;
        this.json = json;
    }

    private static JsonNode body(JsonNode body, ObjectMapper json) {
        return body == null ? json.createObjectNode() : body;
    }

    // ------------------------------------------------------------- inbox

    @GetMapping("/inbox")
    List<?> inbox() {
        String uid = wf.uid();
        List<Map<String,Object>> items = new ArrayList<>();
        items.addAll(db.queryForList("""
            SELECT CONCAT('CHG-',l.line_id) AS inbox_id,'change_confirmation' AS kind,
            r.project_id,p.name AS project_name,l.line_id,i.asset_code,
            CONCAT(i.asset_code,' 调配待你确认') AS summary,
            CONCAT('原设备调配为 ',i.asset_code,'，档期 ',
              DATE_FORMAT(l.planned_start,'%Y-%m-%d'),' 至 ',
              DATE_FORMAT(l.planned_end,'%Y-%m-%d'),'。') AS detail,
            p.equipment_lead_id AS target_user_id,'pending' AS status,
            DATE_FORMAT(l.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at
            FROM borrow_line l
            JOIN borrow_request r USING(request_id)
            JOIN project p USING(project_id)
            JOIN equipment_instance i USING(instance_id)
            WHERE p.equipment_lead_id=? AND l.lead_confirmation='pending'
              AND r.request_status='pending_approval'
            """, uid));
        items.addAll(db.queryForList("""
            SELECT CONCAT('LOS-',c.closure_id) AS inbox_id,'loss_confirmation' AS kind,
            p.project_id,p.name AS project_name,c.line_id,i.asset_code,
            CONCAT(i.asset_code,' 遗失关闭确认') AS summary,c.reason AS detail,
            c.lead_id AS target_user_id,'pending' AS status,
            DATE_FORMAT(c.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at
            FROM loss_closure c
            JOIN borrow_line l USING(line_id)
            JOIN borrow_request r USING(request_id)
            JOIN project p USING(project_id)
            JOIN equipment_instance i USING(instance_id)
            WHERE c.status='pending' AND c.lead_id=?
            """, uid));
        items.addAll(db.queryForList("""
            SELECT CONCAT('DSP-',d.disruption_id) AS inbox_id,'reservation_disrupted' AS kind,
            p.project_id,p.name AS project_name,r.line_id,i.asset_code,
            CONCAT(i.asset_code,' 预约受阻待协调') AS summary,
            CONCAT('设备因「',d.reason,'」暂不可用，原档期 ',
              DATE_FORMAT(r.planned_start,'%Y-%m-%d'),' 至 ',
              DATE_FORMAT(r.planned_end,'%Y-%m-%d'),' 需协调。') AS detail,
            p.equipment_lead_id AS target_user_id,'pending' AS status,
            DATE_FORMAT(d.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at
            FROM reservation_disruption d
            JOIN reservation r USING(reservation_id)
            JOIN project p USING(project_id)
            JOIN equipment_instance i USING(instance_id)
            WHERE d.status='open' AND p.equipment_lead_id=?
            """, uid));
        items.sort((a, b) -> b.get("created_at").toString().compareTo(a.get("created_at").toString()));
        return items;
    }

    // ----------------------------------------------------------- projects

    @GetMapping("/projects")
    List<?> projects(@RequestParam(required = false) String role,
                     @RequestParam(required = false) List<String> status,
                     @RequestParam(name = "include_archived", defaultValue = "true") boolean archived) {
        String effectiveRole = role == null ? "all" : role;
        if (!Set.of("lead", "participant", "all").contains(effectiveRole)) throw ApiError.invalid();
        if (wf.isAdmin()) return List.of();
        StringBuilder sql = new StringBuilder(PROJECT_SELECT + " WHERE 1=1");
        List<Object> args = new ArrayList<>();
        if (!archived) sql.append(" AND project_status<>'archived'");
        if (status != null && !status.isEmpty()) {
            sql.append(" AND project_status IN (")
                .append(String.join(",", Collections.nCopies(status.size(), "?"))).append(")");
            args.addAll(status);
        }
        if ("lead".equals(effectiveRole)) {
            sql.append(" AND equipment_lead_id=?");
            args.add(wf.uid());
        } else if ("participant".equals(effectiveRole)) {
            sql.append(" AND equipment_lead_id<>? AND project_id IN "
                + "(SELECT project_id FROM project_member WHERE user_id=?)");
            args.add(wf.uid());
            args.add(wf.uid());
        } else if (!wf.isManager()) {
            sql.append(" AND project_id IN (SELECT project_id FROM project_member WHERE user_id=?)");
            args.add(wf.uid());
        }
        sql.append(" ORDER BY project_code");
        return db.queryForList(sql.toString(), args.toArray());
    }

    @PostMapping("/projects")
    @ResponseStatus(HttpStatus.CREATED)
    Object create(@RequestBody JsonNode body) {
        return wf.cmd("create_project", "projects", body,
            () -> {
                if (wf.isAdmin())
                    throw new ApiError(403, "FORBIDDEN", "系统管理员不能创建项目或担任负责人");
            },
            () -> {
            if (wf.isAdmin())
                throw new ApiError(403, "FORBIDDEN", "系统管理员不能创建项目或担任负责人");
            JsonNode input = body(body, json);
            String name = text(input, "name", 40);
            if (name.length() < 2) throw ApiError.invalid();
            String start = text(input, "planned_start", 10);
            String end = text(input, "planned_end", 10);
            validateDates(start, end);
            if (!input.path("description").isString()) throw ApiError.invalid();
            String description = input.get("description").asString().strip();
            String lead = optText(input, "equipment_lead_id", 64);
            if (lead == null) lead = wf.uid();
            Map<String,Object> leadUser = wf.one(db.queryForList(
                "SELECT user_id,enabled,system_role FROM account WHERE user_id=?", lead));
            if (!Boolean.TRUE.equals(leadUser.get("enabled")))
                throw new ApiError(404, "NOT_FOUND", "指定的设备负责人不存在或已停用");
            if ("system_admin".equals(leadUser.get("system_role").toString()))
                throw new ApiError(403, "FORBIDDEN", "系统管理员不能担任项目设备负责人");

            String code = wf.nextCode("PRJ");
            db.update("""
                INSERT INTO project(project_id,project_code,name,creator_id,equipment_lead_id,
                planned_start,planned_end,project_status,description)
                VALUES(?,?,?,?,?,?,?,'draft',?)
                """, code, code, name, wf.uid(), lead, start, end, description);
            db.update("INSERT INTO project_member(project_id,user_id,member_role) VALUES(?,?,'lead')",
                code, lead);
            for (String member : new LinkedHashSet<>(arrayStrings(input, "member_ids"))) {
                if (member.equals(lead)) continue;
                var users = db.queryForList(
                    "SELECT enabled FROM account WHERE user_id=?", member);
                if (users.isEmpty() || !Boolean.TRUE.equals(users.getFirst().get("enabled"))) continue;
                db.update("INSERT IGNORE INTO project_member(project_id,user_id,member_role) VALUES(?,?,'participant')",
                    code, member);
            }
            String requestId = wf.nextCode("REQ");
            db.update("""
                INSERT INTO borrow_request(request_id,project_id,request_type,request_status,
                submitted_by,version,note) VALUES(?,?,'initial','draft',?,1,?)
                """, requestId, code, lead, "新建项目初始清单草稿");
            wf.audit("create_project", code, input);
            return wf.project(code);
        });
    }

    @GetMapping("/projects/{code}")
    Object project(@PathVariable String code) {
        return wf.projectDetail(code);
    }

    @GetMapping("/projects/{code}/equipment")
    Object equipment(@PathVariable String code) {
        return wf.projectDetail(code);
    }

    @GetMapping("/projects/{code}/batches")
    List<?> batches(@PathVariable String code) {
        Map<String,Object> project = wf.requireAccess(code);
        return wf.batches(project.get("project_id").toString());
    }

    // ---------------------------------------------------------- requests

    @PostMapping("/projects/{code}/requests/initial")
    Object submit(@PathVariable String code, @RequestBody JsonNode body) {
        return wf.cmd("submit_project", code, body,
            () -> wf.requireLead(wf.project(code)),
            () -> {
            JsonNode input = body(body, json);
            Map<String,Object> project = wf.lockProject(code);
            wf.requireLead(project);
            if (!text(input, "project_id", 64).equals(code))
                throw ApiError.invalid();
            if (!"draft".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "只有草稿项目可以提交");
            String name = text(input, "name", 40);
            if (name.length() < 2) throw ApiError.invalid();
            String start = text(input, "planned_start", 10);
            String end = text(input, "planned_end", 10);
            if (!input.path("description").isString()) throw ApiError.invalid();
            String description = input.get("description").asString().strip();
            List<String> instances = uniqueList(input, "instance_ids");

            String requestId = optText(input, "request_id", 64);
            if (requestId != null) {
                Map<String,Object> request = wf.request(requestId);
                if (!project.get("project_id").equals(request.get("project_id")))
                    throw new ApiError(400, "FORM_INVALID", "申请不属于该项目");
                if (!"draft".equals(request.get("request_status")))
                    throw new ApiError(409, "BATCH_STATE_INVALID", "只有草稿申请可以提交");
            } else {
                requestId = draftRequest(project.get("project_id").toString());
                if (requestId == null) {
                    requestId = wf.nextCode("REQ");
                    db.update("""
                        INSERT INTO borrow_request(request_id,project_id,request_type,request_status,
                        submitted_by,version,note) VALUES(?,?,'initial','draft',?,1,?)
                        """, requestId, project.get("project_id"), wf.uid(), "由项目设备负责人在立项填报中提交");
                }
            }
            wf.validateSelection(instances, start, end, requestId);
            replaceLines(requestId, instances, start, end);
            if (input.has("member_ids"))
                updateMembers(project.get("project_id").toString(),
                    project.get("equipment_lead_id").toString(), arrayStrings(input, "member_ids"));
            db.update("""
                UPDATE project SET name=?,planned_start=?,planned_end=?,description=?
                WHERE project_id=?
                """, name, start, end, description, project.get("project_id"));
            String note = optText(input, "application_note", 2000);
            try {
                db.update("""
                    UPDATE borrow_request SET request_status='pending_approval',submitted_by=?,
                    submitted_at=NOW(3),approved_by=NULL,decided_at=NULL,reject_reason=NULL,
                    version=version+1,note=COALESCE(?,note) WHERE request_id=?
                    """, wf.uid(), note, requestId);
            } catch (DuplicateKeyException e) {
                if (isPendingSlotConflict(e))
                    throw new ApiError(409, "GATE_PENDING_REQUEST",
                        "本项目已有待审批申请，请等待审批完成后再提交");
                throw e;
            }
            db.update("UPDATE project SET project_status='pending_approval' WHERE project_id=?",
                project.get("project_id"));
            wf.audit("submit", requestId, input);
            Map<String,Object> request = wf.request(requestId);
            var lineIds = db.queryForList(
                "SELECT line_id FROM borrow_line WHERE request_id=? ORDER BY line_id",
                String.class, requestId);
            return submitResult(project, requestId, lineIds, request.get("version"));
        });
    }

    @PostMapping("/projects/{code}/requests/supplement")
    @ResponseStatus(HttpStatus.CREATED)
    Object supplement(@PathVariable String code, @RequestBody JsonNode body) {
        return wf.cmd("submit_supplement", code, body,
            () -> wf.requireLead(wf.project(code)),
            () -> {
            JsonNode input = body(body, json);
            Map<String,Object> project = wf.lockProject(code);
            wf.requireLead(project);
            if (!text(input, "project_id", 64).equals(code))
                throw ApiError.invalid();
            if (!"active".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "只有活跃项目可以提交追加申请");
            String projectId = project.get("project_id").toString();
            var pending = db.queryForList("""
                SELECT request_id FROM borrow_request
                WHERE project_id=? AND request_status='pending_approval'
                """, projectId);
            if (!pending.isEmpty())
                throw new ApiError(409, "GATE_PENDING_REQUEST",
                    "本项目已有待审批申请 " + pending.getFirst().get("request_id") + "，请等待审批完成后再追加");
            String start = text(input, "planned_start", 10);
            String end = text(input, "planned_end", 10);
            List<String> instances = uniqueList(input, "instance_ids");
            wf.validateSelection(instances, start, end, null);
            String requestId = wf.nextCode("REQ");
            String note = optText(input, "application_note", 2000);
            try {
                db.update("""
                    INSERT INTO borrow_request(request_id,project_id,request_type,request_status,
                    submitted_by,submitted_at,version,note)
                    VALUES(?,?,'supplement','pending_approval',?,NOW(3),1,?)
                    """, requestId, projectId, wf.uid(), note == null ? "项目追加借用申请" : note);
            } catch (DuplicateKeyException e) {
                if (isPendingSlotConflict(e))
                    throw new ApiError(409, "GATE_PENDING_REQUEST",
                        "本项目已有待审批申请，请等待审批完成后再提交");
                throw e;
            }
            insertLines(requestId, instances, start, end);
            wf.audit("submit_supplement", requestId, input);
            var lineIds = db.queryForList(
                "SELECT line_id FROM borrow_line WHERE request_id=? ORDER BY line_id",
                String.class, requestId);
            return submitResult(project, requestId, lineIds, 1);
        });
    }

    @PutMapping("/requests/{id}")
    Object updatePending(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("update_pending_request", id, body,
            () -> wf.requireLead(wf.project(wf.request(id).get("project_id").toString())),
            () -> {
            JsonNode input = body(body, json);
            String projectId = wf.request(id).get("project_id").toString();
            Map<String,Object> project = wf.lockProject(projectId);
            Map<String,Object> request = wf.lockRequest(id);
            wf.requireLead(project);
            if ("archived".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "项目已归档，不能修改申请");
            if (!"pending_approval".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有待审批状态的申请可以直接修改清单",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            int version = intField(input, "expected_version");
            if (version != ((Number) request.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "申请版本已变化，请刷新后再编辑",
                    Map.of("current_version", request.get("version"), "latest_state", wf.batch(id)));
            List<Map<String,Object>> active = activeLines(id);
            String fallbackStart = active.isEmpty()
                ? project.get("planned_start").toString() : active.getFirst().get("planned_start").toString();
            String fallbackEnd = active.isEmpty()
                ? project.get("planned_end").toString() : active.getFirst().get("planned_end").toString();
            String start = optText(input, "planned_start", 10);
            String end = optText(input, "planned_end", 10);
            start = start == null ? fallbackStart : start;
            end = end == null ? fallbackEnd : end;
            List<String> instances = uniqueList(input, "instance_ids");
            wf.validateSelection(instances, start, end, id);

            Map<String,Map<String,Object>> oldByInstance = new LinkedHashMap<>();
            for (var line : active) oldByInstance.putIfAbsent(line.get("instance_id").toString(), line);
            Set<String> keep = new HashSet<>();
            for (String instance : instances) {
                Map<String,Object> previous = oldByInstance.get(instance);
                if (previous != null
                    && previous.get("planned_start").toString().equals(start)
                    && previous.get("planned_end").toString().equals(end)
                    && !"awaiting_confirmation".equals(previous.get("line_status"))) {
                    keep.add(previous.get("line_id").toString());
                }
            }
            for (var line : active) {
                if (!keep.contains(line.get("line_id").toString())) {
                    String lineId = line.get("line_id").toString();
                    wf.releaseReservation(lineId);
                    deleteLine(lineId);
                }
            }
            insertLinesReplacing(id, instances, start, end, oldByInstance, keep);
            if ("initial".equals(request.get("request_type"))) {
                db.update("UPDATE project SET planned_start=?,planned_end=? WHERE project_id=?",
                    start, end, project.get("project_id"));
            }
            String note = optText(input, "application_note", 2000);
            db.update("UPDATE borrow_request SET version=version+1,note=COALESCE(?,note) WHERE request_id=?",
                note, id);
            wf.audit("update_pending_request", id, input);
            return wf.batch(id);
        });
    }

    @PostMapping("/requests/{id}/resubmit")
    Object resubmit(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("resubmit_request", id, body,
            () -> wf.requireLead(wf.project(wf.request(id).get("project_id").toString())),
            () -> {
            JsonNode input = body(body, json);
            String projectId = wf.request(id).get("project_id").toString();
            Map<String,Object> project = wf.lockProject(projectId);
            Map<String,Object> request = wf.lockRequest(id);
            wf.requireLead(project);
            if (!Set.of("rejected", "draft").contains(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有已驳回或草稿状态的申请可以重开",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            if ("archived".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "项目已归档，不能重开申请");
            int version = intField(input, "expected_version");
            if (version != ((Number) request.get("version")).intValue())
                throw new ApiError(409, "CONFLICT_VERSION", "申请版本已变化，请刷新后再试",
                    Map.of("current_version", request.get("version"), "latest_state", wf.batch(id)));
            if (otherPending(request.get("project_id").toString(), id))
                throw new ApiError(409, "GATE_PENDING_REQUEST", "本项目已有待审批申请，不能同时重提另一单");
            List<Map<String,Object>> active = activeLines(id);
            String start = optText(input, "planned_start", 10);
            String end = optText(input, "planned_end", 10);
            start = start == null ? (active.isEmpty()
                ? project.get("planned_start").toString() : active.getFirst().get("planned_start").toString()) : start;
            end = end == null ? (active.isEmpty()
                ? project.get("planned_end").toString() : active.getFirst().get("planned_end").toString()) : end;
            JsonNode idsNode = input.get("instance_ids");
            if (idsNode != null && !idsNode.isNull()) {
                List<String> instances = uniqueList(input, "instance_ids");
                wf.validateSelection(instances, start, end, id);
                for (var line : active) {
                    wf.releaseReservation(line.get("line_id").toString());
                    deleteLine(line.get("line_id").toString());
                }
                insertLines(id, instances, start, end);
            } else {
                boolean datesChanged = input.has("planned_start") || input.has("planned_end");
                List<String> instances = active.stream()
                    .map(line -> line.get("instance_id").toString()).distinct().toList();
                wf.validateSelection(instances, start, end, id);
                for (var line : active) {
                    db.update("""
                        UPDATE borrow_line SET line_status='pending_review',review_result='unreviewed',
                        lead_confirmation='not_applicable',revision=revision+1,
                        planned_start=?,planned_end=? WHERE line_id=?
                        """, start, end, line.get("line_id"));
                }
                if (datesChanged && "initial".equals(request.get("request_type")))
                    db.update("UPDATE project SET planned_start=?,planned_end=? WHERE project_id=?",
                        start, end, project.get("project_id"));
            }
            String note = optText(input, "application_note", 2000);
            try {
                db.update("""
                    UPDATE borrow_request SET request_status='pending_approval',submitted_at=NOW(3),
                    decided_at=NULL,reject_reason=NULL,version=version+1,note=COALESCE(?,note)
                    WHERE request_id=?
                    """, note, id);
            } catch (DuplicateKeyException e) {
                if (isPendingSlotConflict(e))
                    throw new ApiError(409, "GATE_PENDING_REQUEST",
                        "本项目已有待审批申请，请等待审批完成后再提交");
                throw e;
            }
            if ("initial".equals(request.get("request_type")))
                db.update("UPDATE project SET project_status='pending_approval' WHERE project_id=?",
                    project.get("project_id"));
            wf.audit("resubmit", id, input);
            return wf.batch(id);
        });
    }

    @PostMapping("/requests/{id}/reopen-draft")
    Object reopenDraft(@PathVariable String id, @RequestBody JsonNode body) {
        return wf.cmd("reopen_draft", id, body,
            () -> wf.requireLead(wf.project(wf.request(id).get("project_id").toString())),
            () -> {
            JsonNode input = body(body, json);
            String projectId = wf.request(id).get("project_id").toString();
            Map<String,Object> project = wf.lockProject(projectId);
            Map<String,Object> request = wf.lockRequest(id);
            wf.requireLead(project);
            if (!"rejected".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "只有已驳回的申请可以转为草稿",
                    Map.of("current_version", request.get("version"),
                        "latest_state", wf.batch(id)));
            if ("archived".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "项目已归档，不能修改申请");
            if (otherPending(request.get("project_id").toString(), id))
                throw new ApiError(409, "GATE_PENDING_REQUEST", "本项目已有待审批申请，请等待处理后再修改重提");
            wf.requireVersion(input, "expected_version",
                ((Number) request.get("version")).intValue(), wf.batch(id));
            db.update("UPDATE borrow_request SET request_status='draft',decided_at=NULL WHERE request_id=?", id);
            if ("initial".equals(request.get("request_type")))
                db.update("UPDATE project SET project_status='draft' WHERE project_id=?",
                    project.get("project_id"));
            for (var line : activeLines(id)) {
                db.update("""
                    UPDATE borrow_line SET line_status='pending_review',review_result='unreviewed',
                    lead_confirmation='not_applicable',revision=revision+1 WHERE line_id=?
                    """, line.get("line_id"));
            }
            wf.audit("reopen_draft", id, input);
            return wf.batch(id);
        });
    }

    @PostMapping("/lines/{id}/cancel")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void cancelLine(@PathVariable String id, @RequestBody(required = false) JsonNode rawBody) {
        JsonNode input = body(rawBody, json);
        wf.cmd("cancel_line", id, input,
            () -> {
                String requestId = wf.line(id).get("request_id").toString();
                Map<String,Object> project = wf.project(
                    wf.request(requestId).get("project_id").toString());
                if (!wf.isManager()
                    && !project.get("equipment_lead_id").toString().equals(wf.uid()))
                    throw new ApiError(403, "FORBIDDEN",
                        "仅设备库管理员或本项目负责人可以取消预约明细");
            },
            () -> {
            String requestId = wf.line(id).get("request_id").toString();
            Map<String,Object> request = wf.lockRequest(requestId);
            wf.lockLine(id);
            Map<String,Object> line = wf.line(id);
            Map<String,Object> project = wf.project(request.get("project_id").toString());
            if (!wf.isManager() && !project.get("equipment_lead_id").toString().equals(wf.uid()))
                throw new ApiError(403, "FORBIDDEN", "仅设备库管理员或本项目负责人可以取消预约明细");
            String status = line.get("line_status").toString();
            if (Set.of("checked_out", "awaiting_inspection").contains(status))
                throw new ApiError(409, "LINE_STATE_INVALID", "已出库的设备不能取消，请走归还或遗失流程");
            if (TERMINAL_LINES.contains(status))
                throw new ApiError(409, "LINE_STATE_INVALID", "该明细已终结，不能取消");
            if ("draft".equals(request.get("request_status")))
                throw new ApiError(409, "BATCH_STATE_INVALID", "草稿清单请在立项填报页调整");
            wf.requireVersion(input, "expected_revision",
                ((Number) line.get("revision")).intValue(), wf.batch(requestId));
            db.update("UPDATE borrow_line SET line_status='cancelled' WHERE line_id=?", id);
            wf.releaseReservation(id);
            wf.cancelDisruptions(id);
            wf.maybeCompleteRequest(request.get("request_id").toString());
            Map<String,Object> latest = wf.request(request.get("request_id").toString());
            if ("cancelled".equals(latest.get("request_status"))
                && "initial".equals(latest.get("request_type")))
                db.update("UPDATE project SET project_status='draft' WHERE project_id=? AND project_status='pending_approval'",
                    project.get("project_id"));
            wf.audit("cancel_line", id, input);
            return null;
        });
    }

    @PostMapping("/projects/{code}/complete")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void complete(@PathVariable String code) {
        JsonNode input = json.createObjectNode();
        wf.cmd("mark_completed", code, input,
            () -> wf.requireLead(wf.project(code)),
            () -> {
            Map<String,Object> project = wf.lockProject(code);
            wf.requireLead(project);
            if (!"active".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "只有活跃项目可以标记拍摄完毕");
            List<String> statuses = db.queryForList("""
                SELECT l.line_status FROM borrow_line l JOIN borrow_request r USING(request_id)
                WHERE r.project_id=?
                """, String.class, project.get("project_id"));
            long open = statuses.stream().filter(status -> !TERMINAL_LINES.contains(status)).count();
            if (open > 0)
                throw new ApiError(409, "GATE_OPEN_LINES", "还有 " + open + " 件设备未归还或未验收");
            db.update("UPDATE project SET project_status='completed' WHERE project_id=?",
                project.get("project_id"));
            wf.audit("mark_completed", code, input);
            return null;
        });
    }

    @PostMapping("/projects/{code}/archive")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void archive(@PathVariable String code) {
        JsonNode input = json.createObjectNode();
        wf.cmd("archive_project", code, input,
            wf::requireManager,
            () -> {
            Map<String,Object> project = wf.lockProject(code);
            wf.requireManager();
            if (!"completed".equals(project.get("project_status")))
                throw new ApiError(409, "PROJECT_STATE_INVALID", "只有已完成的项目可以归档");
            if (!db.queryForList("""
                SELECT 1 FROM borrow_request WHERE project_id=? AND request_status='pending_approval'
                """, project.get("project_id")).isEmpty())
                throw new ApiError(409, "GATE_PENDING_REQUEST", "还有待审批的申请");
            List<String> statuses = db.queryForList("""
                SELECT l.line_status FROM borrow_line l JOIN borrow_request r USING(request_id)
                WHERE r.project_id=?
                """, String.class, project.get("project_id"));
            long open = statuses.stream().filter(status -> !TERMINAL_LINES.contains(status)).count();
            if (open > 0)
                throw new ApiError(409, "GATE_OPEN_LINES", "还有 " + open + " 件未完成");
            db.update("UPDATE project SET project_status='archived' WHERE project_id=?",
                project.get("project_id"));
            wf.audit("archive", code, input);
            return null;
        });
    }

    // ------------------------------------------------------------ helpers

    private static boolean isPendingSlotConflict(DuplicateKeyException e) {
        for (Throwable cur = e; cur != null; cur = cur.getCause()) {
            String msg = cur.getMessage();
            if (msg != null && msg.contains("uq_request_project_pending")) return true;
        }
        return false;
    }

    private String draftRequest(String projectId) {
        var rows = db.queryForList("""
            SELECT request_id FROM borrow_request
            WHERE project_id=? AND request_status='draft' AND request_type='initial'
            ORDER BY created_at LIMIT 1
            """, projectId);
        return rows.isEmpty() ? null : rows.getFirst().get("request_id").toString();
    }

    private boolean otherPending(String projectId, String except) {
        return !db.queryForList("""
            SELECT 1 FROM borrow_request WHERE project_id=? AND request_id<>?
            AND request_status='pending_approval'
            """, projectId, except).isEmpty();
    }

    private List<Map<String,Object>> activeLines(String requestId) {
        return db.queryForList("""
            SELECT line_id,instance_id,
            DATE_FORMAT(planned_start,'%Y-%m-%d') AS planned_start,
            DATE_FORMAT(planned_end,'%Y-%m-%d') AS planned_end,line_status,revision
            FROM borrow_line WHERE request_id=? AND line_status<>'cancelled' ORDER BY line_id
            """, requestId);
    }

    private void replaceLines(String requestId, List<String> instances, String start, String end) {
        for (var line : db.queryForList(
            "SELECT line_id FROM borrow_line WHERE request_id=?", requestId)) {
            wf.releaseReservation(line.get("line_id").toString());
        }
        deleteLinesOfRequest(requestId);
        insertLines(requestId, instances, start, end);
    }

    private void deleteLine(String lineId) {
        // lead_confirmation has no FK to borrow_line on purpose: confirmation history
        // must survive an edit/re-submit that replaces the affected line.
        db.update("DELETE FROM borrow_line WHERE line_id=?", lineId);
    }

    private void deleteLinesOfRequest(String requestId) {
        db.update("DELETE FROM borrow_line WHERE request_id=?", requestId);
    }

    private void insertLines(String requestId, List<String> instances, String start, String end) {
        for (String instance : instances) {
            String lineId = wf.nextCode("LINE");
            db.update("""
                INSERT INTO borrow_line(line_id,request_id,instance_id,planned_start,planned_end,
                line_status,review_result,lead_confirmation,revision)
                VALUES(?,?,?,?,?,'pending_review','unreviewed','not_applicable',1)
                """, lineId, requestId, instance, start, end);
        }
    }

    private void insertLinesReplacing(String requestId, List<String> instances, String start, String end,
                                      Map<String,Map<String,Object>> oldByInstance, Set<String> keep) {
        for (String instance : instances) {
            Map<String,Object> previous = oldByInstance.get(instance);
            if (previous != null && keep.contains(previous.get("line_id").toString())) continue;
            String lineId = wf.nextCode("LINE");
            int revision = previous == null ? 1 : ((Number) previous.get("revision")).intValue() + 1;
            db.update("""
                INSERT INTO borrow_line(line_id,request_id,instance_id,planned_start,planned_end,
                line_status,review_result,lead_confirmation,revision)
                VALUES(?,?,?,?,?,'pending_review','unreviewed','not_applicable',?)
                """, lineId, requestId, instance, start, end, revision);
        }
    }

    private void updateMembers(String projectId, String lead, List<String> members) {
        db.update("DELETE FROM project_member WHERE project_id=? AND member_role='participant'", projectId);
        db.update("INSERT IGNORE INTO project_member(project_id,user_id,member_role) VALUES(?,?,'lead')",
            projectId, lead);
        for (String member : new LinkedHashSet<>(members)) {
            if (member.equals(lead)) continue;
            var users = db.queryForList("SELECT enabled FROM account WHERE user_id=?", member);
            if (users.isEmpty() || !Boolean.TRUE.equals(users.getFirst().get("enabled"))) continue;
            db.update("INSERT IGNORE INTO project_member(project_id,user_id,member_role) VALUES(?,?,'participant')",
                projectId, member);
        }
    }

    private Map<String,Object> submitResult(Map<String,Object> project, String requestId,
                                            List<String> lineIds, Object version) {
        Map<String,Object> result = new LinkedHashMap<>();
        result.put("project_id", project.get("project_id"));
        result.put("request_id", requestId);
        result.put("line_ids", lineIds);
        result.put("version", version);
        result.put("status", "pending_approval");
        return result;
    }
}
