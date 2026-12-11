package cn.gearflow.assets;

import cn.gearflow.ApiError;
import java.util.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.transaction.annotation.*;
import org.springframework.web.bind.annotation.*;
import tools.jackson.databind.JsonNode;
import tools.jackson.databind.node.JsonNodeFactory;
import static cn.gearflow.assets.Fields.*;

@RestController
@RequestMapping("/api/disruptions")
public class Disruptions {
    private static final String SELECT = """
        SELECT d.disruption_id,r.reservation_id,r.line_id,r.instance_id,r.project_id,r.project_code,
        r.project_name,DATE_FORMAT(r.planned_start,'%Y-%m-%d') AS planned_start,
        DATE_FORMAT(r.planned_end,'%Y-%m-%d') AS planned_end,
        d.trigger_event_type,d.reason,d.status,
        DATE_FORMAT(d.created_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS created_at,d.resolved_by,
        DATE_FORMAT(d.resolved_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS resolved_at,d.resolution_note
        FROM reservation_disruption d JOIN reservation r USING(reservation_id)
        """;
    private final JdbcTemplate db;
    private final Commands commands;

    Disruptions(JdbcTemplate db, Commands commands) {
        this.db = db;
        this.commands = commands;
    }

    // Call after locking the instance, within the same damage/loss transaction.
    @Transactional(propagation=Propagation.MANDATORY)
    public void markAffected(String instance, String event, String reason) {
        db.update("""
            INSERT INTO reservation_disruption(disruption_id,reservation_id,trigger_event_type,reason)
            SELECT UUID(),reservation_id,?,? FROM reservation
            WHERE instance_id=? AND status='valid' AND planned_end>=CURRENT_DATE
            ON DUPLICATE KEY UPDATE trigger_event_type=?,reason=?
            """,event,reason,instance,event,reason);
    }

    @Transactional(propagation=Propagation.MANDATORY)
    public void closeOnCancel(String line, String actor) {
        db.update("""
            UPDATE reservation_disruption d JOIN reservation r USING(reservation_id)
            SET d.status='cancelled',d.resolved_by=?,d.resolved_at=NOW(3)
            WHERE r.line_id=? AND r.status='released' AND d.status='open'
            """,actor,line);
    }

    @Transactional(propagation=Propagation.MANDATORY)
    public void assertNotBlocked(String line) {
        if (!db.queryForList("""
            SELECT disruption_id FROM reservation_disruption JOIN reservation USING(reservation_id)
            WHERE line_id=? AND reservation_disruption.status='open' FOR UPDATE
            """,line).isEmpty()) throw new ApiError(409,"RESERVATION_DISRUPTED","该预约尚未复核放行");
    }

    @GetMapping
    List<?> list(@RequestParam(required=false) String status,
                 @RequestParam(name="project_id",required=false) String project) {
        if (status != null && !Set.of("open","recovered","cancelled").contains(status)) throw ApiError.invalid();
        return db.queryForList(SELECT+"""
            WHERE (? IS NULL OR d.status=?) AND (? IS NULL OR r.project_id=?)
            AND (?='equipment_manager' OR r.lead_id=?) ORDER BY d.created_at DESC
            """,status,status,project,project,commands.actor().get("system_role"),commands.uid());
    }

    @PostMapping("/{id}/review-recovery")
    Object recover(@PathVariable String id, @RequestBody(required=false) JsonNode input) {
        var body = input == null ? JsonNodeFactory.instance.objectNode() : input;
        return commands.run("review_recovery",id,body,() -> {
            String instance = one(db.queryForList(SELECT+" WHERE d.disruption_id=?",id)).get("instance_id").toString();
            var asset = db.queryForMap("SELECT physical_status FROM equipment_instance WHERE instance_id=? FOR UPDATE",instance);
            if (!"available".equals(asset.get("physical_status")))
                throw new ApiError(409,"GATE_AVAILABILITY","设备尚未恢复可使用");
            var reservation = one(db.queryForList("""
                SELECT r.*,d.status AS disruption_status,r.planned_end<CURRENT_DATE AS expired
                FROM reservation r JOIN reservation_disruption d USING(reservation_id)
                WHERE d.disruption_id=? FOR UPDATE
                """,id));
            if (!"open".equals(reservation.get("disruption_status")) || !"valid".equals(reservation.get("status")))
                throw state();
            if (((Number)reservation.get("expired")).intValue()!=0)
                throw new ApiError(422,"OUT_OF_BOOKING_WINDOW","原预约已过期，请取消原明细");
            if (!db.queryForList("""
                SELECT reservation_id FROM reservation WHERE instance_id=? AND reservation_id<>?
                AND status<>'released' AND planned_start<=? AND planned_end>=? FOR UPDATE
                """,instance,reservation.get("reservation_id"),reservation.get("planned_end"),
                reservation.get("planned_start")).isEmpty())
                throw new ApiError(409,"GATE_CONFLICT","同一设备存在重叠预约");
            if (db.update("""
                UPDATE reservation_disruption d JOIN reservation r USING(reservation_id)
                SET d.status='recovered',d.resolved_by=?,d.resolved_at=NOW(3),d.resolution_note=?
                WHERE d.disruption_id=? AND d.status='open' AND r.status='valid' AND r.planned_end>=CURRENT_DATE
                """,commands.uid(),body.has("note")?text(body,"note",2000):null,id)!=1) throw state();
            commands.audit("review_recovery",instance,JsonNodeFactory.instance.objectNode().put("disruption_id",id).set("input",body));
            return db.queryForMap(SELECT+" WHERE d.disruption_id=?",id);
        });
    }
}
