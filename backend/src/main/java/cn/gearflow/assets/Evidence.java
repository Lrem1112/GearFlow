package cn.gearflow.assets;

import cn.gearflow.ApiError;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import javax.imageio.ImageIO;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.io.FileSystemResource;
import org.springframework.http.*;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.multipart.MultipartFile;
import static cn.gearflow.assets.Fields.*;

@RestController
@RequestMapping("/api/files")
class Evidence {
    private static final String SELECT = """
        SELECT evidence_id,purpose,'uploaded' AS upload_status,
        CONCAT('/api/files/',evidence_id) AS object_reference,
        DATE_FORMAT(uploaded_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS uploaded_at,
        target_type,target_id FROM asset_evidence
        """;
    private static final Set<String> PURPOSES =
        Set.of("baseline", "handover_general", "inspection_general", "damage_closeup");
    private final Path root;
    private final JdbcTemplate db;
    private final Commands commands;

    Evidence(@Value("${EVIDENCE_DIR:./private-evidence}") String dir, JdbcTemplate db, Commands commands) {
        this.root = Path.of(dir);
        this.db = db;
        this.commands = commands;
    }

    @PostMapping
    @ResponseStatus(HttpStatus.CREATED)
    Object upload(@RequestParam MultipartFile file, @RequestParam String purpose) throws IOException {
        if (!PURPOSES.contains(purpose) || file.isEmpty()) throw ApiError.invalid();
        String media;
        try (var stream = ImageIO.createImageInputStream(file.getInputStream())) {
            var readers = ImageIO.getImageReaders(stream);
            if (!readers.hasNext()) throw ApiError.invalid();
            var reader = readers.next();
            try {
                reader.setInput(stream);
                media = switch (reader.getFormatName().toLowerCase(Locale.ROOT)) {
                    case "jpeg" -> "image/jpeg";
                    case "png" -> "image/png";
                    default -> throw ApiError.invalid();
                };
                if ((long)reader.getWidth(0)*reader.getHeight(0)>24000000L) throw ApiError.invalid();
                reader.read(0);
            } finally {
                reader.dispose();
            }
        } catch (IOException e) {
            throw ApiError.invalid();
        }
        String id = UUID.randomUUID().toString();
        Files.createDirectories(root);
        Path path = root.resolve(id);
        try (var input = file.getInputStream()) {
            Files.copy(input,path);
            db.update("""
                INSERT INTO asset_evidence(evidence_id,owner_id,purpose,media_type,uploaded_at)
                VALUES(?,?,?,?,NOW(3))
                """, id,commands.uid(),purpose,media);
        } catch (RuntimeException | IOException e) {
            Files.deleteIfExists(path);
            throw e;
        }
        return db.queryForMap(SELECT+" WHERE evidence_id=?",id);
    }

    @GetMapping("/{id}")
    ResponseEntity<?> load(@PathVariable String id) {
        var rows = db.queryForList("""
            SELECT evidence_id,owner_id,media_type,target_type,target_id,
            (uploaded_at>NOW()-INTERVAL 24 HOUR) AS fresh FROM asset_evidence WHERE evidence_id=?
            """,id);
        if (rows.isEmpty()) throw missing();
        var row = rows.getFirst();
        Object fresh = row.get("fresh");
        boolean freshFlag = fresh instanceof Boolean flag ? flag
            : fresh instanceof Number number && number.intValue() != 0;
        boolean allowed;
        if (row.get("target_id") == null) {
            // Unbound temporary upload: the uploader within 24 hours, or — for handover
            // evidence already referenced by a return declaration — managers and that
            // project's members (the evidence is bound to the receive record on receipt).
            allowed = commands.uid().equals(row.get("owner_id").toString()) && freshFlag;
            if (!allowed) {
                var declared = db.queryForList("""
                    SELECT 1 FROM return_declaration rd
                    WHERE JSON_CONTAINS(rd.evidence_ids, JSON_QUOTE(?))
                      AND (?='equipment_manager' OR EXISTS (
                        SELECT 1 FROM project_member m
                        WHERE m.project_id=rd.project_id AND m.user_id=?))
                    LIMIT 1
                    """, id, commands.actor().get("system_role"), commands.uid());
                allowed = !declared.isEmpty();
            }
        } else {
            // Bound evidence follows the business object's authorization; managers may
            // read all bound business evidence, members only their project's evidence.
            allowed = "equipment_manager".equals(commands.actor().get("system_role"));
            if (!allowed) {
                String type = row.get("target_type") == null ? "" : row.get("target_type").toString();
                if ("handover".equals(type))
                    allowed = memberOf("""
                        SELECT 1 FROM handover_record h
                        JOIN borrow_line l ON l.line_id=h.line_id
                        JOIN borrow_request r USING(request_id)
                        JOIN project_member m ON m.project_id=r.project_id AND m.user_id=?
                        WHERE h.record_id=?
                        """, commands.uid(), row.get("target_id"));
                else if ("inspection".equals(type) || "damage".equals(type))
                    allowed = memberOf("""
                        SELECT 1 FROM inspection_record i
                        JOIN borrow_line l ON l.line_id=i.line_id
                        JOIN borrow_request r USING(request_id)
                        JOIN project_member m ON m.project_id=r.project_id AND m.user_id=?
                        WHERE i.inspection_id=?
                        """, commands.uid(), row.get("target_id"));
            }
        }
        if (!allowed) throw new ApiError(403,"FORBIDDEN","无权读取该照片");
        var file = new FileSystemResource(root.resolve(row.get("evidence_id").toString()));
        if (!file.exists()) throw missing();
        return ResponseEntity.ok().cacheControl(CacheControl.noStore())
            .header("X-Content-Type-Options","nosniff")
            .contentType(MediaType.parseMediaType(row.get("media_type").toString())).body(file);
    }

    private boolean memberOf(String sql, String userId, Object target) {
        return !db.queryForList(sql, userId, target).isEmpty();
    }

    List<?> list(String id) { return db.queryForList(SELECT+" WHERE target_id=? ORDER BY uploaded_at",id); }

    void bind(String id, String purpose, String instance) {
        if (id == null || db.update("""
            UPDATE asset_evidence SET target_type='instance',target_id=?
            WHERE evidence_id=? AND owner_id=? AND purpose=?
            AND target_id IS NULL AND uploaded_at>NOW()-INTERVAL 24 HOUR
            """,instance,id,commands.uid(),purpose)!=1)
            throw new ApiError(422,"GATE_EVIDENCE_REQUIRED","请上传有效且未绑定的设备照片");
        if ("baseline".equals(purpose))
            db.update("UPDATE equipment_instance SET baseline_id=? WHERE instance_id=?",id,instance);
    }
}
