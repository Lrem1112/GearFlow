# GearFlow 功能测试数据说明书

- **用途**：为功能测试（Issue #43，134 条）提供一份可重复生成、两人拿到完全相同的测试数据集。
- **文件位置**：仓库 `test-data/` 目录（`seed.py` + 本说明书）。
- **生成方式**：`seed.py` 的业务数据都通过真实后端 API 写入（与人工在界面操作等价，走同样的校验与状态机）；只有三处直接写库：账号创建（复制 `manager` 的密码哈希）、档期日期回填（`shift_project_dates`）和 P4-05 的 CAM-0019 签收留证清空（`clear_receive_proof`，公开 API 不能清空留证）。
- **日期约定**：下文所有日期都写作「今天 ± N 天」，脚本执行时按执行当天的 Asia/Shanghai 日期换算。

---

## 1. 怎么用

### 1.1 前置条件

- Docker Desktop 已启动；本机后端用仓库默认的 Compose 方式（`backend/compose.yaml`）运行即可，脚本会自己 `down -v` → `up -d` 重建（不带 `--build`，改了后端代码需先自行重建镜像）。
- `backend/.env` 需设有 `DB_PASSWORD`、`BOOTSTRAP_PASSWORD`，且本机 HTTP 访问需设 **`COOKIE_SECURE=false`**（Compose 默认 `true`；脚本通过 `http://127.0.0.1:8080` 访问，Secure Cookie 不会被客户端保存，登录校验会直接报错提示）。
- 前端 `frontend/.env.local` 为 `VITE_API_MODE=real`（见 `frontend/.env.example` 的说明）。
- 使用 **Python 3** 解释器（`seed.py` 只用标准库，无第三方依赖）。若本机 `python` 命令指向 Python 2，请改用 Python 3 解释器的完整路径运行，例如：

```sh
python seed.py full --yes
```

（Git Bash 下若中文输出乱码，可加 `PYTHONIOENCODING=utf-8` 前缀。）

### 1.2 两种数据集

```sh
# A. 空白基线：3 个账号 + 11 条型号目录，无项目、无设备
python seed.py empty --yes

# B. 完整业务数据：空白基线 + 31 台设备 + 12 个项目（覆盖 P1–P10 各种状态）
python seed.py full --yes
```

- 两种都会先执行 `docker compose down -v`，**清空本机数据库与证据卷**，再启动后端并重新写入，所以必须带 `--yes`。
- 脚本结束时自动校验关键状态（项目状态、明细状态、设备状态、受阻记录、超期、收件箱、总览计数），任一不符会直接报错退出；并打印当前数据集摘要。
- 脚本通过自身位置定位仓库的 `backend/` 目录（`test-data/` 的上一级），无需设置工作目录；将 `test-data/` 整个目录放在仓库根目录下即可。

### 1.3 「同一份数据」的使用约定

- 每次开测前（或测试把数据改乱后），执行 `python seed.py full --yes` 即可回到**完全相同的初始状态**（编号、状态、相对档期一致）。
- 两人各自在本机执行同一条命令 → 得到同一份数据；或者共用一台后端 → 同一时刻只有一份数据。
- 测试过程中所有操作都会修改数据，**不要在测试中途期待两边的状态一致**；需要对齐时重新 seed。
- 前端不需要因重新 seed 而重启（后端重启后浏览器刷新或重新登录即可）。

### 1.4 账号（两种数据集通用）

账号 `sysadmin`、`member1` 由脚本直接写入数据库（复制 `manager` 的 BCrypt 哈希），因此三者密码**都等于 `backend/.env` 的 `BOOTSTRAP_PASSWORD`**：

| 账号 | 显示名 | 全局角色 | 说明 |
| :--- | :--- | :--- | :--- |
| `manager` | 器材管理员 | 设备库管理员 `equipment_manager` | 后端首次启动用 `BOOTSTRAP_PASSWORD` 自动创建 |
| `sysadmin` | 系统管理员 | 系统管理员 `system_admin` | 脚本写库创建（系统无自动创建入口） |
| `member1` | 成员一 | 普通成员 `member` | 脚本写库创建；本数据集 12 个项目的负责人或参与成员 |
| `chen_demo` / `lead_mgr` / `disabled_demo` | — | — | **不预置**，由测试人按 P10 用例现场创建（如 P10-02、P10-03、P10-07） |

