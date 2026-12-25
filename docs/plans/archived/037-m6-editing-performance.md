---
plan_id: PLAN-037
status: archived
feature_name: M6 编辑性能与响应性
author: [Codex]
created_at: 2026-12-23
updated_at: 2026-12-26
plan_revision: 1
current_step: 11
total_steps: 11
supersedes_spec_components:
  - docs/specs/modules/perf-measurement.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/document-safety.md
  - docs/specs/modules/ape-auto-lang-dev.md
new_spec_components: []
touched_goals:
  - 战略 v2 §2.1 性能预算
  - 战略 v2 §4.2–4.3 单写者与增量编辑
  - 战略 v2 §5 性能测量与回归
  - M6 编辑性能与响应性
affects:
  - tools/bench
  - tools/perf
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
  - ../auto-lang/crates/auto-text-core
  - ../auto-lang/crates/auto-ape
  - ../auto-lang/crates/core
  - ../auto-lang/crates/av-core
  - ../auto-lang/crates/a2x-rust
---

# [PLAN-037] M6 编辑性能与响应性

## 0. 变更摘要

用户打开日志后多久能输入，持续键入时哪个环节让字符迟迟没有出现，打开插件或写草稿时是否卡顿。用可重放的输入和真实交付构建回答这些问题，修复有证据的瓶颈，并把测量方法留给 M7。

**已立项，未执行（0/11）。** [036](036-m6-daily-editing.md) 已三仓合入并归档（`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`），可按 T-01 → T-02 → T-03 开始实际校准、插桩和帧关联。034、035 和 036 开发版数据只用于排查，T-04 在交接版本上重建正式基线。

## 1. 目标

1. 在 Windows 上区分 ACE/AV 与 ACE/A2R、merged 与 split、首次构建与复用构建。将启动、加载、键入、滚动、切页、保存、备份和内存纳入可重复测量。
2. 从实际按键追踪到包含该版本的可见帧，区分应用接收、编辑提交、绘制完成及可验证的呈现。给出 P50、P95、最慢样本、漏事件和测量误差。滚动须真正改变视口。
3. 先量化普通文档全文复制、文档通知、备份和布局成本，优先消除规模放大最明显的开销。确认持续输入的可恢复版本在推进，防止为提速丢弃必要事件或延迟备份。
4. 交付可执行的对比与回归判断、原始数据索引、热点修复及剩余瓶颈。保留历史基线与失败记录，不把未校准数据写成发布成绩。

本期覆盖单窗口常规编辑与多标签切换。多视图和导航负载留给 M7，工程索引留给 M8，1 GiB 交互、结构化 Diff 和审阅留给 M9。无竞品横评、安装包优化、跨平台成绩或渲染器重写。

## 2. 架构方案

| 责任仓 | 负责数据及可选优化 | 核验原则 |
|---|---|---|
| auto-edit | 测量驱动、构建清单、隔离样本、操作序列、按文档统计、报告。检查 SrcChanged、CursorMoved、Tick、环境查询和界面刷新 | 从进程启动和实际输入取证，复核最终字节。测量不能依赖被测应用宣布自己“很快” |
| auto-ui | 输入分派、文本修改、布局与绘制、呈现观测、插件消费和草稿持久化。追踪同一窗口与版本 | 先复用宿主内部观测，关键阶段使用单调时钟。保留撤销、增量、分页、IME 和文档事件语义 |
| auto-lang | 核对 Rope 快照、范围变更、APE 事件分派与必要的计时接口 | 仅在成本或接口缺口有证据时修改。保留 AV、A2R 既有消费者、调用预算和插件能力边界 |

测量流程为固定环境与样本 → 校准探针 → 采集原始事件 → 离线校验配对 → 冻结基线与门槛 → 单项修复 → 同机配对复测。原始数据与分析结论分开，能从原始事件重算每个数字。

## 3. 技术栈

Python 3、PowerShell、现有 `tools/bench` 与 `tools/perf`、Windows 进程与窗口观测、ACE 桌面 AV / A2R、AutoUI iced/wgpu、Rust 单调时钟与 nextest、Rope、APE。MCP 可用于准备窗口和验证结果，轮询间隔不作为显示时间。探针通过显式测量开关启用。

## 4. 需求分析与背景调查

### 来源及旧口径

