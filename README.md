# GearFlow：媒体团队设备借用与项目调度系统

GearFlow 是一个面向中小型媒体团队、校园影视社团及独立工作室的设备借还与项目调度管理系统。系统旨在替代传统粗放的纸质/口头借还流程，建立以拍摄项目为调度核心、两级资产台账（SPU/SKU）、设备全生命周期可追溯、细粒度审批核验及轻量 AI 清单辅助的规范化管理闭环。

## 仓库目录

- [`docs/`](docs/README.md)：第一部分（构想与需求分析）、第二部分（设计工件）及第三部分（实现与评估）文档与图源
- [`poc/`](poc/README.md)：6 项核心设计 PoC + Playwright 首屏测试套件与实测报告（`poc/results/POC_REPORT.md`，31/31 PASS）
- [`test-data/`](test-data/README.md)：全流程功能测试数据集生成器（`seed.py empty` / `full`）
- [`api/`](api/README.md)：OpenAPI 3.0.3 契约与前后端接口规约（54 路径 / 59 操作 / 77 Schema）
- [`deploy/`](deploy/README.md)：Caddy 入口配置与本地/生产部署约定
- [`frontend/`](frontend/README.md)：Vue 3 + TypeScript 前端应用（P0–P10 十一屏，含 Vitest 与 Playwright E2E）
- `scripts/`：Part II 架构图与设计模型渲染脚本

## 后端

[Java 21 后端启动与联调说明](backend/README.md)

## 整栈运行（Docker Compose）

根目录 [`compose.yaml`](compose.yaml) 拼装 `ingress`（Caddy + Vue 静态产物）、`backend`（Spring Boot）与 `db`（MySQL 8.4），并把入口网络 `ingress_net` 与数据库网络 `data_net` 隔离。只有 `ingress` 发布宿主机端口，`backend` 与 `db` 均不映射宿主机端口。

```sh
cp .env.example .env
# 编辑 .env，至少设置不同的 DB_PASSWORD、BOOTSTRAP_PASSWORD
docker compose up --build -d
docker compose ps
```

本机 HTTP 回环默认访问 <http://127.0.0.1:8080/>。首次启动且数据库为空时，使用 `.env` 中的 `BOOTSTRAP_PASSWORD` 以 `manager` 登录；初始化完成后可将该变量留空并重建后端容器。查看日志用 `docker compose logs -f`，停止并删除本栈卷用 `docker compose down -v`。

本机回环使用 `deploy/Caddyfile.local`（纯 HTTP，`COOKIE_SECURE=false`）。正式 HTTPS 需设置 `CADDYFILE_PATH=./deploy/Caddyfile`、`APP_DOMAIN=<有效域名>`、`COOKIE_SECURE=true`，并在生产 Compose override 中把入口容器的 `80`、`443` 发布到宿主机；根目录默认映射 `127.0.0.1:${APP_PORT:-8080}:80` 仅用于本机验收，不能直接承担公网 HTTPS。

### AI 建议配置（PR #59 / BYOK）

PR #59 已将 AI 建议接入兼容 OpenAI 协议的 DeepSeek 网关，并新增 `V4__ai.sql` 的 `ai_call_log` 配额/调用审计表。AI 采用**自带密钥（BYOK）**：真实 API Key 只在浏览器「AI 建议 → API 设置」中填写并随请求发送，服务端不持久化、不写日志；因此**未配置任何外部 AI 密钥时，根目录整栈仍可零报错启动**，只是调用 AI 时会提示先填写 Key。

根目录 Compose 会把以下可选变量透传给后端，默认值见 [`.env.example`](.env.example)：`AI_BASE_URL`、`AI_MODEL`、`AI_TIMEOUT_SECONDS`、`AI_DAILY_QUOTA`、`AI_ALLOWED_HOSTS`、`AI_CONNECT_TIMEOUT_SECONDS`。自定义网关必须使用 HTTPS 标准端口，且其主机名必须列入 `AI_ALLOWED_HOSTS`；回环、私网和链路本地地址会被拒绝。不要把真实 Key 写入 `.env` 或仓库。
