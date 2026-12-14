package cn.gearflow.assets;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.dao.DuplicateKeyException;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;
import static cn.gearflow.assets.Fields.*;

@RestController
@RequestMapping("/api")
class Assets {
    private static final String VIEW = """
        SELECT i.*,t.name AS type_name,t.category_code,t.fixed_category_attributes
        FROM equipment_instance i JOIN equipment_type t USING(type_id)
        """;
    private final JdbcTemplate db;
    private final Commands commands;
    private final Catalog catalog;
    private final Evidence evidence;
    private final Disruptions disruptions;
    private final ObjectMapper json;

    Assets(JdbcTemplate db, Commands commands, Catalog catalog, Evidence evidence, Disruptions disruptions, ObjectMapper json) {
        this.db = db;
        this.commands = commands;
        this.catalog = catalog;
        this.evidence = evidence;
        this.disruptions = disruptions;
        this.json = json;
    }

    private Map<String,Object> view(Map<String,Object> row) {
        row.put("fixed_category_attributes",json.readTree(row.get("fixed_category_attributes").toString()));
        row.put("commissioned_at",row.get("commissioned_at").toString());
        return row;
    }

    @GetMapping("/assets")
    List<?> list() {
        return db.queryForList(VIEW+" ORDER BY asset_code").stream().map(this::view).toList();
    }

    @GetMapping("/assets/{code}")
    Object detail(@PathVariable String code) {
        var asset = view(one(db.queryForList(VIEW+" WHERE asset_code=?",code)));
        var id = asset.get("instance_id").toString();
        boolean manager = "equipment_manager".equals(commands.actor().get("system_role"));
        var audit = manager ? db.queryForList("""
            SELECT audit_id,actor_id,action,target_id,payload,
            DATE_FORMAT(occurred_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS occurred_at
            FROM asset_audit WHERE target_id=? ORDER BY audit_id DESC
            """,id) : List.<Map<String,Object>>of();
        audit.forEach(row -> {
            JsonNode payload = json.readTree(row.get("payload").toString());
            row.put("payload",payload);
            row.put("target_type","asset");
            String note = payload.path("note").asString("");
            if (note.isBlank()) note = payload.path("reason").asString("");
            row.put("note",note.isBlank()?row.get("action").toString():note);
        });
        var handovers = db.queryForList("""
            SELECT h.record_id,h.line_id,h.kind,h.operator_id,u.display_name AS operator_name,
            DATE_FORMAT(h.occurred_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS occurred_at,
            h.location_description,h.note
            FROM handover_record h
            JOIN borrow_line l ON l.line_id=h.line_id
            JOIN account u ON u.user_id=h.operator_id
            WHERE l.instance_id=? ORDER BY h.occurred_at DESC,h.record_id DESC
            """,id);
        handovers.forEach(row -> {
            var photos = db.queryForList("""
                SELECT e.evidence_id,CONCAT('/api/files/',e.evidence_id) AS object_reference
                FROM handover_evidence he JOIN asset_evidence e USING(evidence_id)
                WHERE he.record_id=? ORDER BY e.uploaded_at
                """,row.get("record_id"));
            List<String> ids = photos.stream().map(photo -> photo.get("evidence_id").toString()).toList();
            row.put("evidence",photos);
            row.put("evidence_ids",ids);
            row.put("evidence_id",ids.isEmpty()?null:ids.getFirst());
        });
        var inspections = db.queryForList("""
            SELECT i.inspection_id,i.line_id,i.result,i.inspector_id,
            DATE_FORMAT(i.inspected_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS inspected_at,
            i.version,i.is_current,i.previous_inspection_id,i.note,i.missing_items,i.damage,
            i.evidence_ids,
            DATE_FORMAT(i.amended_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS amended_at,
            i.amended_by,i.amend_reason,i.supplement_evidence_ids,
            u.display_name AS inspector_name,a.display_name AS amended_by_name
            FROM inspection_record i
            JOIN borrow_line l ON l.line_id=i.line_id
            JOIN account u ON u.user_id=i.inspector_id
            LEFT JOIN account a ON a.user_id=i.amended_by
            WHERE l.instance_id=? ORDER BY i.inspected_at DESC,i.inspection_id DESC
            """,id);
        inspections.forEach(row -> List.of("missing_items","damage","evidence_ids","supplement_evidence_ids")
            .forEach(key -> { if (row.get(key)!=null) row.put(key,json.readTree(row.get(key).toString())); }));
        var losses = db.queryForList("""
            SELECT c.closure_id,c.line_id,c.reason,c.admin_id,c.lead_id,
            DATE_FORMAT(c.confirmed_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS confirmed_at,c.status
            FROM loss_closure c JOIN borrow_line l USING(line_id)
            WHERE l.instance_id=? ORDER BY c.created_at DESC LIMIT 1
            """,id);
        var disruptions = db.queryForList("""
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
            WHERE r.instance_id=? ORDER BY d.created_at DESC
            """,id);
        Map<String,Object> detail = new LinkedHashMap<>();
        detail.put("asset",asset);
        detail.put("type",catalog.type(asset.get("type_id").toString(),false));
        detail.put("accessories",db.queryForList("SELECT * FROM accessory WHERE instance_id=? ORDER BY name",id));
        detail.put("reservations",db.queryForList("""
            SELECT reservation_id,line_id,instance_id,
            DATE_FORMAT(planned_start,'%Y-%m-%d') AS start_date,
            DATE_FORMAT(planned_end,'%Y-%m-%d') AS end_date,
            status AS reservation_status FROM reservation WHERE instance_id=? ORDER BY planned_start
            """,id));
        detail.put("audit",audit);
        detail.put("evidence",manager?evidence.list(id):List.of());
        detail.put("handovers",handovers);
        detail.put("inspections",inspections);
        detail.put("loss_closure",losses.isEmpty()?null:losses.getFirst());
        detail.put("disruptions",disruptions);
        return detail;
    }

