package cn.gearflow.assets;

import cn.gearflow.ApiError;
import org.junit.jupiter.api.Test;
import tools.jackson.databind.ObjectMapper;
import static org.junit.jupiter.api.Assertions.*;

class CatalogTest {
    private final ObjectMapper json = new ObjectMapper();

    @Test
    void neverCombineResolutionAndFpsAcrossModes() {
        var camera = (tools.jackson.databind.node.ObjectNode)json.readTree("""
            {"kind":"CAM","lens_mount":"E","battery_model":null,"video_modes_complete":true,
             "video_modes":[{"width_px":3840,"height_px":2160,"fps":60},
                            {"width_px":1920,"height_px":1080,"fps":120}]}
            """);
        var video = (tools.jackson.databind.node.ObjectNode)json.readTree("""
            {"width_px":3840,"height_px":2160,"fps":120}
            """);
        Catalog.validate("CAM",camera);
        assertEquals("mismatch",Catalog.compare(camera,null,video,1).get("status"));
        camera.put("video_modes_complete",false);
        assertEquals("unknown",Catalog.compare(camera,null,video,1).get("status"));
        video.put("fps",59.94);
        assertEquals("match",Catalog.compare(camera,null,video,1).get("status"));
        video.put("fps",0);
        assertThrows(ApiError.class,() -> Catalog.compare(camera,null,video,1));
    }

    @Test
    void unknownBatteryMustNotMatchUnknownCameraBattery() {
        var camera = json.readTree("{\"kind\":\"CAM\",\"battery_model\":null}");
        var battery = json.readTree("{\"kind\":\"BAT\",\"battery_model\":null}");
        assertEquals("unknown",Catalog.compare(camera,battery,null,1).get("status"));
        assertThrows(ApiError.class,() -> Catalog.validate("LEN",battery));
    }
}