> 账号列表初始状态为 3 个启用、0 个停用；`last_login_at`：seed 过程会用 `manager` 与 `member1` 登录，二者显示最近登录时间；`sysadmin` 从未登录。

---

## 2. 设备台账（31 台，7 个类别全覆盖）

所有设备均带：一张基准外观照片（脚本生成的纯色 PNG 占位图，最大 5MB 限制内）、储位、成色、出厂序列号。
下面「用途」列给出主要对应的用例，未列的用例也可能复用。

### 2.1 摄像机 CAM（20 台）

| 编号 | 型号 | 状态 | 配件 | 关键事实 / 主要用途 |
| :--- | :--- | :--- | :--- | :--- |
| CAM-0001 | Sony A7M4 | 可使用 available | 电池 NP-FZ100 ×2、充电器 ×1 | 来自 PRJ-0009「春季宣传片」（已完成），有完整借还/验收履历（完好验收）→ P5-01/02/07、P2-08；也可供 P7-07 勾选 |
| CAM-0002 | Sony A7M4 | 待维修 under_repair | 电池 NP-FZ100 ×1 | 来自 PRJ-0009，异常验收：损坏等级 minor、描述「机身顶部磕碰凹陷」、责任结论「指定责任人 = member1」、带特写照 → P5-04 追加资料修订、P5-07、P7-08 不可用设备、P5-06/P2-13 维修完成 |
| CAM-0003 | Sony FX3 | 已弃用 retired | — | 非损坏性淘汰（原因：设备老化…）→ P7-08、P2-15 状态结果示例 |
| CAM-0004 | Sony FX3 | 可使用 available | — | 新入库、**无任何履历** → P5-03 空履历；自由可用设备，可用于 P7-06 搜索 |
| CAM-0005 | Sony A7M4 | 可使用 available | — | PRJ-0001 明细 1：待核查（未核查）→ P3-02/03、P3-04 |
| CAM-0006 | Sony FX3 | 可使用 available | — | PRJ-0001 明细 2：已核查通过 → P3-02 取消核查 |
| CAM-0007 | Sony A7M4 | 可使用 available | — | PRJ-0001 明细 3 的**原实例**（已被调配到 CAM-0008） |
| CAM-0008 | Sony A7M4 | 可使用 available | — | PRJ-0001 明细 3 的**当前实例**（调配自 CAM-0007，待负责人确认）→ P3-08、P6-10、P8-01/02 |
| CAM-0009 | Sony A7M4 | 可使用 available | — | PRJ-0002 明细 1：已核查通过 → 可直接批准（P3-06）后用于 P9 出库 |
| CAM-0010 | Sony FX3 | 待验收 awaiting_inspection | — | PRJ-0008 待验收 1：可做完好验收 → P4-06、P4-10 |
| CAM-0011 | Sony A7M4 | 使用中 in_use | — | PRJ-0006：已出库、使用中 → P9-08 已出库列表、P9-09/10 应急换机**故障机**、P4-01/P6-11 可发起归还申报 |
| CAM-0012 | Sony A7M4 | 可使用 available | — | 与 CAM-0011 **同型号（SPU）且无任何占用/预约**，是 P9-09/10 应急换机的标准备用机（其他 A7M4 可能因待审批或已预约而冲突） |
| CAM-0013 | Sony A7M4 | 使用中 in_use | — | PRJ-0006：已出库、**已申请归还待签收** → P9-08 归还状态「已申请归还」、P4-04 待收到设备、P6-17 |
| CAM-0014 | Sony A7M4 | 使用中 in_use | — | PRJ-0007：已出库且**超期未还**（计划结束日 = 昨天）→ P1-02/06「超期未还」卡片与抽屉 |
| CAM-0015 | Canon R5 | 可使用 available | — | PRJ-0005：已批准待出库（预订 今天~+3）→ P9-01~06 待出库明细；P7-08 档期冲突示例 |
| CAM-0016 | Sony A7M4 | 待验收 awaiting_inspection | 电池 NP-FZ100 ×2、充电器 ×1 | PRJ-0008 待验收 2：带配件，适合做**损坏验收**（P4-07/P4-08，责任人选 member1）→ 验收后变待维修 |
| CAM-0017 | Sony A7M4 | 待验收 awaiting_inspection | 电池 NP-FZ100 ×1、存储卡 ×1 | PRJ-0008 待验收 3：带配件，适合做**配件缺失登记**（P4-09） |
| CAM-0018 | Sony A7M4 | 可使用 available | — | PRJ-0011 唯一明细：未核查（待审批）；PRJ-0011 负责人 = manager，member1 为参与成员 → P3-09 BR-10 回避用例、P6-18「我参与」 |
| CAM-0019 | Canon R5 | 待验收 awaiting_inspection | — | PRJ-0008 待验收 4：签收记录**已清除地点与照片**（「已签收但未补录留证」）→ P4-05 补录总体留证 |
| CAM-0020 | Sony A7M4 | 待维修 under_repair | — | PRJ-0012 的预订设备（档期 今天+4 ~ 今天+6，已批准、状态 valid）。库内损坏登记后产生 **open 受阻记录**（原因「盘库发现机内卡槽异常，登记待维修」）→ P5-05 受阻未来预约复核放行、P5-06 维修完成 |

