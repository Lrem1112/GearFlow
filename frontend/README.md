# GearFlow 前端基座（a5 原型）

Vue 3 + Vite + TypeScript strict + Vue Router（history）+ Pinia + Element Plus（已装，按需引入）+ Tailwind CSS 4。

## 命令

```bash
cp src/mock/seed.example.json src/mock/seed.json   # 首次拉取需生成本地演示种子（不入 Git）
pnpm install          # pnpm 11，构建脚本审批在 pnpm-workspace.yaml
pnpm dev              # 本地开发
pnpm typecheck        # vue-tsc --noEmit
pnpm build            # typecheck + 生产构建
pnpm preview          # 预览 dist（截图脚本默认连 4173）
pnpm test:unit        # Vitest 单元测试
pnpm test:e2e         # Playwright E2E（Mock 桌面/窄屏 + OpenAPI 契约自测）
node scripts/screenshot.mjs   # 构建期自检截图（不是终版工件）
```

> 若本机存在 `.env.local` 且配置了 `VITE_API_MODE=real`、`VITE_ENABLE_DEMO_TOOLS=false`，运行 `pnpm test:e2e` 需显式覆写环境变量为 Mock 模式（PowerShell 示例：`$env:VITE_API_MODE='mock'; $env:VITE_ENABLE_DEMO_TOOLS='true'; pnpm test:e2e`）。

## 目录

```text
src/
├── api/            # index.ts 对外契约；mock.ts 实现（固定 520ms、ApiError）
├── components/     # AppShell / InboxDrawer / Drawer / StatusBadge / GatePanel
│                   # StatePanel / AppIcon
│                   # demo/DemoTools（右缘演示工具浮层，只在演示环境出现）
├── composables/    # useResource（300ms 骨架阈值）、useDemoSession
├── mock/           # seed.json（本地种子，已 gitignore）+ types.ts
├── router/         # history 路由与角色守卫
├── stores/         # auth（localStorage gf.currentUser）、data（内存）、ui（页面四态 + AI 六态 + 演示开关）
├── styles/         # tokens.css（唯一色值来源）、base.css、main.css、element.css
├── types/          # entities.ts（a3 的 15 个类）、labels.ts、ui.ts
├── utils/format.ts
└── views/          # P0–P10 十一屏；每屏自带四态与窄屏降级
```

## 约定

- **色值只在 `styles/tokens.css` 出现**，组件一律 `var(--gf-*)`；Tailwind 4 用 `@theme` 桥接同一批 Token，不需要 `tailwind.config.js` / `postcss.config.js`。
- 组件不直接读 `seed.json`，只经 `@/api`；写操作改 Pinia 内存，刷新即重置。
- 演示账号存 `localStorage.gf.currentUser`；切换身份只改会话、不重载页面（入口在右缘演示浮层）。
- 演示开关全部收在右缘的「演示」浮层里（见下节），业务页不再有第二处演示控制。
  `?clean=1` 优先级最高：浮层连同恢复入口一起不渲染，截图脚本靠它出干净图。
- 弹层一律 `<dialog>` + `showModal()`：点外关闭手写（pointerdown/up 都在外部），Esc 交给原生；背景滚动靠 `#app 100dvh + overflow:hidden`、`main` 唯一滚动容器；不改 `body/html` overflow。
- 图标是 `components/icons.ts` 里的手绘 stroke path，不用 emoji。
- Element Plus 的 CSS 未全局引入（避免覆盖 CineWarm）；某屏用到时自行 `import 'element-plus/dist/index.css'`，`styles/element.css` 已把 EP 变量映射到 Token。
- `src/mock/seed.json` 是本地演示数据，**不进 Git**；首次拉取或换机器可直接拷贝 `src/mock/seed.example.json` 为 `src/mock/seed.json`。

## 演示工具（DemoTools）

`components/demo/DemoTools.vue` 挂在 `App.vue` 的最外层，登录页也有；它是一块贴着右缘的浮层 `aside`，不是 modal、不是 popover，也不拦截业务点击。

- **收起态**：右缘只有 34px 宽的「演示」竖标签（≤768px 为 44px），默认收起，加载时不自动展开；有演示覆盖时标签上多一个小圆点。
- **展开方式**：鼠标悬停 220ms 展开，移开 400ms 收起（指针可以移进面板，期间不收起）；点击 / 轻触把面板钉住，再点一次或点页面其它地方收起；键盘 `Tab` 到标签后按 `Enter` / `Space` 展开，焦点留在面板内时不收起；`Esc` 收起并把焦点还给标签。触屏不依赖 hover，控件按 44px 触控靶区渲染。
- **面板内容**：当前业务身份 + 切换账号 / 页面状态 normal·loading·empty·error·forbidden / AI 建议六态 success·loading·empty·error·timeout·quota / 演示日期（含「跟随真实今天」）/ 重置演示数据（就地二次确认）/ 折叠的「演示数据说明」。
- **账号切换**沿用 `stores/auth` 的 `switchAccount` 与 `defaultRoute`：切完若当前路由不属于新角色，直接跳默认页。在 `/login` 上**不**建立会话，只派发
  `window.dispatchEvent(new CustomEvent('gf:demo-login-account', { detail: { accountId } }))`，由登录页自己填入账号，仍然要走「登录」。
- **AI 六态**只写 `ui.aiDemoState`（`AiDemoState`），立项填报页（P7）监听它并转成 AiSuggestionPanel 的渲染状态；页面自身的 `aiState` 仍是真实请求的结果。

### 隐藏与恢复

- 面板底部「隐藏」（或 `Alt+Shift+D`）把 `localStorage['gf.demoTools.hidden'] = '1'` 写死，浮层**彻底不渲染**：没有标签、没有占位、截图里也不会出现。
- 恢复三条路，任选其一：
  1. 地址加 `?demo=1`；
  2. `Alt+Shift+D` 切换显示 / 隐藏；
  3. 键盘 `Tab` 到右缘那个不可见的「显示演示工具」按钮（`:focus-visible` 时才现身）按回车。
- `?clean=1` 高于以上全部：它连恢复入口都不渲染，用于干净截图与对外演示。

## 现状

P0–P10 十一屏均为真实实现，路由 meta 里保留屏幕编号、角色与降级级别；构建期自检截图在 `artifacts/`（不入 Git）。