    @PostMapping("/assets")
    @ResponseStatus(HttpStatus.CREATED)
    Object create(@RequestBody JsonNode body) {
        return commands.run("create_asset","assets",body,() -> {
            String code = text(body,"asset_code",64).toUpperCase(Locale.ROOT);
            if (!code.matches("[A-Z]{2,4}-[0-9]{4}") || !body.path("note").isString()) throw ApiError.invalid();
            String type = text(body,"type_id",64);
            catalog.type(type,false);
            String id = UUID.randomUUID().toString();
            try {
                db.update("""
                    INSERT INTO equipment_instance(instance_id,asset_code,type_id,storage_location,`condition`,
                    serial_number,commissioned_at,note) VALUES(?,?,?,?,?,?,CURRENT_DATE,?)
                    """,id,code,type,text(body,"storage_location",200),text(body,"condition",200),
                    text(body,"serial_number",128),body.get("note").asString());
            } catch (DuplicateKeyException e) {
                throw new ApiError(409,"CONFLICT","编号或序列号已存在");
            }
            evidence.bind(body.path("evidence_id").asString(null),"baseline",id);
            commands.audit("create_asset",id,body);
            return view(db.queryForMap(VIEW+" WHERE instance_id=?",id));
        });
    }

    private Map<String,Object> lock(String id, JsonNode body) {
        var row = one(db.queryForList("SELECT * FROM equipment_instance WHERE instance_id=? FOR UPDATE",id));
        version(body,"expected_version",row,"version");
        return row;
    }

    @PutMapping("/assets/{id}/baseline")
    Object baseline(@PathVariable String id, @RequestBody JsonNode body) {
        return commands.run("baseline",id,body,() -> {
            var row = lock(id,body);
            if (!"available".equals(row.get("physical_status"))) throw state();
            evidence.bind(text(body,"evidence_id",36),"baseline",id);
            db.update("UPDATE equipment_instance SET version=version+1 WHERE instance_id=?",id);
            commands.audit("baseline",id,body);
            return detail(row.get("asset_code").toString());
        });
    }

