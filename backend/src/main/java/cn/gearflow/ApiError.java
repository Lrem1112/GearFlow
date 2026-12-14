package cn.gearflow;

import java.util.*;
import org.springframework.http.*;
import org.springframework.http.converter.HttpMessageNotReadableException;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.servlet.resource.NoResourceFoundException;
import org.slf4j.LoggerFactory;

public class ApiError extends RuntimeException {
    final int status;
    final String code;
    final Map<String,Object> details;

    public ApiError(int status, String code, String message) {
        this(status, code, message, Map.of());
    }

    public ApiError(int status, String code, String message, Map<String,Object> details) {
        super(message);
        this.status = status;
        this.code = code;
        this.details = details;
    }

    public static ApiError invalid() {
        return new ApiError(400, "FORM_INVALID", "请检查输入字段");
    }
}

@RestControllerAdvice
class ApiErrors {
    @ExceptionHandler(Exception.class)
    ResponseEntity<?> handle(Exception e) {
        String id = UUID.randomUUID().toString();
        ApiError error = switch (e) {
            case ApiError a -> a;
            case org.springframework.web.multipart.MaxUploadSizeExceededException x ->
                new ApiError(413,"PAYLOAD_TOO_LARGE","图片不得超过 5 MB");
            case HttpMessageNotReadableException x -> ApiError.invalid();
            case MethodArgumentNotValidException x -> ApiError.invalid();
            case NoResourceFoundException x -> new ApiError(404,"NOT_FOUND","资源不存在");
            case org.springframework.web.ErrorResponse x -> new ApiError(x.getStatusCode().value(),"FORM_INVALID","请求格式或方法错误");
            default -> {
                LoggerFactory.getLogger(ApiErrors.class).error("request_id={}", id, e);
                yield new ApiError(500,"UNKNOWN","服务暂时不可用");
            }
        };
        Map<String,Object> body = new HashMap<>(error.details);
        body.put("request_id",id);
        body.put("message",error.getMessage());
        body.put("code",error.code);
        return ResponseEntity.status(error.status).body(body);
    }
}
