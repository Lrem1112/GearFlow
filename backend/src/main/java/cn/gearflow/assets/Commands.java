package cn.gearflow.assets;

import cn.gearflow.ApiError;
import jakarta.servlet.http.*;
import java.security.*;
import java.util.*;
import java.util.function.Supplier;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import tools.jackson.databind.*;

@Service
class Commands {
    private final JdbcTemplate db;
    private final ObjectMapper json;
    private final HttpServletRequest request;
    private final HttpServletResponse response;

    Commands(JdbcTemplate db, ObjectMapper json, HttpServletRequest request, HttpServletResponse response) {
        this.db = db;
        this.json = json;
        this.request = request;
        this.response = response;
    }

    Map<?,?> actor() { return (Map<?,?>) request.getAttribute("actor"); }
    String uid() { return actor().get("user_id").toString(); }

    void manager() {
        if (!"equipment_manager".equals(actor().get("system_role"))) throw forbidden();
    }

    private ApiError forbidden() {
        return new ApiError(403,"FORBIDDEN","需要器材管理员权限");
    }

    @Transactional
    public Object run(String action, String target, JsonNode body, Supplier<Object> work) {
        manager();
        String key = request.getHeader("Idempotency-Key");
        if (key == null && action.equals("delete_accessory")) key = UUID.randomUUID().toString();
        if (key == null || !key.matches("(?i)[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"))
            throw ApiError.invalid();
        String hash = digest(target + "\n" + json.writeValueAsString(canonical(body)));
        db.update("""
            INSERT INTO asset_command(actor_id,action,operation_id,fingerprint) VALUES(?,?,?,?)
            ON DUPLICATE KEY UPDATE operation_id=operation_id
            """,uid(),action,key,hash);
        var prior = db.queryForMap("""
            SELECT fingerprint,result FROM asset_command
            WHERE actor_id=? AND action=? AND operation_id=? FOR UPDATE
            """,uid(),action,key);
        if (db.queryForList("""
            SELECT user_id FROM account WHERE user_id=? AND enabled AND system_role='equipment_manager' FOR SHARE
            """,uid()).isEmpty()) throw forbidden();
        if (!hash.equals(prior.get("fingerprint")))
            throw new ApiError(409,"IDEMPOTENCY_CONFLICT","同一操作编号的内容或目标发生变化");
        if (prior.get("result") != null) {
            response.setHeader("X-Idempotency-Replayed","true");
            return json.readTree(prior.get("result").toString()).get("value");
        }
        Object result = work.get();
        var envelope = json.createObjectNode();
        envelope.set("value",json.valueToTree(result));
        db.update("UPDATE asset_command SET result=? WHERE actor_id=? AND action=? AND operation_id=?",
            envelope.toString(),uid(),action,key);
        return result;
    }

    void audit(String action, String target, JsonNode input) {
        db.update("INSERT INTO asset_audit(actor_id,action,target_id,payload) VALUES(?,?,?,?)",
            uid(),action,target,input.toString());
    }

    private Object canonical(JsonNode node) {
        if (node.isObject()) {
            Map<String,Object> sorted = new TreeMap<>();
            node.properties().forEach(e -> sorted.put(e.getKey(),canonical(e.getValue())));
            return sorted;
        }
        if (node.isArray()) return node.valueStream().map(this::canonical).toList();
        return node;
    }

    private String digest(String value) {
        try {
            return HexFormat.of().formatHex(MessageDigest.getInstance("SHA-256")
                .digest(value.getBytes(java.nio.charset.StandardCharsets.UTF_8)));
        } catch (NoSuchAlgorithmException e) {
            throw new IllegalStateException(e);
        }
    }
}
