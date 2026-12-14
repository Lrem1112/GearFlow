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

- **网络隔离（§4.3.1）**：入口容器仅连接 `ingress_net`（发布宿主机 `80`/`443`）；后端容器连接 `ingress_net` + `data_net`（仅内部监听 `8080`，不发布宿主机端口）；MySQL 仅连接 `data_net`。
- **正式 HTTPS**：设置环境变量 `APP_DOMAIN` 为有效域名，并持久化 Caddy `/data` 与 `/config` 卷保存 TLS 证书。
- **本机 HTTP 回环演示**：将 `deploy/Caddyfile.local` 只读挂载到 `/etc/caddy/Caddyfile`。由于本机回环走纯 HTTP（`:80`），而后端默认 `COOKIE_SECURE=true`，请在本地 Docker Compose / 后端环境变量中显式设置 **`COOKIE_SECURE=false`**，否则浏览器不会保存 Session Cookie 导致登录无法保持。
- **分流保证**：`@api path /api /api/*` 与 SPA `handle` 块互斥，裸 `/api` 与未知 `/api/*` 请求均交由后端返回 `404`/JSON，不会回退返回 `index.html`。