    @PostMapping("/assets/{id}/internal-damage")
    Object damage(@PathVariable String id, @RequestBody JsonNode body) {
        return transition(id,body,"internal_damage","available","under_repair");
    }

    @PostMapping("/assets/{id}/complete-repair")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void repair(@PathVariable String id, @RequestBody JsonNode body) {
        transition(id,body,"repair","under_repair","available");
    }

    @PostMapping("/assets/{id}/retire")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void retire(@PathVariable String id, @RequestBody JsonNode body) {
        switch (text(body,"kind",32)) {
            case "obsolete" -> transition(id,body,"retire","available","retired");
            case "damage_scrap" -> transition(id,body,"scrap","under_repair","retired");
            default -> throw ApiError.invalid();
        }
    }

    private Object transition(String id, JsonNode body, String event, String from, String to) {
        return commands.run(to.equals("retired")?"retire":event,id,body,() -> {
            var row = lock(id,body);
            if (!from.equals(row.get("physical_status"))) throw state();
            String field = event.equals("repair") ? "note" : "reason";
            if (!body.path(field).isString() || body.get(field).asString().isBlank())
                throw new ApiError(400,"REASON_REQUIRED","请填写原因或维修说明");
            String reason = text(body,field,2000);
            if (event.equals("internal_damage") && body.has("evidence_ids")) {
                if (!body.get("evidence_ids").isArray()) throw ApiError.invalid();
                for (var photo : body.get("evidence_ids")) evidence.bind(photo.asString(null),"damage_closeup",id);
            }
            db.update("UPDATE equipment_instance SET physical_status=?,version=version+1 WHERE instance_id=?",to,id);
            if (!event.equals("repair")) disruptions.markAffected(id,event,reason);
            commands.audit(event,id,body);
            return event.equals("internal_damage") ? detail(row.get("asset_code").toString()) : null;
        });
    }

    @PostMapping("/assets/{id}/accessories")
    @ResponseStatus(HttpStatus.CREATED)
    Object add(@PathVariable String id, @RequestBody JsonNode body) {
        return accessory("add_accessory",id,body);
    }

    @PutMapping("/accessories/{id}")
    Object edit(@PathVariable String id, @RequestBody JsonNode body) {
        return accessory("edit_accessory",id,body);
    }

    @DeleteMapping("/accessories/{id}")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void delete(@PathVariable String id) { accessory("delete_accessory",id,json.createObjectNode()); }

    private Object accessory(String action, String target, JsonNode body) {
        return commands.run(action,target,body,() -> {
            boolean add = action.equals("add_accessory");
            String id = add ? UUID.randomUUID().toString() : target;
            String instance = add ? target : one(db.queryForList(
                "SELECT instance_id FROM accessory WHERE accessory_id=?",id)).get("instance_id").toString();
            if ("retired".equals(lock(instance,body).get("physical_status"))) throw state();
            if (!add) one(db.queryForList("SELECT * FROM accessory WHERE accessory_id=? FOR UPDATE",id));
            boolean delete = action.equals("delete_accessory");
            if (delete) db.update("DELETE FROM accessory WHERE accessory_id=?",id);
            else {
                String name = text(body,"name",100);
                String unit = text(body,"unit",32);
                var qty = body.path("expected_qty");
                if (!qty.isInt() || qty.asInt()<1) throw ApiError.invalid();
                if (add) db.update("INSERT INTO accessory(accessory_id,instance_id,name,unit,expected_qty) VALUES(?,?,?,?,?)",
                    id,instance,name,unit,qty.asInt());
                else db.update("UPDATE accessory SET name=?,unit=?,expected_qty=? WHERE accessory_id=?",name,unit,qty.asInt(),id);
            }
            commands.audit(action,instance,json.createObjectNode().put("accessory_id",id).set("input",body));
            return delete ? null : db.queryForMap("SELECT * FROM accessory WHERE accessory_id=?",id);
        });
    }
}
