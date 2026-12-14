package cn.gearflow.workflow;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.*;

@RestController
@RequestMapping("/api")
class AiApi {
    private final Workflow wf;
    private final JdbcTemplate db;

    AiApi(Workflow wf, JdbcTemplate db) {
        this.wf = wf;
        this.db = db;
    }

    /**
     * Deterministic, catalogue-only planner (UC-11). It never invents model ids:
     * every suggestion is resolved against equipment_type, and `matched` records
     * whether the catalogue actually contains the category (BR-27).
     */
    @PostMapping("/ai/suggestions")
    Object suggest(@RequestBody JsonNode body) {
        wf.actor();
        String description = Workflow.text(body, "description", 2000).toLowerCase(Locale.ROOT);
        List<Map<String,Object>> types = db.queryForList("""
            SELECT type_id,category_code,name,model,structured_specs
            FROM equipment_type ORDER BY category_code,type_id
            """);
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

        Map<String,Object> out = new LinkedHashMap<>();
        out.put("suggestions", picks);
        out.put("degraded", types.isEmpty());
        if (types.isEmpty()) out.put("degrade_reason", "器材目录为空，请先由器材管理员建档");
        return out;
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