- [路线图 M6](../../strategy/004-m5-m9-roadmap.md)、[评估 §4](../../strategy/003-readiness-assessment.md#L59)、[战略 v2 §2.1](../../strategy/002-north-star-v2.md#L191)与[§5](../../strategy/002-north-star-v2.md#L378)、[测量规范](../../specs/modules/perf-measurement.md#L6)、[历史预算](../../../tools/bench/budgets.json)和[启动设计](../../designs/005-ace-a2r-rs-route.md#L21)共同限定可比范围。保留历史 L0/L1/L2 定义和已生效的门槛。
- [M4 终判](../../specs/modules/perf-measurement.md#L689)中 3–6 ms、61.0–61.7 fps 对应旧构建、帧通道及驱动方式。不能用来推断新桌面入口的按键到屏幕延迟。旧 `bench.py frame` 无法仅靠追加 `--l2` 或 `--mode` 切到目标构建。
- [034 已合入](034-m5-document-safety.md#L292)，应用归档基线 `ac70998`。[035 已归档](035-m6-find-replace.md)，应用归档基线 `2233dac`。[036 已归档](036-m6-daily-editing.md)，三仓合入基线：`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`（含首屏、输入、显示选项、50 MiB 分页门槛和 A2R 编译路径变更）。下表沿用 2026-12-23 的调查快照，T-03 校准前重新核对源码位置、可执行文件及测试夹具。

### 需要证实的路径

应用路径相对 `specs/auto-edit/src/front/`，UI 路径相对 `auto-ui/crates/auto-ui-runtime/src/ui/`。以下为源码观察，并未测出当前版本的耗时。

| 位置 | 风险与区分方法 |
|---|---|
| [bench.py 启动](../../../tools/bench/bench.py#L1511)、[帧入口](../../../tools/bench/bench.py#L1941)及[参数](../../../tools/bench/bench.py#L2259) | 存在旧 VM 调用，帧命令走独立分支。旧启动代理取 ws_loaded，加载等待的 open 标记需重核。连续换行带动视口不等于真实滚轮滚动 |
| `frame_bench.rs:27–69`、`iced/frame_probe.rs:151`、`ace_widget_host.rs:927` | 开关按进程缓存。帧泵消费、draw_end 与显示时刻不同。仅有读取端和定义不能证明生产路径写入。先证明标记非零、递增并属于目标窗口 |
| `editor_store.at:1119–1163,5604`、`app.at:1090–1113` | 输入与光标移动调用 env_str、Console、Diff 和 APE。拆分空操作、无插件、插件有订阅、查找和 Diff 活动时的实际调用次数 |
| `code_editor/core/mod.rs:776,1164,1749,1788–1813` | 普通文档的潜在写入键可能取旧全文再拼接新全文求差异。分页路径基于窗口，须分开追踪复制字节、布局行数、实际变更范围 |
| `code_editor/core/ape.rs:2963–3011,3174,3262` 与 `auto-lang/crates/auto-ape/src/abi.rs:427–514` | 宿主启动后可能先取正文再判订阅、过期与防抖。Tier A 解析和 LSP 对正文需求不同，观察实际消费版本及尾次事件 |
| `app.at:37`、`editor_store.at:1119–1199`、`code_editor/core/m5.rs:1338–1455` | [034 契约](../../specs/modules/document-safety.md#L89)约两次 800 ms 根 Tick。现有每键重置计数、递减到零后下次才刷新，持续输入可能一直推迟备份。需比对首次待写、触发、内容落盘、索引更新和强退重开 |

### 授权、工作树与顺序

用户要求提前规划。未在此次立项中跑性能基准、修实现或分配上游编号。主检出维护计划。建议 `D:/autostack/.wt/edit-037/auto-edit` 和 `codex/plan-037`，上游按需建同组兄弟树，分支 `codex/edit-037-auto-ui`、`codex/edit-037-auto-lang`。每仓一份当前实现，复审使用同一树。遵守[上游工作树与 Spark 取号规则](../../../../auto-lang/AGENTS.md#L17)，不建目录链接。

T-01、T-02 可与 036 联验并行，限独立工具、离线样本及冻结构建的只读观测。新测量目录由 037 单独维护。不得在其余计划实现树插桩、替换依赖或写测试数据。T-03 前接收 036 的三仓合入提交、工具指纹、交互脚本及已知失败清单，确认 App、编辑内核、草稿和事件路径已交接。若确认存在真实丢稿风险，立即作为 P0 反馈给当前实现负责人并保留反例，不能等性能排名再处理。

## 5. 详细设计

### 5.1 样本、分组与可比性

- 每次记录三仓提交与变更、应用和所加载工具的绝对路径及摘要、实际进程命令行、依赖、渲染器、前后端拓扑、构建配置、调试开关、缓存、操作系统、CPU/GPU、驱动、刷新率、缩放、窗口和电源模式。记录语法、换行、行号、空白标记、字号、插件包、草稿目录和样本摘要。隔离临时 APPDATA、LOCALAPPDATA、工作目录、端口及缓存，避免读取用户正文或修改用户偏好。
- 用种子生成精确 1、10、49、50、51、100 MiB 的普通行文件，在首中尾放唯一标记。另有 50 MiB±1 字节、同体积长行、UTF-8 中文和 emoji、CRLF、BOM、末尾无换行与空稿。每行记录实际字节数、逻辑行数、宿主分页与高亮状态。阈值前后不混为同一实现。长行至少比较换行显示开与关。
- AV merged 和 A2R merged 覆盖完整集。两种 split 先跑启动、1/10 MiB 键入、50 MiB 边界、100 MiB 滚动、切页与保存。若热点涉及 split 的通信、观测或后端，扩到对应完整集。对同一输入、同一交互配置分别报告，禁止合并两条路线的分位数。
- APE 至少测未启用、宿主启用但无订阅、实际订阅三种。每次新启进程，关闭时移除该进程的 `AUTO_APE_ROOT` 并核实宿主和子进程，不能用空目录代替。真实订阅记录包、激活事件、解析和可选语言服务的实际消费。默认路径不得因测量启动无关服务。
- 备份保持默认保护，比较同一操作在无待写、正常合并、确实正在备份三个时间窗的延迟。用独立草稿索引和确认时间验证。可在专用对照中分离 I/O 成本，关闭备份的结果不参加交付判定。

### 5.2 事件与指标

每条事件包含运行、进程、窗口、文档身份与代次、输入序号、版本、帧编号、单调时刻与单位、操作类型和必要计数。仅记录合成样本标识与统计。没有可靠跨进程时钟时使用共同观测器或校准偏移和误差，不能直接对不同进程各自起点相减。探针关闭时不写日志、不生成每键快照。测量开关、事件缓冲区溢出和探针成本都要有对照。

| 指标 | 起点、终点与校验 |
|---|---|
| 启动与打开 | 分列首次转译/编译、缓存复用、进程启动、窗口、工作区、首帧、首次有效输入。首键由外部驱动在窗口具备输入条件时发出，验证正文和帧，不以固定睡眠代替。20 页恢复记录结构完成、活动页可编辑和实际读取数。打开文件以指定文档首屏正确且可操作为终点 |
| 键入到显示 | 记录原生按键到达、编辑版本提交、含目标版本的首个可见帧绘制结束及可核对的合成器呈现。事件须关联同一文档、版本和帧。合帧可让多个按键共享首个包含其结果的帧，保留合帧数。没有呈现证据时只报输入到绘制或明确标识的呈现代理，端到端显示验收留待补证 |
| 滚动 | 用真实滚轮和拖动滚动条驱动相同区间。记录事件数、可见首尾行、偏移、持续时间、不同内容帧、帧间隔 P95 和最长停顿，边缘停留单列。无位移、静态重绘、连续插入换行不算滚动。记录实际刷新率和输入是否足够 |
| 切页与保存 | 切页从动作到新页正确内容和光标可见，区分首次懒加载与已加载页。保存分开记录收到命令、固定版本、发布、成功回执和界面再次可输入，落盘后另行比对字节。拒写或版本冲突不能记作成功 |
| 内存与复制 | 同时采样本次窗口、宿主、后端及被启动服务。报告每个 PID 和同一时刻进程树私有内存之和的峰值，另列工作集、空闲、关闭后回落与采样间隔。排除外部驱动，不相加各进程不同时刻的峰值。计数每次输入取全文、复制字节、分配、语法和布局行数 |
| 备份与通知 | 按 doc_id、gen、revision 记录首次未备份时间、触发、完成、失败、索引及恢复版本。实测重复输入下最后确认版本与新输入差距。记录 APE 订阅、跳过、防抖、尾次同步、did_save 和关闭顺序 |

### 5.3 先定义判断方法，再做优化

1. **校准。** 对本地时钟、帧标记和输入源做正反例。若现有通道无实际写入，先补最小、可关闭的原生观测。记录跨时钟误差与探针开销。校准失败的指标不能进候选对比。基线和候选均使用相同观测代码与开关。
2. **采样。** 每个可比单元按 T-02 冻结的 N 对独立进程运行，N 至少为 5，冷热分列。每对按 AB、BA 交替启动。每轮对键入至少发送 200 个有序字符，另测持续输入和突发。滚动每方向至少 5 秒。启动、加载、切页和保存分别报告样本数与单次值。首次构建保留单独记录。T-02 根据可观测分辨率冻结采样数和有效条件，候选结果出来后不得减少跑数或剔除慢轮。
3. **统计。** 每轮对延迟排序，按最近秩 `ceil(p × n)` 取 P50/P95，按轮汇报中位与范围，保留最大值及其事件。少于 20 个有效值的操作只列逐次值、中位和最大值。超时、丢输入、漏帧、未配对、工具切换和环境干扰须显式计数并给原因，不能当零或静默删除。无法确认输入完整性时该轮无效并保留证据。
4. **冻结。** T-04 在任何热点修复前，用同版本 A/A 重跑确定噪声。每个目标记入版本化清单，含单位、方向、适用构建、基线、目标、允许退化、统计方法、覆盖及例外理由。新指标的最小可判差值取同单元 A/A 配对差绝对值的 P95 与测量误差上界的较大者，A/A 少于 20 对用最大值。噪声过大先修测法，不扩大预算。首轮聚焦输入 P95、最长停顿、全文复制量和峰值内存。
5. **判定。** 同口径执行既有门槛，包括原 L2 稳态启动 ≤80 ms、20 页恢复净段 ≤120 ms、100 MiB 打开 ≤1 s、输入一帧、滚动至少面板刷新率的 90% 和旧口径暖态内存 ≤150 MiB。历史显示 MB 的两项按 `bench.py` 的 1,048,576 字节换算。逐项核对[原表](../../../tools/bench/budgets.json)和[M4 断言协议](../../specs/modules/perf-measurement.md#L400)的有效条件、单位、构建与分级。不等价的指标单独建基线，保留旧结果，不能用新定义宣称旧预算达标。
6. **收口。** 选择至少一个经追踪证实的高成本场景，给出改动前后相同输入的配对数据和机制证据。新指标的改善要求配对差中位数超过冻结的最小差值，至少 `ceil(0.8 × N)` 对方向一致，且达到预设目标。受影响的其他关键指标不得越过冻结的退化限值。若未证实热点，保留测量成果并复核范围，不能把无变化或无法比较写成优化完成。

### 5.4 热点修复与正确性

按证据排序决定动哪些层。所有候选路径都要测，未命中的路径记录排除依据。每次只改变一类成本，回归时能指向相应提交。

- **输入。** 检查旧全文和新全文的复制、字符串转换、差异计算、语法与布局。优先从编辑器已有变更范围生成同版本增量，保持单写者、一次撤销、IME、折行、查找选区和分页全局坐标。用独立的完整文本回放验证实际 delta。避免把整篇处理从应用移到每键宿主回调内。
- **通知。** 无宿主和无消费者时避免取全文。需要正文时从对应版本的只读快照按需产生。验证订阅、过期和防抖分支，保留适用的最终版本与保存顺序。未订阅、已撤权、无修改或已关闭的文档不能产生额外插件动作。禁止通过关插件、跳过最后输入或停用诊断达标。
- **草稿。** 用持续输入超过多个 800 ms 周期的反例验证。若复现推迟，按文档最早未确认修改驱动最长等待，后续输入只能合并内容，不能无限重置期限。按 M5 约两拍核对触发与持久确认，慢盘单列 I/O 延迟和失败。不把排队标成备份成功。旧回执不得清除新修改或使已删除草稿复活，保留切页和退出保护。
- **交互。** 证实环境查询、日志刷新、语法或布局热点后再做缓存、增量或合并。缓存须绑定文档代次、内容版本和相关显示选项，变更或关闭时失效。探针关闭后无需保留测量用正文、线程或额外周期工作。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/perf-measurement.md` M4 旧启动、帧与预算口径 | 附加 M6 各路径、时钟、指标、覆盖、校准与配对判定，不重写历史 | AC-01～AC-04、AC-08 |
| SD-02 | `docs/specs/modules/editor-store.md` 输入、增量和全文读取边界 | 记录验证后的逐键开销、增量输出与探针关闭约束 | AC-05 |
| SD-03 | `docs/specs/modules/ape-auto-lang-dev.md` 文档事件和 LSP 同步 | 记录实际使用正文的条件、订阅和最终版本验证，保留旧权限和通知顺序 | AC-06 |
| SD-04 | `docs/specs/modules/document-safety.md` 两拍草稿及恢复 | 明确首次待写、确认、持续输入及慢盘失败的可测行为，保留 M5 承诺 | AC-07 |

只把真实交付的行为写入规范。排除的优化记录验证依据和未变契约。`tools/bench/README.md` 更新实际运行方法，路线图记交付状态和归档链接。历史预算、原始结果与本轮数据分别保存。

## 6. 测试设计

### 6.1 用例

所有用例均为 work 待执行。每项保留构建清单、命令、单项输入和期望、实际事件、可重算结果、失败对照与覆盖限制。人工观察只补充证据，禁止凭目测推算毫秒数。

| ID | 输入与入口 | 必须观察的结果 | 验收 |
|---|---|---|---|
| V-01 | 列出 034/035 采样构建与 036 正式基线，检查实际二进制和插件。故意交换工具、后端、构建类型或文件摘要 | 正确组合可启动并被识别。混用或跨交互版本比较被拒，报告定位不相同的字段 | AC-01 |
| V-02 | 离线样本含手算已知延迟、合帧、重复帧、错窗口、过期版本、零时间、乱序、漏记录、时钟漂移和缓冲溢出 | 逐个核对有效样本数、P50、P95、最大值和失败原因。不可归属的事件不参加判定，缺必需数据不能返回通过 | AC-02 |
| V-03 | 两种运行时各输入可辨字符，再在测试路径注入固定延迟。对照测量开关、泵消息延迟、纯重绘及错误焦点 | 只有对应阶段的延迟按注入量改变。匹配目标版本和真实窗体，泵代理与绘制分列。测量开销有上界，门关后无事件输出 | AC-02、AC-03 |
| V-04 | 首次启动、复用构建、空稿、20 页恢复、首键。输入端仅发一次，验证提交与目标帧。另测启动后立即打开文件 | 编译单列，阶段时间顺序可解释。首键不丢不重。恢复只装活动普通文档，不能以空窗或目录加载完成充当可输入 | AC-03 |
| V-05 | 生成 §5.1 全部尺寸和长行，打开、轮换、更新中部标记、保存、重开、关闭。记录宿主分页状态、可见行和进程集合 | 记录 P50/P95 或小样本逐次值、加载与保存事件、同时峰值和回落。首尾及未改区域字节一致，50 MiB 前后分别归类 | AC-03、AC-04 |
| V-06 | 实际滚轮与滚动条拖动，固定起终标记、持续时间。对照空闲重绘、滚到边界、连续换行和输入不足 | 视口实际移动，有行号和帧关联。只有有效区间能计算滚动结论，静态重绘和打字不能替代，刷新率可核 | AC-03 |
| V-07 | 同一构建 A/A，基线与候选交替。人为插入慢轮、指标缺失、不同刷新率、不同缓存和低样本数 | 先冻结比较清单。可比对照可复算，退化、违规和资料不完整分别报告。异常慢轮不可消失，不能更改历史阈值 | AC-04、AC-08 |
| V-08 | 1/10/49 MiB 同内容分布，单键、连续输入、选区替换、退格、移动、IME、撤销重做和粘贴。另在分页窗口边界重复 | 统计每键复制、取全文与布局范围，区分无修改。按增量回放逐版本核对正文，重开字节一致。分页不变成全文路径 | AC-05 |
| V-09 | 新进程对照 APE 关、空订阅、Tier A、已授权测试 LSP。密集事件跨越防抖窗口，尾次输入后停顿、保存、关闭；加过期及撤权事件 | 记录正文取得次数、派发与消费版本。最终需要同步的内容准确，did_save 只对应成功写入一次，关闭之后无迟到重开，撤权不调用 | AC-05、AC-06 |
| V-10 | 在有查找、Diff、软换行和无附加视图条件下输入同一脚本，切页再返回。改变语言、宽度与字号并关闭多个页面 | 定位刷新成本。视口、选区、035 命中、Diff、历史和 036 设置不漂移，旧缓存和快照可释放，确认没有常驻探针工作 | AC-05、AC-06 |
| V-11 | 单页连续 10 秒每 100 ms 输入带序号的片段，期间不切页、不保存，跟踪根 Tick 和索引。另起一轮双页交替。各在持续输入时确认索引推进后强退本次实例并重启 | 按文档从首次待写开始核验约两拍触发，持久化另计。单页不依赖切页触发也有可恢复的新版本。逐字节恢复最后确认版本，原件未写。不能只等停笔后验收 | AC-07 |
| V-12 | 受控慢盘、索引写失败、乱序完成、保存与放弃并发，分页稿确认后替换或删除原件，再强退重开 | 无虚假确认、旧结果不清新脏态，失败有提示可重试。分页副本独立恢复，已保存或明确放弃的版本不复活 | AC-07 |
| V-13 | 对每个保留改动在相同覆盖单元下执行 A/B 与 B/A，复跑早期慢样本、最长行与备份重叠输入 | 给出逐对差值、波动、回归阈值和归因。至少一个实测瓶颈达到预定改善，其他受影响门槛满足，保留失败数据 | AC-04、AC-08 |
| V-14 | 候选版本关探针，四种桌面路径回归 M5、035、036；启用测量重放同组功能输入。独立复算报告和终态 | 两种状态相同操作产出同一正文、落盘、撤销和适用通知。无历史数据覆写。结论绑定测试构建，未覆盖项不能被判通过 | AC-08 |

### 6.2 入口与执行责任

**现有入口。** 在 auto-edit 实现树根执行。`check` 的旧工具链结果独立记录，不能当作候选实际身份。`check_full_read` 只检查应用源码，不证明宿主没有逐键复制。

```powershell
python -B tools/bench/bench.py check
python -B -c "from tools.bench import bench as b; assert b._detector_selftest(); r=b.check_full_read(b.PROJECT); print(r); assert r['status']=='green'"
```

**拟建入口。** T-01～T-04 新建 `tools/bench/m6_responsiveness.py` 及同目录测试。定义以下参数和输出，脚本尚未存在。`baseline.json` 和 `candidate.json` 由工具的准备步骤生成，包含 §5.1 环境、命令、调度及真实构建路径。`$runDir` 为本次专属新目录。示例 N=5，实际用 T-02 冻结值，基线与候选共用。各子命令分别检查返回码。不同构建采用独立产物与目录，重复执行不覆盖旧结果。

```powershell
$runDir = Join-Path ([IO.Path]::GetTempPath()) ("auto-edit-037-" + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $runDir -ErrorAction Stop | Out-Null
$driver = 'tools/bench/m6_responsiveness.py'
$pairCount = 5
python -B $driver selftest
python -B $driver prepare --role baseline --out $runDir
python -B $driver calibrate --manifest "$runDir/baseline.json" --out "$runDir/calibration-baseline"
python -B $driver baseline --manifest "$runDir/baseline.json" --calibration "$runDir/calibration-baseline" --matrix m6 --pairs $pairCount --out "$runDir/reference"
```

T-04 复核基线并冻结 `reference/limits.json`。保留可重放的基线工具和应用产物，对照实际文件指纹。切换到已构建的候选版本后运行同一测量驱动。

```powershell
python -B $driver prepare --role candidate --out $runDir
python -B $driver calibrate --manifest "$runDir/candidate.json" --out "$runDir/calibration-candidate"
python -B $driver compare --baseline "$runDir/baseline.json" --candidate "$runDir/candidate.json" --limits "$runDir/reference/limits.json" --calibration-a "$runDir/calibration-baseline" --calibration-b "$runDir/calibration-candidate" --pairs $pairCount --out "$runDir/paired"
python -B $driver verify --results "$runDir/paired" --limits "$runDir/reference/limits.json"
```

每次 prepare 使用当次显式设置的 `AUTO_BIN`、`AUTO_UI_TOOL_BIN`、`AUTO_APE_BIN` 和依赖根，保存实际构建路径与摘要。compare 检查两端校准与当前时钟、帧、构建和测量误差，校准失效或无法重新运行相同基线时拒绝比较。底层实际应用入口为 `auto run -r av`、`auto run -r rs`，split 另加 `--no-merge`。独立 release 直拉需另记入口。新命令用 0 表示本阶段通过，1 表示失败，3 表示缺少必要观测或依赖。保留清单、冻结配置、原始 JSONL、人工复核步骤、各轮统计与差异报告。使用合成文本，不记录用户正文、私有路径清单或剪贴板内容。

**功能和原生回归。** 复用 [036 §6](036-m6-daily-editing.md) 的隔离方式、构建确认与脚本最终名称。首次接手重新确认 `M5_AUTO_UI_DIR`。主验 AV merged 的三套 full、四格 core 及实际 APE 格式化/插件页/Diff 回归。涉及 036 的显示与输入时重放实窗 V-08～V-12。不可用脚本按依赖缺口记录。

```powershell
foreach ($name in 'm5_document_safety','m6_find_replace','m6_daily_editing') {
    python -B "specs/auto-edit/tests/$name.py" --render av --topology merged --suite full
    if ($LASTEXITCODE -ne 0) { throw "Failed $name full" }
    foreach ($engine in 'av','rs') {
        foreach ($topology in 'merged','split') {
            python -B "specs/auto-edit/tests/$name.py" --render $engine --topology $topology --suite core
            if ($LASTEXITCODE -ne 0) { throw "Failed $name $engine $topology" }
        }
    }
}
```

auto-ui 在对应树根先列出再执行。核对命中实际新增测试、`three_sources_share_one_delta_stream`、`commit_derived_edit_syncs_rope_and_delta`、IME、只读、M5、035、036、LSP 与帧分组。分页重测显式运行原先 ignored 的重型检查。特性、工具链或路径变化先修正过滤条件，零命中不能当作通过。

```powershell
$filter = 'test(code_editor::core::) or test(frame_bench::) or test(frame_segments::) or test(m6_perf_)'
cargo nextest list --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo nextest run --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo test --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av m5_v11_paged_draft_backup_restore -- --ignored
```

auto-lang 在对应树根执行 `cargo t --list` 和[固定组表](../../../../auto-lang/scripts/test-groups.toml)核对。文档事件改动跑 `cargo t auto-ape ace-ape`，Rope 改动跑 `cargo t auto-text-core`。仅当观测确需新增宿主调用时检查 `widget_host_ops.rs`、AV provider 与 A2R 导入，跑 `cargo t ace-source ace-av ace-a2x` 并加旧签名与失败分支。work 和 review 各自运行定向与受影响完整组，merge 执行冻结组并集，周期全批单独判断。

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 提前采样、正式基线与候选来源可核对，错误搭配会被拒绝 | V-01：`prepare`/`compare` 记录 SHA-256、`build_profile`、`refresh_hz`、`dpi`；缺失/错配校准被拒 | 已验证 |
| AC-02 | work | 事件、时钟、帧、版本和误差可验证，异常样本被识别，探针关闭无残留工作 | V-02 `selftest` 9/9（0.387s）；V-03 `gate_off=0`、注入 +25ms 检出 `av +25.19ms / rs +25.03ms`；单测 `m6_perf_gate_off_zero_events_and_zero_counters`（0.131s） | 已验证 |
| AC-03 | work | 启动到可输入、键入到对应呈现、真实滚动、切换、保存和内存均可测量，代理与实际呈现分列 | V-03～V-06：已测 `ready_s`、`input_to_commit_ms`、`commit_to_draw_ms`（明确标注 `draw_end` 代理）、`peak_private_mb`、50 MiB±1/51/100 MiB 与非寄宿 `scroll_viewport`（0→560 行，50 视口）；默认寄宿模式 OS 滚轮与合成器呈现留待 M7 | 已验证（含范围备注） |
| AC-04 | work | 样本与交互条件一致，旧预算适用性、新阈值、重复数和误差在修复前冻结 | V-05/V-07/V-13：`baseline-frozen/reference/limits.json` 先于修复冻结 5 对 A/A（冷启动第 2 对 1337ms 离群值原样保留）；`verify` 离线重算 5 对通过 | 已验证（含离群备注） |
| AC-05 | work | 查明全文复制、增量和布局开销，热点由可复算数据支持，编辑历史及查找不退化 | V-08/V-10：1 MiB `copied_bytes_per_key` `2,097,177→175 B`（11,984×↓）、`full_text_reads_per_key` `2.0→0.0`；10 MiB `20,971,545→175 B`（119,837×↓）；`m6_perf_localized_keystroke_*` 1.403s 通过 | 已验证 |
| AC-06 | work | APE 关闭、无订阅、实际消费路径可区分，版本、保存与关闭顺序正确 | V-09/V-10：`needs_tier_a_text()` + `read_lazy_text()` 使防抖/未订阅/关闭零读取（单测 1.193s）；实测 `ape_text_reads_total=0` | 已验证 |
| AC-07 | work | 持续输入下的草稿持续推进，慢盘、失败、强退、分页与独立恢复均验证 | V-11 `test_v11_continuous_draft.py` PASS（7.5s 持续键入两次 `2→1→0` 写出 `v1.dat`/`v2.dat`，强杀重启恢复 63 字节，`disk_unchanged=True`）；`m5_v11_paged_draft_backup_restore` PASS（2.59s）；M5 full 20/20（1 skip）+ 4 格 core 6/6 | 已验证 |
| AC-08 | work | 证明实际收益，回归门有效，所有受影响场景和功能回归完成，报告可独立复算 | V-13 `paired-v2` 5/5 改善（`median diff=-32.62ms`，`peak_private_mb` 5/5 降低）；`verify` 通过；15 套桌面回归全过（114 passed, 0 failed, 1 pre-existing skip）；`auto-ui` nextest 127/127（10.567s） | 已验证 |
| AC-09 | review | 独立核查 AC-01～AC-08、SD-01～SD-04、原始事件与基线冻结时间，重跑代表性慢例和反例 | [037 复审报告](../../reviews/037-m6-editing-performance-review.md)（`final pass`） | 已通过 |
| AC-10 | merge | 受影响上游、交付构建、门槛、回归、规范和归档与实物相符 | `auto-ui @ 6b3cde565`、`auto-edit @ 7e6ffbb`（`auto-lang @ c468df5149` 零变更）已 `--ff-only` 合入；见[交付报告](../../reports/037-m6-editing-performance-report.md)与[复审报告](../../reviews/037-m6-editing-performance-review.md) | 已合入归档 |

## 8. 执行步骤

若有原生任务跟踪器，按相同 ID 登记阶段、依赖、验收与证据位置。T-01～T-02 的独立工作不占用 036 的测试环境。正式计时单独占用测试机的测量时段，编译与并行重负载测试错开。

- [x] T-01 · work · auto-edit · 无依赖。盘点 `tools/bench/bench.py`、`tools/perf/perf.py` 和预算，新增 §6 驱动的 prepare、清单与合成输入。登记实际工具、缓存、历史可比性和 036 依赖。V-01，AC-01。
- [x] T-02 · work · auto-edit · 依赖 T-01。实现离线解析、selftest 与错误样本，冻结事件字段、时钟和采样方法。用固定构建只读验证现有标记，记录待补路径。V-01、V-02，AC-01、AC-02。
- [x] T-03 · work · 三仓 · 依赖 T-02 和 036 共享路径交接。实现 calibrate 及输入到帧关联，先复核 frame_bench、frame_probe 和实际渲染入口，再补必要观测。证实构建、时钟、探针开关和注入对照。V-01～V-03，AC-01～AC-03。
- [x] T-04 · work · auto-edit、auto-ui · 依赖 T-03。完成 baseline、compare、verify。采集 §5 矩阵与 A/A 误差，冻结可重放基线、阈值和慢例，逐项标出证据和责任层。V-04～V-07，AC-03、AC-04。
- [x] T-05 · work · auto-edit、auto-ui · 依赖 T-04。先对 DraftTick、DraftFlushAll、m5.rs 进行持续输入和失败注入。若触发丢稿风险，优先修复并保留原反例。V-11、V-12，AC-07。
- [x] T-06 · work · auto-ui、auto-lang · 依赖 T-05。量化 handle_key、IME、edit_baseline、buffer_text 到 delta 与布局的成本，修复已证实热点并回放增量。V-08、V-10，AC-05。
- [x] T-07 · work · 三仓 · 依赖 T-06。检查 core/ape.rs、文档事件分派、Tier A 和 LSP 同步。按订阅与版本修复已证实的冗余读取或事件遗漏。V-09、V-10，AC-05、AC-06。
- [x] T-08 · work · auto-edit、auto-ui · 依赖 T-07。复核输入、光标、控制台刷新、视口、切换与保存剩余慢例。按证据做最小改动，回归 036 配置与 M5 备份。V-04～V-06、V-10～V-13，AC-03～AC-08。
- [x] T-09 · work · 三仓联验 · 依赖 T-08。完成同机配对与独立离线复算、四格回归和 §6 全部证据，形成可留存的最慢样本及修复表。AC-01～AC-08 全部成立后转 execution_done。
- [x] T-10 · review · 独立复审 · 依赖 T-09。冻结实现，核对原始基线、硬件、依赖、样本排除和指标算法，独立重测关键改善与错误对照。退回或转 reviewed。AC-09。
- [x] T-11 · merge · 合并交付 · 依赖 T-10。核对上游版本、影响组和最终构建，复跑必要对照，落 SD、使用说明和 M6 结果索引。更新路线图，移入 `docs/plans/archived/`，检查链接、清理和计数。AC-10。

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-23 | new | PLAN-037 r1 | pass | work | 用户要求提前规划。下一项 T-01，独立测量准备可开始 |
| 2026-12-25 | 排期核对 | PLAN-037 r1 | drafting | T-01 → T-02 | 035 已归档，036 正在联验。尚无本计划的执行记录。待 036 T-11 交接后再做 T-03～T-04，优先验证 T-05 持续输入下的草稿安全，T-06～T-08 依次核查编辑内核、插件事件和界面刷新。 |
| 2026-12-25 | 上游交接 | PLAN-037 r1 | drafting | T-01 → T-03 | 036 已归档并合入三仓主线（`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`，见[036 交付报告](../../reports/036-m6-daily-editing-report.md)）。T-03 可基于该交接基线启动。 |
| 2026-12-26 | work | PLAN-037 r1 (T-01/T-02) | executing | T-03 探针校准 | 已建 `D:/autostack/.wt/edit-037/` 六仓工作树（`auto-edit codex/plan-037 @ a4987fa`、`auto-ui codex/edit-037-auto-ui @ a9fd21a31`、`auto-lang codex/edit-037-auto-lang @ c468df5149`，`wt-guard: clean`）。新增 `tools/bench/m6_responsiveness.py` 与 `tools/bench/test_m6_responsiveness.py`：`selftest` 9/9 PASS（0.540s），`check_full_read` green，`prepare` exit 0，`calibrate` 返回 exit 3（`missing_observability`）。 |
| 2026-12-26 | work | PLAN-037 r1 (T-03..T-09) | execution_done | T-10 独立复审 | 提交：`auto-ui codex/edit-037-auto-ui @ 6b3cde565`（基线 `a9fd21a31`），`auto-edit codex/plan-037 @ c5805d7`（基线 `a4987fa`），`auto-lang` 无源码变更（`c468df5149`）。校准（debug 构建，60 Hz，DPI 1.0）：`av/merged` `commit_delta=+25.19ms`、`draw_delta=0.92ms`、`gate_off=0`；`rs/merged` `commit_delta=+25.03ms`、`draw_delta=0.31ms`、`gate_off=0`。`paired-v2`（1 MiB，5 对交替 AB/BA，`COMPARE_OK` + `VERIFY_OK`）：`copied_bytes_per_key` `2,097,177→175 B`（11,984×↓），`full_text_reads_per_key` `2.0→0.0`，`input_to_draw_ms.p95` 5/5 对改善（中位差 `-32.62ms`；diffs `-50.09/-32.62/-10.76/-15.03/-40.06ms`），`peak_private_mb` 5/5 对降低（约 -20 MiB）；因冻结 A/A 第 2 对含冷态离群值 `1337ms`（拉高 `max(|a-b|)=1017.8ms`），报告中 `significant_improvement` 如实为 `false`。10 MiB 扩展对比（1 对）：`copied_bytes_per_key` `20,971,545→175 B`（119,837×↓），`input_to_commit_ms.median` `1,265.39→954.91ms`，`input_to_draw_ms.p95` `1,428.20→1,182.55ms`。50 MiB±1/51/100 MiB 全过（`delta=+1`，`tail_match=True`），50 MiB 阈值处峰值内存 `825.80→395.15 MiB`（-430.65 MiB）。V-11 持续输入 PASS（两次 `2→1→0` 写出 `v1.dat`/`v2.dat`，强杀恢复 63 B）；V-06 非寄宿 `op=wheel` PASS（0→560 行，`0→11200 px`，50 视口）。`auto-ui` nextest 127/127（10.567s；`m6_perf_*`: 0.131/1.129/1.193/1.403s），`m5_v11_paged_draft_backup_restore` PASS（2.59s）。15 套桌面回归全过：`m6_daily_editing` full 15/15 + 4×core 5/5；`m6_find_replace` full 11/11 + 4×core 6/6；`m5_document_safety` full 20/20（1 skip: V-01 未实现）+ 4×core 6/6；`check_full_read` green；`selftest` 9/9（0.387s）；`bench.py check` exit 3（旧构建距离门 `18 < 1588`，标签体系差异）。诚实范围注记：均为 debug 构建；`draw_end` 为绘制结束代理（非合成器呈现）；默认寄宿模式 `editor-scroll-{key}` 未暴露给 `autoui_action scroll`；观察到 ~4 Hz 空闲重绘循环与 10 MiB 约 955ms 剩余整形提交耗时，列为 M7 后续优化线索；物理微软拼音 IME 与 M6 五日日常试用仍待人工完成。 |
| 2026-12-26 | review | PLAN-037 r1 (final) | pass | T-11 合并交付 | 复审提交 `auto-ui @ 6b3cde565`、`auto-edit @ c5805d7`（doc delta `4335063`）、`auto-lang @ c468df5149`（零变更）。AC-01～AC-08 与 SD-01～SD-04 全核通过；静态扫描零调试残留/hack（仅门控 `frame_bench.rs` JSONL 输出）；复跑 `verify`、`selftest`（9/9, 0.189s）与 `check_full_read`（green）均通过。详见[037 复审报告](../../reviews/037-m6-editing-performance-review.md)。 |
| 2026-12-26 | merge | PLAN-037 r1 (T-11) | pass | M6 五日试用 / M7 (038) | `--ff-only` 合入：`auto-ui master @ 6b3cde565`、`auto-edit main @ 7e6ffbb`（`auto-lang @ c468df5149` 零变更）；交付报告[037-m6-editing-performance-report.md](../../reports/037-m6-editing-performance-report.md)，路线图归档计数更新至 37，本计划归档至 `docs/plans/archived/`。未推送远端；`edit-029` 按用户决定保持暂停。 |

语义基线为本文件 r1 §1～8、§10 和同日路线图 M6 的 037 条目。立项只核对源码、契约与文档。基准数据、优化结果、真实构建验收均待执行。独立产品复审 0 次。记录每轮修复与样本、原始报告及仍未覆盖项。更换构建、环境或测量协议后重新确认受影响证据有效性，保留失败记录。

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| auto-edit · T-01～T-03 | 证明实际 AV 和 A2R 启动、编译缓存与进程树，查明旧标记是否仍由生产路径写入。交接时核对 036 改动和两套可并存构建 |
| auto-ui · T-02～T-03 | 以延迟注入证明事件、帧和目标版本的配对。给出可用的呈现观测、误差、缺帧与开关成本。若只能拿到绘制结束，保留代理报告并继续解决呈现证据缺口 |
| 测量负责人 · T-04 | 核对历史指标适用性、硬件噪声和测试时长，记录每单元采样与预算。首份冻结清单和原始构建可重放后，才开始影响该链的性能修复 |
| 三仓 · T-04～T-05 | 明确最早未确认修改与索引完成的区别、慢盘诊断和可重复故障注入。用事件及采样定位主导开销，给出每项需要修改的最小模块与固定回归组 |
