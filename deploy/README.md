# GearFlow 前端构建与入口部署配置说明

本目录承载 [02-系统架构与关键决策.md §4.3](../docs/设计工件/02-系统架构与关键决策/02-系统架构与关键决策.md) 约定的 Caddy 入口路由配置，配合 [`../frontend/Dockerfile`](../frontend/Dockerfile) 构建包含静态产物的入口容器。

## 1. 本地开发同源代理

在 `frontend/` 下：

1. 拷贝环境变量模板：`cp .env.example .env.local`（`.env.*` 已列入 `.gitignore`）。
2. 默认 `VITE_API_MODE=mock` 走本地 Pinia 演示数据；联调本地 Spring Boot 时改为 `VITE_API_MODE=real`、`VITE_ENABLE_DEMO_TOOLS=false`（或使用 `VITE_API_MODE=hybrid` 配合 `VITE_API_REAL_MODULES` 按模块切入），`vite.config.ts` 会自动将 `/api/*` 代理到 `VITE_API_PROXY_TARGET`（默认 `http://localhost:8080`），保持同源以支持 Session Cookie 与 CSRF。

## 2. 构建入口镜像

在仓库根目录 `GearFlow/` 执行（确保能读取根目录 `.dockerignore` 与 `deploy/Caddyfile`）：

```bash
docker build -f frontend/Dockerfile -t gearflow-ingress:latest .
```

如需构建纯前端演示镜像（启用 `DemoTools` 且走 Mock）：

```bash
docker build -f frontend/Dockerfile \
  --build-arg VITE_API_MODE=mock \
  --build-arg VITE_ENABLE_DEMO_TOOLS=true \
  -t gearflow-demo:latest .
```

> **镜像基线说明（§4.3.2）**：当前阶段已在 `Dockerfile` 固定基础镜像精确版本标签（`node:22.20.0-alpine`、`caddy:2.9.1-alpine`）；`@sha256:...` 摘要锁定将在 Compose 整栈部署落地时通过 `docker buildx imagetools inspect` 补齐。

## 3. 与后端拼装 Docker Compose 约定

- **网络隔离（§4.3.1）**：入口容器仅连接 `ingress_net`（正式部署发布宿主机 `80`/`443`，本机回环默认发布 `127.0.0.1:${APP_PORT:-8080}`）；后端容器连接 `ingress_net` + `data_net`（仅内部监听 `8080`，不发布宿主机端口）；MySQL 仅连接 `data_net`。
- **正式 HTTPS**：设置环境变量 `APP_DOMAIN` 为有效域名，并持久化 Caddy `/data` 与 `/config` 卷保存 TLS 证书。
- **本机 HTTP 回环演示**：将 `deploy/Caddyfile.local` 只读挂载到 `/etc/caddy/Caddyfile`。由于本机回环走纯 HTTP（`:80`），而后端默认 `COOKIE_SECURE=true`，请在本地 Docker Compose / 后端环境变量中显式设置 **`COOKIE_SECURE=false`**，否则浏览器不会保存 Session Cookie 导致登录无法保持。
- **分流保证**：`@api path /api /api/*` 与 SPA `handle` 块互斥，裸 `/api` 与未知 `/api/*` 请求均交由后端返回 `404`/JSON，不会回退返回 `index.html`。
- **AI 网关透传（PR #59）**：根目录 Compose 将 `AI_BASE_URL`、`AI_MODEL`、`AI_TIMEOUT_SECONDS`、`AI_DAILY_QUOTA`、`AI_ALLOWED_HOSTS`、`AI_CONNECT_TIMEOUT_SECONDS` 透传给后端，默认值可直接启动。AI 使用浏览器端 BYOK，真实 Key 不进入 `.env` 或服务端；未配置 Key 不影响整栈启动。自定义网关须为 HTTPS 标准端口并列入 `AI_ALLOWED_HOSTS`。

## 4. 根目录一键整栈

根目录 [`../compose.yaml`](../compose.yaml) 已按上述约定拼装 `ingress`、`backend`、`db` 三个服务：

```sh
cd ..
cp .env.example .env
# 编辑 .env：DB_PASSWORD 与 BOOTSTRAP_PASSWORD 使用不同的随机值
docker compose up --build -d
docker compose ps
```

本机 HTTP 回环默认使用 `deploy/Caddyfile.local`，只监听 `127.0.0.1:${APP_PORT:-8080}`，访问 <http://127.0.0.1:8080/>。等待 `db` 健康、Flyway 迁移完成及 `backend` 就绪后，`/api/*` 由 Caddy 反代到 `backend:8080`，其余路径返回 Vue 静态产物并支持 History 路由回退。`COOKIE_SECURE` 在根目录 Compose 中默认为 `false`，仅适用于本机 HTTP。

AI 建议无需在部署环境配置外部模型密钥：PR #59 的 DeepSeek 网关使用客户端自带 Key（BYOK），未填 Key 时仅 AI 入口返回可解释提示，不影响 `db`、`backend`、`ingress` 启动。如需改网关，可在 `.env` 设置上述 `AI_*` 变量；根目录 `.env.example` 已列出默认值与限制。

正式 HTTPS 切换：

1. 在 `.env` 中将 `CADDYFILE_PATH` 设为 `./deploy/Caddyfile`，`APP_DOMAIN` 设为已解析到主机的有效域名，`COOKIE_SECURE=true`。
2. 当前 `compose.yaml` 只把入口容器的 `80` 映射到宿主机回环端口，供本机验收使用。正式部署需增加 Compose override 替换端口映射，例如在仓库根目录创建 `compose.https.yaml`：

   ```yaml
   services:
     ingress:
       ports: !override
         - "80:80"
         - "443:443"
   ```

3. 用基础编排与生产覆盖一起启动（`!override` 需 Compose 2.24.4+）：

   ```sh
   docker compose -f compose.yaml -f compose.https.yaml up --build -d
   ```

   保留 `caddy_data`、`caddy_config` 卷以持久化 ACME 证书与 Caddy 状态；首次签发证书需要域名可解析、`80`/`443` 可达。不要把 `Caddyfile.local` 用于公网。

清理本机整栈及其卷：`docker compose down -v`。
