package cn.gearflow;

import jakarta.servlet.http.*;
import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;

import java.util.*;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.ApplicationRunner;
import org.springframework.context.annotation.Bean;
import org.springframework.http.HttpStatus;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.session.web.http.DefaultCookieSerializer;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.HandlerInterceptor;
import org.springframework.web.servlet.config.annotation.*;

@RestController
@RequestMapping("/api")
public class Auth implements HandlerInterceptor, WebMvcConfigurer {
    private final JdbcTemplate db;
    private final boolean secure;
    private final BCryptPasswordEncoder encoder = new BCryptPasswordEncoder(12);
    private final String dummy = encoder.encode(UUID.randomUUID().toString());
    private static final String FIELDS = "user_id,account,display_name,system_role,enabled,DATE_FORMAT(last_login_at,'%Y-%m-%dT%H:%i:%s.%f+08:00') AS last_login_at";

    Auth(JdbcTemplate db, @Value("${COOKIE_SECURE:true}") boolean secure) {
        this.db = db;
        this.secure = secure;
    }

    @Bean
    DefaultCookieSerializer cookieSerializer() {
        var cookie = new DefaultCookieSerializer();
        cookie.setCookieName("JSESSIONID");
        cookie.setSameSite("Lax");
        cookie.setUseSecureCookie(secure);
        cookie.setUseHttpOnlyCookie(true);
        return cookie;
    }

    @Bean
    ApplicationRunner bootstrap(@Value("${BOOTSTRAP_PASSWORD:}") String password) {
        return args -> {
            if (password.isEmpty() || db.queryForObject("SELECT COUNT(*) FROM account", Long.class) > 0) return;
            if (password.length() < 12 || password.getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 72)
                throw new IllegalArgumentException("Bootstrap password must be >=12 characters and <=72 bytes");
            db.update("INSERT INTO account(user_id,account,display_name,system_role,password_hash) VALUES(?,?,?,?,?)",
                UUID.randomUUID().toString(),"manager","器材管理员","equipment_manager",encoder.encode(password));
        };
    }

    @Override
    public void addInterceptors(InterceptorRegistry registry) {
        registry.addInterceptor(this).addPathPatterns("/api/**")
            .excludePathPatterns("/api/auth/login","/api/auth/csrf");
    }

    @Override
    public boolean preHandle(HttpServletRequest req, HttpServletResponse res, Object handler) {
        var session = req.getSession(false);
        var user = session == null ? null : session.getAttribute("uid");
        if (user == null) throw unauthorized();
        var actor = find(user.toString());
        if (!Set.of("GET","HEAD","OPTIONS").contains(req.getMethod())) {
            var token = session.getAttribute("csrf");
            if (token == null || !token.equals(req.getHeader("X-XSRF-TOKEN")))
                throw new ApiError(403,"CSRF_INVALID","请刷新安全令牌");
        }
        req.setAttribute("actor",actor);
        res.setHeader("Cache-Control","no-store");
        return true;
    }

    private ApiError unauthorized() {
        return new ApiError(401,"AUTH_REQUIRED","请先登录");
    }

    private Map<String,Object> find(String uid) {
        var rows = db.queryForList("SELECT "+FIELDS+" FROM account WHERE user_id=?",uid);
        if (rows.isEmpty()) throw unauthorized();
        var row = rows.getFirst();
        if (!Boolean.TRUE.equals(row.get("enabled")))
            throw new ApiError(403,"AUTH_ACCOUNT_DISABLED","账号已停用");
        return row;
    }

    @GetMapping("/auth/csrf")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void csrf(HttpServletRequest req, HttpServletResponse res) {
        var session = req.getSession();
        if (session.getAttribute("csrf") == null) session.setAttribute("csrf",UUID.randomUUID().toString());
        var cookie = new Cookie("XSRF-TOKEN",session.getAttribute("csrf").toString());
        cookie.setPath("/");
        cookie.setSecure(secure);
        cookie.setAttribute("SameSite","Lax");
        res.addCookie(cookie);
        res.setHeader("Cache-Control","no-store");
    }

    record Login(@NotBlank String account, @NotBlank String password) {}

    @PostMapping("/auth/login")
    Map<String,Object> login(@Valid @RequestBody Login input, HttpServletRequest req, HttpServletResponse res) {
        var rows = db.queryForList("SELECT user_id,password_hash FROM account WHERE account=?",input.account());
        String hash = rows.isEmpty() ? dummy : rows.getFirst().get("password_hash").toString();
        if (input.password().getBytes(java.nio.charset.StandardCharsets.UTF_8).length > 72 ||
            !encoder.matches(input.password(),hash) || rows.isEmpty())
            throw new ApiError(401,"AUTH_INVALID_ACCOUNT","账号或密码错误");
        String uid = rows.getFirst().get("user_id").toString();
        find(uid);
        if (req.getSession(false) != null) req.getSession().invalidate();
        req.getSession().setAttribute("uid",uid);
        csrf(req,res);
        db.update("UPDATE account SET last_login_at=NOW(3) WHERE user_id=?",uid);
        return find(uid);
    }

    @GetMapping("/auth/me")
    Map<String,Object> me(@RequestAttribute Map<String,Object> actor) { return actor; }

    @GetMapping("/accounts")
    List<Map<String,Object>> accounts() {
        return db.queryForList("SELECT "+FIELDS+" FROM account WHERE enabled ORDER BY account");
    }

    @PostMapping("/auth/logout")
    @ResponseStatus(HttpStatus.NO_CONTENT)
    void logout(HttpServletRequest req, HttpServletResponse res) {
        req.getSession().invalidate();
        var cookie = new Cookie("XSRF-TOKEN","");
        cookie.setPath("/");
        cookie.setSecure(secure);
        cookie.setMaxAge(0);
        res.addCookie(cookie);
    }
}