### 2.2 其余类别（11 台）

| 编号 | 型号 | 状态 | 关键事实 / 主要用途 |
| :--- | :--- | :--- | :--- |
| LEN-0001 | Sony 24-70mm F2.8 GM | 可使用 available | PRJ-0001 明细 4 的**原实例**（已被调配到 LEN-0002） |
| LEN-0002 | Sony 24-70mm F2.8 GM | 可使用 available | PRJ-0001 明细 4 的**当前实例**（调配自 LEN-0001，待负责人确认）→ P8-03 拒绝调配用 |
| LEN-0003 | Sony 70-200mm F2.8 GM | 可使用 available | 来自 PRJ-0010「社团招新宣传片」（已归档），完好验收，有借还履历 |
| LGT-0001 | Aputure 300D | 可使用 available | PRJ-0003 唯一明细：已核查通过 → P3-07 **驳回本批**用 |
| LGT-0002 | Nanlux 300B | 可使用 available | PRJ-0005 待出库明细（预订 今天~+3） |
| AUD-0001 | Rode 无线领夹麦克风 | 可使用 available | PRJ-0004「短片作业」唯一明细：明细状态 rejected（项目已驳回，驳回理由「档期冲突，请调整设备清单后重提」）→ P6-05/08 |
| SUP-0001 | Sachtler 碳纤维三脚架 | 可使用 available | PRJ-0002 明细 2：已核查通过 |
| SUP-0002 | Sachtler 碳纤维三脚架 | 可使用 available | 自由可用设备（品类树/搜索用） |
| BAT-0001 | Sony NP-FZ100 电池 | 可使用 available | 自由可用设备（耗材类，品类树用） |
| BAT-0002 | Sony NP-FZ100 电池 | 可使用 available | 自由可用设备 |
| DAT-0001 | SanDisk 128GB SDXC 存储卡 | 可使用 available | PRJ-0005 待出库明细（预订 今天~+3） |

> 设备状态分布：可使用 21、使用中 3、待验收 4、待维修 2、已弃用 1（合计 31）。

---

## 3. 项目数据（12 个）

全部由 `member1` 担任设备负责人（PRJ-0011 除外：`manager` 负责，`member1` 为参与成员）。项目编号 `PRJ-0001`–`PRJ-0012` 与名称一一对应、每次 seed 固定不变。

### 3.1 项目总览

