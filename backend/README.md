# GearFlow 后端

Java 21、Spring Boot 4.1.3、Spring MVC、JDBC、Flyway、MySQL 8.4。与 #36 的同源 /api 契约对齐。当前提供认证基础，不含账号管理写接口。

## 本地运行

在 backend 目录创建仅本机使用的 .env 文件，设置 DB_PASSWORD 和 BOOTSTRAP_PASSWORD 为两个不同的随机密码（至少 12 个字符，至多 72 字节），本机 HTTP 调试另设 COOKIE_SECURE=false。运行以下命令。

```sh
docker compose up --build -d
docker compose logs -f app
```

访问 http://127.0.0.1:8080/actuator/health 查看 UP。数据库仅容器内可见。空库首次启动时提供 BOOTSTRAP_PASSWORD 才会创建器材管理员 manager，之后移除该变量并重建应用容器。重复启动不会重置密码。正式部署保留安全 Cookie 默认值，并使用 HTTPS 同源反代。切勿提交 .env。

本地已有 MySQL 时，创建 gearflow 库和仅有该库权限的 gearflow 用户，设置环境变量 DB_PASSWORD、DB_HOST、DB_PORT。使用 JDK 21 执行 ./mvnw verify 和 ./mvnw spring-boot:run（Windows 使用 .\mvnw.cmd）。迁移位于 src/main/resources/db/migration，合并前检查版本号冲突。

## 联调

- POST /api/auth/login 使用 JSON 字段 account、password。登录后保存 JSESSIONID，读取 XSRF-TOKEN Cookie 作为后续写请求的 X-XSRF-TOKEN 请求头。
- GET /api/auth/csrf 补发令牌。GET /api/auth/me 恢复登录态。GET /api/accounts 列出启用账号。POST /api/auth/logout 注销。
- 会话存于 MySQL，空闲 30 分钟失效。新控制器通过 @RequestAttribute("actor") 获取当前用户并检查业务权限。
- 在隔离的本机 HTTP 环境中，将首次启动密码设置到当前终端的 BOOTSTRAP_PASSWORD 环境变量，执行 python tests/smoke.py。脚本仅使用 Python 3 标准库，检查登录、令牌轮换、未授权访问和退出。
