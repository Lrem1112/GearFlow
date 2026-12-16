package cn.gearflow.assets;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;
import static cn.gearflow.assets.Fields.*;

@RestController
@RequestMapping("/api")
public class Catalog {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final Commands commands;

    Catalog(JdbcTemplate db, ObjectMapper json, Commands commands) {
        this.db = db;
        this.json = json;
        this.commands = commands;
    }

    private Map<String,Object> decode(Map<String,Object> row) {
        for (var key : List.of("fixed_category_attributes","structured_specs"))
            if (row.get(key) != null) row.put(key,json.readTree(row.get(key).toString()));
        return row;
    }

    Map<String,Object> type(String id, boolean lock) {
        return decode(one(db.queryForList("SELECT * FROM equipment_type WHERE type_id=?"+(lock?" FOR UPDATE":""),id)));
    }

    @GetMapping("/equipment-types")
    List<?> list() {
        return db.queryForList("SELECT * FROM equipment_type ORDER BY type_id").stream().map(this::decode).toList();
    }

    @PutMapping("/equipment-types/{id}/specs")
    Object update(@PathVariable String id, @RequestBody JsonNode body) {
        return commands.run("specs",id,body,() -> {
            var row = type(id,true);
            version(body,"expected_revision",row,"spec_revision");
            var specs = body.path("structured_specs");
            validate(row.get("category_code").toString(),specs);
            db.update("UPDATE equipment_type SET structured_specs=?,spec_revision=spec_revision+1 WHERE type_id=?",
                specs.toString(),id);
            commands.audit("specs",id,body);
            return type(id,false);
        });
    }

    private static void require(boolean valid) {
        if (!valid) throw new ApiError(422,"SPEC_INVALID","请核对分类、规格字段类型及拍摄模式");
    }

    private static void mode(JsonNode m) {
        for (String field : List.of("width_px","height_px"))
            require(m.path(field).isInt() && m.get(field).asInt()>0);
        require(m.path("fps").isNumber() && m.get("fps").asDouble()>0 && Double.isFinite(m.get("fps").asDouble()));
    }

    static void validate(String kind, JsonNode s) {
        require(kind.equals(s.path("kind").asString("")));
        for (var field : List.of("lens_mount","battery_model","mount","focal_length","max_aperture","sensor_format","max_resolution"))
            if (s.hasNonNull(field)) require(s.get(field).isString() && !s.get(field).asString().isBlank());
        switch (kind) {
            case "CAM" -> {
                require(s.has("lens_mount") && s.has("battery_model") && s.path("video_modes_complete").isBoolean()
                    && s.path("video_modes").isArray());
                s.get("video_modes").forEach(Catalog::mode);
            }
            case "LEN" -> require(s.has("mount") && (!s.hasNonNull("is_zoom") || s.get("is_zoom").isBoolean()));
            case "BAT" -> {
                require(s.has("battery_model"));
                if (s.hasNonNull("capacity_mah")) require(s.get("capacity_mah").isInt() && s.get("capacity_mah").asInt()>0);
                if (s.hasNonNull("voltage_v")) require(s.get("voltage_v").isNumber() && s.get("voltage_v").asDouble()>0);
            }
            default -> require(s.path("fields").isObject());
        }
    }

    @PostMapping("/compatibility/check")
    Object check(@RequestBody JsonNode body) {
        var camera = type(text(body,"camera_type_id",64),false);
        var target = type(text(body,"target_type_id",64),false);
        int rev = Math.max((int)camera.get("spec_revision"),(int)target.get("spec_revision"));
        return compare((JsonNode)camera.get("structured_specs"),(JsonNode)target.get("structured_specs"),
            body.get("required_video_mode"),rev);
    }

    public static Map<String,Object> compare(JsonNode cam, JsonNode target, JsonNode video, int revision) {
        String status = "unknown";
        String rule = "UNSUPPORTED";
        List<String> fields = List.of();
        if (video != null) mode(video);
        if (cam != null && "CAM".equals(cam.path("kind").asString(""))) {
            if (video != null) {
                rule = "CAM_VIDEO_MODE";
                fields = List.of("video_modes","video_modes_complete");
                if (cam.path("video_modes_complete").asBoolean(false)) status = "mismatch";
                for (var m : cam.path("video_modes")) {
                    if (m.path("width_px").equals(video.get("width_px")) &&
                        m.path("height_px").equals(video.get("height_px")) &&
                        m.path("fps").asDouble() >= video.get("fps").asDouble()) status = "match";
                }
            } else if (target != null && Set.of("LEN","BAT").contains(target.path("kind").asString(""))) {
                boolean lens = "LEN".equals(target.get("kind").asString());
                rule = lens ? "CAM_LEN_MOUNT" : "CAM_BAT_MODEL";
                fields = lens ? List.of("lens_mount","mount") : List.of("battery_model");
                String a = cam.path(fields.getFirst()).asString("");
                String b = target.path(fields.getLast()).asString("");
                if (!a.isBlank() && !b.isBlank()) status = a.equalsIgnoreCase(b) ? "match" : "mismatch";
            }
        }
        String reason = switch (status) {
            case "match" -> "已核实的规格符合要求";
            case "mismatch" -> "已核实的规格不符合要求";
            default -> "缺少完整规格或比对规则，请人工核对";
        };
        return Map.of("status",status,"rule_id",rule,"compared_fields",fields,"reason",reason,"spec_revision",revision);
    }
}