| 项目编号 | 名称 | 状态 | 负责人 | 档期 | 申请 REQ | 主要用途 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| PRJ-0001 | 毕业季宣传片 | 待审批 pending_approval | member1 | 今天 ~ +3 | REQ-0001 · pending_approval · v4 | P3-01~05/08/11、P6-03~07/10、P7-14、P8-01/02/03（**多重阻断**：未核查 + 2 条待确认调配） |
| PRJ-0002 | 校庆晚会记录 | 待审批 pending_approval | member1 | 今天 ~ +2 | REQ-0002 · pending_approval · v2 | P3-06 **可直接批准**的批次；批准后用于 P9 出库（P9-01/02） |
| PRJ-0003 | 快闪活动记录 | 待审批 pending_approval | member1 | 今天+1 ~ +3 | REQ-0003 · pending_approval · v2 | P3-07 **驳回本批**用 |
| PRJ-0004 | 短片作业 | 已驳回 rejected | member1 | 今天 ~ +3 | REQ-0004 · rejected · v3，驳回理由「档期冲突，请调整设备清单后重提」 | P6-05 查看驳回原因、P6-08 修改后重提 |
| PRJ-0005 | 纪录片外拍 | 活跃 active | member1 | 今天 ~ +3 | REQ-0005 · approved | **已批准待出库 3 件**（CAM-0015、LGT-0002、DAT-0001）→ P9-01~06、P1-02/04「今日待出库」 |
| PRJ-0006 | 品牌广告拍摄 | 活跃 active | member1 | 昨天 ~ +2 | REQ-0006 · in_progress | 已出库 2 件：CAM-0011 使用中、CAM-0013 **已申请归还** → P9-08~10、P4-01~04、P6-11~13/17、P1-02/05（待验收/签收入口） |
| PRJ-0007 | 延时摄影 | 活跃 active | member1 | 今天-4 ~ 昨天 | REQ-0007 · in_progress | 已出库 1 件 CAM-0014 且**超期未还** → P1-02/06「超期未还」 |
| PRJ-0008 | 校园MV拍摄 | 活跃 active | member1 | 今天 ~ +2 | REQ-0008 · in_progress | **待验收 4 件**（CAM-0010/0016/0017/0019）→ P4-05~10、P6-14/15、P1-02/05 |
| PRJ-0009 | 春季宣传片 | 已完成 completed | member1 | 今天 ~ +2 | REQ-0009 · completed | 全部已验收（CAM-0001 完好、CAM-0002 损坏并已产生定损记录）→ P4-15 归档成功、P6-14/16 前置、P5-01/02/04/07 |
| PRJ-0010 | 社团招新宣传片 | 已归档 archived | member1 | 今天 ~ +2 | REQ-0010 · completed | 已归档项目 → P6-16 归档后只读、P6-18「已归档」 |
| PRJ-0011 | 内部培训短片 | 待审批 pending_approval | **manager**（member1 参与） | 今天 ~ +3 | REQ-0011 · pending_approval · v2 | P3-09 **BR-10 审批人回避**（manager 打开提示橙色警示；需先用 P10-03 创建 `lead_mgr` 才能核查/批准）；P6-18「我参与」 |
| PRJ-0012 | 下月宣传片 | 活跃 active | member1 | 今天+4 ~ +6 | REQ-0012 · approved | CAM-0020 已批准待出库（未来档期）但登记库内损坏 → **1 条 open 受阻记录**；P5-05 复核放行、P5-06、member1 收件箱「预约受阻待协调」 |

### 3.2 申请明细状态（按项目）

| 项目 | 设备（当前实例） | 明细状态 | 核查结果 | 负责人确认 | 说明 |
| :--- | :--- | :--- | :--- | :--- | :--- |
| PRJ-0001 | CAM-0005 | pending_review | **未核查** | not_applicable | 未核查行，P3-02/03 用 |
| PRJ-0001 | CAM-0006 | pending_review | **已通过** | not_applicable | P3-02 取消核查用 |
| PRJ-0001 | CAM-0008（原 CAM-0007） | awaiting_confirmation | 未核查 | **pending** | 调配待确认：P8-01/02 接受 |
| PRJ-0001 | LEN-0002（原 LEN-0001） | awaiting_confirmation | 未核查 | **pending** | 调配待确认：P8-03 拒绝 |
| PRJ-0002 | CAM-0009 / SUP-0001 | pending_review | 已通过 | not_applicable | 可直接批准 |
| PRJ-0003 | LGT-0001 | pending_review | 已通过 | not_applicable | 可直接批准/驳回 |
| PRJ-0004 | AUD-0001 | rejected | 已通过 | not_applicable | 整批已驳回 |
| PRJ-0005 | CAM-0015 / LGT-0002 / DAT-0001 | ready_for_checkout | 已通过 | not_applicable | 待出库预约 valid |
| PRJ-0006 | CAM-0011 | checked_out | 已通过 | not_applicable | 使用中 |
| PRJ-0006 | CAM-0013 | checked_out | 已通过 | not_applicable | 已提交归还申报（RET，待签收），`is_early = true` |
| PRJ-0007 | CAM-0014 | checked_out | 已通过 | not_applicable | 计划结束日 = 昨天（超期） |
| PRJ-0008 | CAM-0010 / CAM-0016 / CAM-0017 / CAM-0019 | awaiting_inspection | 已通过 | not_applicable | 已签收待验收；CAM-0019 签收记录无地点无照片 |
| PRJ-0009 | CAM-0001 | inspected | 已通过 | not_applicable | 完好验收 |
| PRJ-0009 | CAM-0002 | inspected | 已通过 | not_applicable | 异常验收（损坏 minor，责任人 member1，1 张特写） |
| PRJ-0010 | LEN-0003 | inspected | 已通过 | not_applicable | 完好验收 |
| PRJ-0011 | CAM-0018 | pending_review | 未核查 | not_applicable | 负责人 manager |
| PRJ-0012 | CAM-0020 | ready_for_checkout | 已通过 | not_applicable | 预约 valid（今天+4~+6），设备待维修受阻 |

