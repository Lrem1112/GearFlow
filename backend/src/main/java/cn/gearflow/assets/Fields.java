package cn.gearflow.assets;

import cn.gearflow.ApiError;
import java.util.*;
import tools.jackson.databind.JsonNode;

final class Fields {
    static String text(JsonNode body, String field, int limit) {
        JsonNode value = body.path(field);
        if (!value.isString() || value.asString().isBlank() || value.asString().length() > limit)
            throw ApiError.invalid();
        return value.asString().strip();
    }

    static void version(JsonNode body, String field, Map<String,Object> row, String column) {
        if (!body.has(field)) return;
        var expected = body.get(field);
        if (!expected.isInt()) throw ApiError.invalid();
        if (expected.asInt() != (int)row.get(column))
            throw new ApiError(409,"CONFLICT_VERSION","数据已更新，请刷新",
                Map.of("current_version",row.get(column),"latest_state",row));
    }

    static ApiError missing() { return new ApiError(404,"NOT_FOUND","目标不存在"); }
    static ApiError state() { return new ApiError(409,"LINE_STATE_INVALID","当前状态不允许此操作"); }

    static Map<String,Object> one(List<Map<String,Object>> rows) {
        if (rows.isEmpty()) throw missing();
        return rows.getFirst();
    }
}
