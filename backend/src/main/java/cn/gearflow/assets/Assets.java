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
        audit.forEach(row -> row.put("payload",json.readTree(row.get("payload").toString())));
        return Map.of("asset",asset,"type",catalog.type(asset.get("type_id").toString(),false),
            "accessories",db.queryForList("SELECT * FROM accessory WHERE instance_id=? ORDER BY name",id),
            "reservations",db.queryForList("""
                SELECT reservation_id,line_id,instance_id,planned_start AS start_date,planned_end AS end_date,
                status AS reservation_status FROM reservation WHERE instance_id=? ORDER BY planned_start
                """,id),
            "audit",audit,"evidence",manager?evidence.list(id):List.of(),
            "handovers",List.of(),"inspections",List.of());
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