### 3.3 初始待办与收件箱

**manager 总览（/admin/dashboard）初始值**（脚本已校验）：

- 待审批申请：**4 个项目**（PRJ-0001、PRJ-0002、PRJ-0003、PRJ-0011）
- 今日待出库：**1 个项目 / 3 件**（PRJ-0005：CAM-0015、LGT-0002、DAT-0001）
- 待验收：**1 个项目 / 4 件**（PRJ-0008）
- 超期未还：**1 个项目 / 1 件**（PRJ-0007 CAM-0014）
- 未解决受阻记录：1 条（CAM-0020，PRJ-0012）

**member1 收件箱（右上角铃铛）初始 3 条**：

1. `change_confirmation` · PRJ-0001 · CAM-0008 调配待确认（接受用例 P8-02）
2. `change_confirmation` · PRJ-0001 · LEN-0002 调配待确认（拒绝用例 P8-03）
3. `reservation_disrupted` · PRJ-0012 · CAM-0020 预约受阻待协调

---

## 4. 数据集与测试用例的对应关系

### 4.1 必须使用「空白基线」（`seed.py empty --yes`）的用例

这些用例的前置是「无项目 / 无设备 / 无待确认」，「完整业务数据」下前置不成立：

| 用例 | 原因 |
| :--- | :--- |
| P1-01 初始空状态 | 需要尚无项目与申请 |
| P2-02 初始空状态 | 需要尚无任何设备 |
| P6-01 初始空态 | 需要 member1 尚无项目 |
| P8-04 无待确认空态 | 需要 member1 收件箱无待确认事项（full 下有 2 条调配确认 + 1 条预约受阻） |
| P3-12 空状态 | 第一半「没有指定项目」需空基线；**第二半「项目还没有批次」两种数据集都没有现成项目**（新建项目会自动生成草稿批次），可在测试记录中注明无法构造或跳过 |
| P0-01 ~ P0-07 | 空基线、full 都可测；P0-08 需先按 P10 创建并停用 `disabled_demo` |

### 4.2 在「完整业务数据」下执行时的特别注意

