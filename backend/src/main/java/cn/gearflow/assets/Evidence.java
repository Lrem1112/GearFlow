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
        IF(target_id IS NULL,NULL,'instance') AS target_type,target_id FROM asset_evidence
        """;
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
        commands.manager();
        if (!Set.of("baseline","damage_closeup").contains(purpose) || file.isEmpty()) throw ApiError.invalid();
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
            db.update("INSERT INTO asset_evidence(evidence_id,owner_id,purpose,media_type,uploaded_at) VALUES(?,?,?,?,NOW(3))",
                id,commands.uid(),purpose,media);
        } catch (RuntimeException | IOException e) {
            Files.deleteIfExists(path);
            throw e;
        }
        return db.queryForMap(SELECT+" WHERE evidence_id=?",id);
    }

    @GetMapping("/{id}")
    ResponseEntity<?> load(@PathVariable String id) {
        commands.manager();
        var row = one(db.queryForList("""
            SELECT evidence_id,media_type FROM asset_evidence WHERE evidence_id=? AND
            (target_id IS NOT NULL OR (owner_id=? AND uploaded_at>NOW()-INTERVAL 24 HOUR))
            """,id,commands.uid()));
        var file = new FileSystemResource(root.resolve(row.get("evidence_id").toString()));
        if (!file.exists()) throw missing();
        return ResponseEntity.ok().cacheControl(CacheControl.noStore()).header("X-Content-Type-Options","nosniff")
            .contentType(MediaType.parseMediaType(row.get("media_type").toString())).body(file);
    }

    List<?> list(String id) { return db.queryForList(SELECT+" WHERE target_id=? ORDER BY uploaded_at",id); }

    void bind(String id, String purpose, String instance) {
        if (id == null || db.update("""
            UPDATE asset_evidence SET target_id=? WHERE evidence_id=? AND owner_id=? AND purpose=?
            AND target_id IS NULL AND uploaded_at>NOW()-INTERVAL 24 HOUR
            """,instance,id,commands.uid(),purpose)!=1)
            throw new ApiError(422,"GATE_EVIDENCE_REQUIRED","请上传有效且未绑定的设备照片");
        if ("baseline".equals(purpose))
            db.update("UPDATE equipment_instance SET baseline_id=? WHERE instance_id=?",id,instance);
    }
}