- **P2-03 起的资产用例**（P2-03 ~ P2-16）用例文本里默认用 `CAM-0001`、`SN-0001` 等编号做「新增设备」——full 数据集里 `CAM-0001`~`CAM-0020` 已存在，直接照抄会命中「编号重复」。请在 **empty 基线**下做 P2 用例，或改用未被占用的编号（如 `CAM-9001`）。
- **P10-02/P10-03/P10-04** 依赖 `chen_demo` / `lead_mgr` 尚不存在——两种数据集都满足（只预置 manager、sysadmin、member1 三个账号）。
- **P0-08、P3-09** 依赖先用 P10 用例创建 `disabled_demo`（并停用）、`lead_mgr`。
- **P3-09** 用 PRJ-0011（负责人 manager）：manager 打开 `/admin/review?project=PRJ-0011` 显示回避提示且按钮禁用；`lead_mgr`（P10-03 创建）登录后可核查、批准。
- **P3-06 / P9-01/02**：PRJ-0002 已全部核查通过 → 直接批准；之后与 PRJ-0005（已批准待出库）一起用于 P9 交接台用例。
- **P6-09 / P7-15 追加申请**：需要「项目活跃且无待审批申请」，可用 PRJ-0005、PRJ-0006、PRJ-0007、PRJ-0008 中任一个（都是 active 且没有 pending_approval 申请）。
- **P6-14 标记拍摄完毕 / P6-15 未归还禁止**：未归还禁止用 PRJ-0005/0006/0007/0008；标记拍摄完毕需等 PRJ-0008 的 4 件待验收全部验收完成后再做（此时项目 active、全部已验收）。
- **P4-14 归档门禁未满足**：在 PRJ-0008（尚有未验收设备）点「完成验收并归档」。
- **P4-15 归档成功**：用 PRJ-0009（已完成 completed，全部已验收）→ 归档后它变为 archived，可同时验证 P6-16。
- **P4-05 补录总体留证**：进入 PRJ-0008 的归还验收页，只有选中 CAM-0019 时才会看到「归还总体留证未补录」提示（页面按当前选中行的签收记录判断；其他三件签收记录带留证，不显示该提示）。
- **P4-12 / P6-13 遗失确认**：先在 P4 对 PRJ-0006/PRJ-0008 某设备「登记遗失」，再到 member1 收件箱处理。
- **P5-05 复核放行**：CAM-0020 的履历页有 open 受阻记录（PRJ-0012，今天+4 ~ +6）；先做「维修完成」（P5-06），再点「复核放行原预约」，状态应变为已恢复。
- **P5-04 追加资料修订**：CAM-0002 在 PRJ-0009 中已有损坏验收记录。
- **P8-01/02/03**：member1 在收件箱对 CAM-0008 接受、对 LEN-0002 拒绝；处理完成后收件箱还剩 PRJ-0012 的「预约受阻待协调」条目不消失，属于正常数据状态（非调配确认）。
- **P9-09 应急换机**：故障机用 PRJ-0006 的 CAM-0011（使用中），备用机选 CAM-0012（同型号 A7M4、无占用无冲突）；备用机出库后设备状态随之变化属正常。
- **P7-06 设备搜索筛选**：31 台设备覆盖 7 个类别（CAM 20、LEN 3、LGT 2、AUD 1、SUP 2、BAT 2、DAT 1）；搜索 `A7M4`、`CAM`、`zzz` 等均可用。
- **P7-07 勾选 CAM-0001**：full 下 CAM-0001 可用且在 PRJ-0009 已释放预约，可直接勾选。
- **P7-08 不可用/冲突设备**：不可用——CAM-0002/0020（待维修）、CAM-0003（已弃用）；档期冲突——PRJ-0005 的 CAM-0015/LGT-0002/DAT-0001（valid 预约 今天~+3），以及 PRJ-0001 待审批明细中的 CAM-0005/CAM-0006/CAM-0008/LEN-0002（未批准但已占用档期，同样算冲突）；新建项目选 今天~+3 档期尝试勾选即可看到。

### 4.3 全局交互补充

- **全局交互-10 停后端**：Issue 文本写的是 `COMPOSE_PROJECT_NAME=gearflow docker compose stop app`，但 `backend/.env` 里 `COMPOSE_PROJECT_NAME=gfaccept`；直接在本机 `backend` 目录执行 `docker compose stop app` / `docker compose start app` 即可，不要带 `gearflow` 前缀（会找不到容器）。
- **全局交互-01/02/06/08**：直接按账号登录验证，不依赖数据集。
- **全局交互-05/07**：注意 seed 会重启后端、清空会话，正在登录的页面会变成未登录，重新登录即可。

---

## 5. 数据集未覆盖 / 已知限制

- **照片是占位图**：所有留证照片是脚本生成的 320×240 纯色 PNG（不同用途颜色不同：基准蓝、交接绿、损坏红、验收黄），不是真实器材照片。
- **没有「有项目但没有任何批次」的数据**（后端新建项目即自动生成草稿批次）；P3-12 的「当前项目还没有批次」和 P9-11 后半的「无待出库明细项目」可用 PRJ-0002（待审批、无待出库明细）等替代观察，前者需在记录中注明。
- **所有日期相对执行日生成**：同一天内两人 seed 得到完全相同的日期；不同天执行只有日期整体平移，编号、状态、相对关系不变。
- **seed 过程产生的项目/申请/明细/交接/验收等业务编号由后端序号生成**，本说明书中固定的 `PRJ-0001`–`PRJ-0012`、`REQ-0001`–`REQ-0012`、`LINE-0001`–`LINE-0023` 每次重灌后保持不变，且 `PRJ`/`REQ`/`LINE` 编号已由脚本断言校验（交接、验收等其余编号未逐一断言）。
- **P10 创建的新账号在重新 seed 后会被清空**（属于重置的预期行为）；未预置 `chen_demo` / `lead_mgr` / `disabled_demo`。
- 账号/环境口径以本文为准：三个预置账号（`manager` / `sysadmin` / `member1`）密码均为 `backend/.env` 的 `BOOTSTRAP_PASSWORD`，端口与启动方式沿用 `backend/README.md` 的本地 Compose 约定，`backend/.env` 需设 `COOKIE_SECURE=false`；前端必须处于 `VITE_API_MODE=real`。
