---
plan_id: PLAN-034
status: archived
feature_name: M5 文件与文档可靠性
author: [Codex]
created_at: 2026-12-21
updated_at: 2026-12-23
plan_revision: 1
current_step: 12
total_steps: 12
supersedes_spec_components:
  - docs/specs/01-architecture.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/back-api.md
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/diff-view.md
  - docs/specs/modules/ape-auto-lang-dev.md
new_spec_components:
  - docs/specs/modules/document-safety.md
touched_goals:
  - 战略 v2 §1.2 即席记录与安全感
  - 战略 v2 §2.2 UTF-8 字节保真、会话恢复与多标签
  - 战略 v2 §4.2–4.3 单写者及统一文档写入
  - M5 文件与文档可靠性
affects:
  - specs/auto-edit/pac.at
  - specs/auto-edit/src/front
  - specs/auto-edit/src/back
  - specs/auto-edit/tests
  - tools/bench/bench.py
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
  - ../auto-lang/crates/auto-text-core
  - ../auto-lang/crates/core
  - ../auto-lang/crates/av-core
---

# [PLAN-034] M5 文件与文档可靠性

## 0. 变更摘要

先拦住四条已复现的数据损坏路径，再打通文件选择、草稿恢复和真实输入。首个可以验收的结果很具体：恢复 A、B，关闭 A，保存 B，B 仍是原来 17 字节。完成 M5 时，用户应能解释每一份修改保存在哪、哪些没有保存、失败后如何继续。

本计划由 auto-edit 牵头，列出 auto-ui 和 auto-lang 的配套交付及联合验收。当前为立项稿，修复、验收、合入均未执行。

## 1. 目标

1. 消除[评估 F-01～F-05](../../strategy/003-readiness-assessment.md) 的清空、前缀污染、覆盖外部修改、拒写退出丢稿及文件选择失效。
2. 同一窗口的同一文件只有一个可写文档。激活、切换、异步返回和缓存淘汰都不能换掉未保存正文。新建、打开、另存、单页关闭、保存并退出使用一致的判断。
3. 通过独立的本地恢复副本保护已命名与未命名草稿。保证普通文件与分页文件的基本读写安全，验证中文输入、撤销及插件对同一份文档的修改。
4. 以 Windows ACE/AV merged 为主验路径，守住 AV 和 ACE/A2R 的 merged、split 四种已有桌面组合。自动化检查最终文件与下次实际读取结果。

**范围外**包括 M6 的查找定位 F-06、全面快捷键改版，M7 的性能优化、M8 的项目和新语言服务入口、M9 的逐块审阅，以及新编码、多人协作和跨文件原子提交。现有 LSP 格式化只修可能改错正文的路径。Vue 不新增运行时能力，其他系统不据 Windows 结果签收。

## 2. 架构方案

| 责任仓 | 持有与执行 | 交给下一层的结果 |
|---|---|---|
| auto-edit | 文档与标签的对应关系、用户意图、对话框、冲突决策、关闭队列、会话索引和恢复提示 | 向宿主提交绑定文档身份、内容版本、目标及预期磁盘状态的操作。只消费同一请求的结果 |
| auto-ui | 可编辑正文、撤销历史、输入法、编辑器实例与视图的寿命、文件选择器、受检宿主与流式保存适配 | 固定保存的正文版本及编码策略。返回实际写入版本、新磁盘基线或可区分的失败原因 |
| auto-lang | 字节级文本、分页源保护、同目录临时文件及条件替换、受检操作目录和分派 | 维护字节与标量语义、现有调用兼容性，保证 AV 与 A2R 使用同一结果协议 |

一次保存从应用冻结请求开始，宿主查找同会话的文档并取得一致快照，文本层检查源和目标、写入临时文件并替换，应用最后更新对应标签、会话和通知。只在视图切换时卸载视图。标签关闭且最后一个操作结束后释放文档。正文不长期镜像到 `tabs[i].src`，split 后端不持有窗口的编辑器注册表。

## 3. 技术栈

AutoLang `.at`、ACE/AV 与 ACE/A2R、AutoUI 原生编辑器和官方 FileDialog、Rust `auto-text-core`、现有 APE 文档事件、Python 桌面 MCP、Rust 单元测试和 nextest。前端不新增裸 `File.*`、`fs.*` 或 `Env.get`。文件系统操作走受检宿主或既有后端边界。保留公开 `write_text`、旧 `code_editor_save` 和 Rope API 的调用兼容性。

## 4. 需求分析与背景调查

### 来源与基线

- 主路线为[路线图 M5](../../strategy/004-m5-m9-roadmap.md)，依据[评估 §2–3](../../strategy/003-readiness-assessment.md)、[战略 v2 §1.2、§2.2、§4.2–4.3](../../strategy/002-north-star-v2.md)和[轻量扩展设计 §1](../../designs/003-ape-lightweight-ide-extensions.md)。[A2R 设计 §3–5](../../designs/005-ace-a2r-rs-route.md)描述早期阻塞，当前桌面兼容范围依照[已交付四组合](../../../../auto-lang/docs/specs/ace-migration/m2-autoui.md#L1584)及[历史复审 AC-03](../../../../auto-lang/docs/reviews/1324-m2-windows-app-acceptance-review.md#L86)。
- 主检出 `D:/autostack/auto-edit`，`main@16fed8dfe28982948ed910a2b2e8fd73cdbf5d8e`。立项核对 `auto-ui@9263a5d1f`、`auto-lang@054cf37e62`、`auto-man@f990b4c96`。评估时的语言仓 `42967c626f` 与立项时检查的文本、LSP、标量文件无差异。上述是源码定位，不能代替 work 的实际二进制身份。
- [EditorStore 契约](../../specs/modules/editor-store.md)要求文件页零全文镜像，恢复 N 个普通文件只装活动页，旧会话排除未命名正文。当前 [RemoveAt](../../../specs/auto-edit/src/front/editor_store.at#L981) 绕过懒加载，[RunPendingLoad](../../../specs/auto-edit/src/front/editor_store.at#L1217)混用挂起键和活动路径。[新建](../../../specs/auto-edit/src/front/editor_store.at#L1109)重置原页，[Ctrl+D](../../../specs/auto-edit/src/front/editor_store.at#L3886)保留双页算法。[退出循环](../../../specs/auto-edit/src/front/editor_store.at#L3962)未消费失败。
- [应用](../../../specs/auto-edit/src/front/editor_store.at#L1370)的 BOM 捕获与 [substr](../../../../auto-lang/stdlib/ace/asm/text.at#L200)计数单位冲突。[普通写入](../../../specs/auto-edit/src/back/fsys.at#L66)靠读回判断，[受检文件宿主](../../../../auto-ui/crates/auto-ui-runtime/src/ui/ace_widget_host.rs#L794)写失败仍返回 Unit，读取失败可能为空串。[分页写回](../../../../auto-lang/crates/auto-text-core/src/rope.rs#L1378)仅核对当前树引用的[源长度和修改时间](../../../../auto-lang/crates/auto-text-core/src/rope/file_backing.rs#L423)。源全部被替换或另存到既有目标时，不能据此确认目标安全。
- 上游已登记 [D-984-05、D-984-06](../../../../auto-lang/docs/plans/KNOWN-DEBT-AND-RISKS.md#L7894)。保留 [ACE 的缺省降级行为](../../../../auto-ui/crates/auto-ui-runtime/src/ui/ace_source_prep.rs#L2617)对其他调用方的兼容。应用迁移到可交互选择器后，只能按上游实际关闭条件报告进展。
- 立项时只读执行 `check_full_read` 得到红灯，`editor_store.at:3808` 和 `:4229` 均被归为 `DiffCompute`，实际位于 `WriteFidelity` 与 `LspFormat`。后者确实全文回读。修正检测归属和真实读点，禁止把 `DiffCompute` 整体加白以消除告警。

### 授权、依赖与工作树

用户授权整理战略、为 M5 正式立项并纳入两上游的必要改动。本轮只写 auto-edit 文档。未开始产品实现、分配上游计划号、创建工作树、提交、合并或发布。

本仓无专用分配器。核对 `docs/plans/` 和 `archived/`，两个历史 033 按全名区分，取下一唯一编号 034。暂停的 PLAN-029 与 `.wt/edit-029/auto-edit@d83ebf5` 保持原状。M5 不续做提案 API，不复用其工作树。现有未跟踪文件与其他仓在途改动均不属于本计划。

进入 work 时，计划簿记留在主检出。建议组目录 `D:/autostack/.wt/edit-034/`，应用树 `auto-edit`，分支 `codex/plan-034`。上游按各自主线和规则使用同组兄弟树或既有受控实现树，绑定实际提交和依赖，不复制源文件、不建目录链接。由上游负责的独立计划遵循各仓取号与交付流程，尤其遵守 [auto-lang 的 Spark 取号和工作树约定](../../../../auto-lang/AGENTS.md#L27)。不占用两个上游的 034 号。核对 `pac.at` 的 bps、FileDialog 与 pagination，以及 Cargo 的相邻依赖。一个仓一份实现，复审沿用原树。上游若已有等价实现，复用并重验，记录来源。

## 5. 详细设计

### 5.1 统一激活与文档寿命

- 唯一身份为窗口会话、文档 ID 和代际。路径只是可变属性。对已存在的本地文件按系统文件身份或等价的规范路径去重，处理 Windows 分隔符、大小写规则和长路径前缀。首次另存成功才绑定新路径。另存到已由其他文档打开的目标时拒绝覆盖并提示切换。不同窗口独立持有正文，依靠磁盘冲突检查互相保护。
- `OpenPath`、`TabActivate`、`RemoveAt`、`ActSwitchTab`、文件树、最近文件、外部打开、搜索、Diff 和任务跳转共用激活逻辑。Ctrl+D 保留切换用途，按标签数循环。Ctrl+N 始终创建独立、就绪、无路径的空文档，包括零标签状态。删除原 App 中清空旧 key 的操作。
- 文件依次经历未装载、装载中、已就绪或装载失败。只读、文档种类和修改版本独立记录。装载请求冻结 ID、代际、路径和请求序号，晚到结果只投递到匹配文档。未就绪时禁止修改或覆盖，缺失文件不得伪装成新文件。合法空文档可以保存。插件页不接受文本写入。
- [AutoUI 注册表](../../../../auto-ui/crates/auto-ui-runtime/src/ui/code_editor/core/mod.rs#L2599)需区分活文档和空闲视图缓存。由显式打开与关闭持有、释放正文和历史，保存快照可以临时延长寿命。不得只放大 32 项上限。保持未托管消费者既有 LRU 和[缺键报错语义](../../../../auto-ui/docs/specs/runtime/ace-package-widgets.md#L68)。关闭后释放历史、分页句柄和订阅，迟到输入不能落到复用键。

### 5.2 文件入口与关窗

采用 [FileDialog 事件契约](../../../../auto-ui/docs/specs/ui/file-dialog.md#L39)及[受检包宿主](../../../../auto-ui/crates/auto-ui-runtime/src/ui/ace_package_bridge/file_dialog_io.rs#L31)。`ActOpen`、`DiffOpen` 走 `singleFile`，未命名保存与新增“另存为”走 `saveFile`。将操作目的、原文档身份、比较步骤和关闭意图冻结到请求。校验 accepted 的 files 数组与目标，处理 cancelled、Escape、错误、重复返回及切页。取消第二次比较不改原视图。保留外部 open_with 和现有可控测试旁路，正式交互验收清除旁路。

单页关闭和退出共用保存、放弃、取消流程。按文档 ID 逐一处理，未命名稿先选路径。失败、冲突、取消、保存期间又有修改均阻止相应关闭，聚焦未完成文档。先前成功文件不回滚也不重复通知。全部待处理文档已成功或用户明确放弃，且会话状态已经安全处理，才允许退出。窗口 X、菜单和快捷键遵循同一规则。

### 5.3 受检保存与字节保真

以下为拟议契约，具体符号由 T-02 核定。优先复用已存在的能力。确有缺口时，添加带版本的受检操作，以小型请求和结果传递文档标识、预期版本、目标路径、预期磁盘状态、输出元数据与请求号。保持 [AV 调用预算](../../../../auto-lang/crates/av-core/src/widget_host.rs#L18)，不经字符串接口搬运整份正文。核对 [操作目录](../../../../auto-lang/crates/core/src/source/widget_host_ops.rs)、AV 分派、[A2R 共享桥](../../../../auto-ui/crates/auto-ui-runtime/src/ui/ace_a2r_guest/widget.rs#L50)及 [UiWidgetHostProvider](../../../../auto-ui/crates/auto-ui-runtime/src/ui/ace_widget_host.rs#L427)。缺能力、未知键、陈旧版本和协议错误均要明确失败，禁止退回旧裸写。

1. **取基线。** 装载成功时保存与所读字节一致的文件身份和版本。原路径保存核对打开或上次成功后的版本。另存要区分“预期不存在”与“明确确认覆盖的那一版”，FileDialog 的 accepted 只有路径。覆盖确认必须绑定确认前取得的目标版本。若选择器未提供该版本，应用展示明确目标并对冻结版本再次请求确认。确认后若再变化需重问。分页源与目标分别检查。源已变且快照无法自足时停止写出，保留可恢复编辑，提示用户，禁止拼接新旧两版。
2. **决定输出。** 每文档只记 BOM 布尔值，识别一个 U+FEFF 对应三个 UTF-8 字节。由宿主依据文档元数据在字节流开头恢复一次，正文第二个 U+FEFF 必须保留。遵守[分页 Rope 字节契约](../../../../auto-lang/docs/specs/auto-lang/ui/design/paged-rope.md#L41)。不改全局 substr、旧裸写和 Rope 的字节含义。应用从 52,428,800 字节起启用大文件保护。当前宿主在严格大于该值时才启用分页，恰好等于阈值也必须走有保护的写入。未改动文件逐字节一致。除非用户明确转换行尾或增删换行，保留原单一行尾、末尾换行状态和未改区域。混合行尾无法保持时须显式确认转换或安全停止，不能依据前 64 KiB 样本静默全局改写。非法 UTF-8 拦截保存。
3. **发布。** 在目标同目录独占创建唯一临时文件，按块写完并同步，替换前复核目标和分页源。预期不存在时禁止覆盖竞态新建文件。存在目标用同卷原子替换，尊重 Windows 只读和共享限制。冲突给出取消、另存、比较或确认重载的安全路径。区分发布前失败、已发布、发布结果不确定，后者先核验再重试。清理本操作的临时文件，清理失败报告位置。原子替换本身不提供跨进程版本比较，T-02 要说明系统能保证的并发边界。
4. **确认。** 结果要能区分成功、拒绝、冲突、取消、I/O 错误和待核验。只有成功才更新路径、磁盘版本和保存点，刷新分页来源以支持再次保存。保存期间若继续编辑，旧版本写入成功仍保留新版本的脏标记。按实际文档和已保存版本触发一次 `DiffSaveHook` 与适用的 APE didSave。无关页不重比，失败与取消不发成功通知。不得把活动页内容当成另一页保存结果。

### 5.4 草稿、恢复与输入

旧 `auto-edit-session.json` 保持可读，保留工作区匹配、最近文件、活动位置和普通文件懒装载。增加版本化恢复记录，使用当前用户独立状态目录，按工作区、会话、文档和版本隔离。原文件不作自动备份写入目标。草稿内容先持久化，再原子更新索引，保留上一份可用版本至新记录确认。可复用 [state_file::atomic_write](../../../../auto-lang/crates/auto-host-runtime/src/state_file.rs#L71) 写小型元数据。未保存正文不写日志、不嵌入旧会话 JSON。

普通稿与未命名稿记入可恢复副本，分页稿采用分块备份，或基于持久不可变副本的增量。确认时须已能独立重建，即使之后原件被删除或替换。只记录原路径和校验值不满足要求。不得将全文拉回 VM。编辑后合并触发备份，持续输入也有最长等待时间，切页和退出前处理待写记录。T-02 固定可测时限和失败提示。只承诺恢复最近一次已确认的备份。重启恢复为脏文档，磁盘已变时保留分歧，不能自动覆盖。损坏、缺空间或无 APPDATA 时明确告警，不伪报成功。只清除已成功保存的对应版本或用户明确放弃的版本。防止旧记录在下次启动复活。

核对 [IME 事件](../../../../auto-ui/crates/auto-ui-runtime/src/ui/code_editor/iced/widget.rs#L387)和 [编辑内核](../../../../auto-ui/crates/auto-ui-runtime/src/ui/code_editor/core/mod.rs#L1701)。预编辑和取消不改正文，提交替换选区只形成一次可撤销修改，切页不能将文字提交到其他文档。现有 `LspFormat` 使用 [LSP 输出字节区间](../../../../auto-lang/crates/auto-ape/src/lsp.rs#L767)，复用[批量应用](../../../../auto-ui/crates/auto-ui-runtime/src/ui/code_editor/core/ape.rs#L499)的版本、权限和边界检查，普通页单步撤销，拒绝超界、重叠、拆分多字节字符及陈旧回复。现有[开发包](../../../specs/auto-edit/plugins/auto-lang-dev/pac.at#L6)仅有 process.task 和 process.lsp。用户请求的格式化由宿主校验服务权限和请求归属后应用，复用底层编辑验证与撤销分组。插件主动编辑仍需 editor.edit，禁止伪造授权。分页文档不启动全文格式化。

### 规范增量

以下均为拟变更，合入时按复审通过的行为写入，现阶段不提前修改已交付规范。

| ID | 规范路径 | 原行为 → 拟交付行为 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/01-architecture.md`、新增 `docs/specs/modules/document-safety.md` | 分散管理 key 与活动页 → 单一文档身份、版本、持有者与保存结果协议 | AC-02、AC-03、AC-05 |
| SD-02 | `docs/specs/modules/editor-store.md` | 激活与关闭分支分离、全局前缀、仅恢复文件列表 → 统一装载、独立新建、每文档元数据、草稿与退出保护 | AC-02、AC-04、AC-06、AC-07 |
| SD-03 | `docs/specs/modules/back-api.md` | 普通读回与分页裸写并行 → 明确旧接口适用范围、受检保存、版本与提交失败语义 | AC-03、AC-04、AC-05 |
| SD-04 | `docs/specs/modules/actions-dsl.md` | 双标签切换、阻塞选择器 → 多页切换、异步打开和另存、取消、关闭续行 | AC-02、AC-06 |
| SD-05 | `docs/specs/modules/diff-view.md`、`docs/specs/modules/ape-auto-lang-dev.md` | 按当前页通知、标量切片 → 按成功文档通知、按版本与字节应用，保护插件页 | AC-05、AC-08 |

上游交付时分别核对 `auto-ui/docs/specs/runtime/ace-package-widgets.md`、`auto-ui/docs/specs/ui/file-dialog.md`、`auto-lang/docs/specs/auto-lang/ui/design/paged-rope.md` 和 `auto-lang/docs/specs/ace-migration/m2-autoui.md`。由相应仓记录实际接口增量。路线图进度单独在合入时更新 M5 状态及归档链接，保留评估快照和战略 v2。

## 6. 测试设计

**全部修复验收待执行。** T-01 先写复现，T-02 冻结工具链和测试矩阵，后续任务沿用同一组输入。所有损坏、拒写、强制结束和注入失败用例只对本计划进程及临时副本执行。使用隔离 APPDATA、独立端口、专属插件目录，清理前核验归属。旧矩阵的热重载用例 T10 会改 `app.at`，仅在独立测试副本运行并核对前后内容。

### 6.1 用例与观测

| ID | 入口与样例 | 通过必须观察到的结果 | 对应验收 |
|---|---|---|---|
| V-01 | 重放评估 F-01～F-05。A/B 的精确字节见评估 §2。分别用原构建和候选构建复测 | 记录修复前实际失败，逐项保留通过的负控或故障注入，异常退出和超时不能被当成测完 | AC-01 |
| V-02 | 旧会话恢复 A、B。关 A 即存 B，再等装载完存一次。快速切回 A、关闭重开、乱序返回、缺文件、非法 UTF-8。对照原本 0 字节和主动全删 | 启动只装 A，未就绪不触盘，B 装载后仍是原 17 字节，错误页不写盘。真实空文件可保存且重开正确，旧回复不能污染另一页 | AC-02 |
| V-03 | 0、1、3、40 页下新建、切换、重复打开同一路径。第一份文件先修改再轮换 40 份，同名 key 双窗口，关闭后再投递旧事件 | 原稿、撤销历史、状态和光标归属正确，不重复建可写副本。关闭最终所有者后句柄、历史和订阅释放。用原生持有计数或弱引用验证，不靠列表变短。旧消费者 LRU 用例仍通过 | AC-02 |
| V-04 | 有效及缺失 provider、错误 key、错参数、版本过期、超预算请求、写入阶段切页或再输入。取大于 1 MiB 正文 | AV/A2R 真实调用读到同一文档。错误可识别且无副作用，旧回执不清新修改。操作参数有界，旧接口保持原语义 | AC-03 |
| V-05 | 复制 `tests/fixtures/` 的 BOM_UTF8、LF、CRLF、CR、MIXED、INVALID_UTF8。加入仅 BOM、双 U+FEFF、中文和 emoji 起始、无末尾换行、64 KiB 之后混合行尾。A 不编辑、替换、连存两次、两份含 BOM 文件切换和另存。主动增删末尾换行、明确转换行尾 | 由输入与指定编辑独立生成预期字节。无改动完全等值，替换 A 后开头为 BOM + gamma。显式换行修改如实写入，再次打开内容与元数据正确，非法输入始终不覆盖 | AC-04 |
| V-06 | 52,428,800 字节减一、恰好、加一及 100 MiB，含 BOM 与 CRLF。修改头尾、二次保存、另存、修改分页源 | 未改区逐字节相同，BOM 恰好恢复一次，阈值两端行为明确。大文件不经 VM 全文往返。源变更拒写。用真实文件和可观测的宿主读写路径核对 | AC-03、AC-04、AC-05 |
| V-07 | 普通和分页文件外部改写、同长替换、删除、空目标、覆盖确认界面显示后与确认返回后分别变更目标、目标被抢先创建、另存成功后再保存 | 未经再次确认不覆盖其他版本，能取消并保留修改。另存成功后只更新新目标，原文件不受影响。记录平台竞态测试的准确边界 | AC-05 |
| V-08 | 对已有内容注入临时创建、写到一半、同步、替换、清理失败及发布后回执丢失。Windows 只读与占用，解除后重试 | 发布前失败原件字节不变，脏稿仍在。残留可定位且不删他人文件。结果不确定时核验磁盘，不能误报失败后盲写。重试成功重开正确 | AC-05 |
| V-09 | 无旁路，从工具栏、菜单与键盘实际打开中文空格路径、新建首存、另存、确认覆盖、取消、错误重试，比较第二次选择时取消 | 真实选择器可见可操作。取消和失败不改原路径、原件、脏状态或比较视图。成功后路径、最近文件及重启会话一致 | AC-06 |
| V-10 | 脏稿单页关闭、窗口 X、菜单退出。依次含可写 A、拒写 B、未命名 C，分别试保存并退出、取消、重试、显式放弃 | 写 B 失败或取消 C 时进程仍在，B/C 的未保存正文可继续编辑。A 无重复写或通知。成功退出后逐个重开，放弃项无残留恢复提示 | AC-06、AC-08 |
| V-11 | 已命名、未命名与分页稿持续输入，观察备份确认后强制终止本次实例。覆盖索引更新中断、损坏、状态目录不可写、两个工作区。强退后分别改写和删除分页原件 | 连续两次重启验证最后确认版本和来源。即使原件已变或缺失仍可取回完整备份，不自动覆盖或重建用户文件。旧索引可读，损坏可回退或提示，未确认版本不虚报。成功保存或明确放弃后不再恢复旧稿 | AC-07 |
| V-12 | Windows 真实中文 IME 组合、取消、跨选区提交、切页、撤销重做、保存重开。对 `中abcd` 的 [3,4) 及 emoji 混排执行格式化，加入陈旧、重叠、非法范围、服务被撤权和插件无 editor.edit 时主动写入 | 预编辑不污染正文，提交可一次撤销。合法字节编辑替换 a，非法或未授权整批不改变内容或历史。记录实际输入法及实窗证据，合成输入不能单独签收 | AC-08 |
| V-13 | 非活动页保存，文件和缓冲区 Diff、CSV 插件页、APE 监听、取消及失败重试 | 成功的文档 ID、路径与版本匹配，适用钩子各一次，无关比较不刷新。失败和取消零通知，插件页无法写成空文本 | AC-05、AC-08 |
| V-14 | Windows AV、A2R 各 merged、split，以同一应用提交启动，实测打开、编辑、保存、重开、拒写重试，检查进程回收 | 记录四格真实路由、调用消费者、磁盘字节、重开值与退出结果。任一承诺组合失败或实际未运行须留缺口 | AC-09 |
| V-15 | 修正全文读取检查器的 handler 边界，加入字符串与注释含花括号、越权全文读和合法显式操作样例 | 违规样例确实判红，合法样例不误报。实际应用扫描无未登记读点，不扩大白名单掩盖现有问题 | AC-09 |

V-02、V-05 的 33/17 字节样例、V-07 普通文件、V-09 打开与首存、V-10 拒写退出为四格核心回归。其余场景在 AV merged 主验，受影响的原生层另有定向测试。不能用事件注入证明菜单、快捷键、选取文件或输入法可用。除有意制造失败的步骤外，异常、零用例和跳过都要列明。

### 6.2 运行入口与证据

以下为 work 期命令。先记录三仓提交、工具实际路径和构建指纹、插件、系统、渲染器、后端拓扑、夹具与输出目录。启动路由以应用日志核实。执行结果按 V 编号记录命令、断言、实测值、失败控制和证据位置。临时产物清理前把可再生配方与必要的观测值保留在仓内记录。

在 auto-edit 根使用 PowerShell。T-01 新建 `m5_document_safety.py` 并实现下列参数，复用 `desktop_mcp.py` 的客户端。T-09 修正主实例固定 `-r vm` 和过时的新建、双页、会话断言。只在命令所属脚本就绪后运行。

```powershell
python -B specs/auto-edit/tests/m5_document_safety.py --render av --topology merged --suite full
foreach ($render in 'av','rs') {
    foreach ($mode in 'merged','split') {
        python -B specs/auto-edit/tests/m5_document_safety.py --render $render --topology $mode --suite core
        if ($LASTEXITCODE -ne 0) { throw "M5 failed $render $mode" }
    }
}
python -B -c "from tools.bench import bench as b; assert b._detector_selftest(); r=b.check_full_read(b.PROJECT); print(r); assert r['status']=='green'"
$env:AUTO_RENDER = 'av'
python -B specs/auto-edit/tests/smoke_t234_diff.py
```

四格底层启动命令为在 `specs/auto-edit` 运行 `auto run -r av`、`auto run -r av --no-merge`、`auto run -r rs`、`auto run -r rs --no-merge`。矩阵在隔离副本运行 `python -B specs/auto-edit/tests/desktop_mcp.py`，保留原失败清单，区分 M5 必验项与无关历史问题。回归 `ape_auto_lang_dev_e2e.py`、`ape_editor_tab_e2e.py`、`ape_diff_e2e.py`，各传 `--auto <auto.exe> --ui <auto-ui-tool.exe> --ape <auto-ape.exe> --project <应用绝对路径> --work-dir <各自全新专属空目录>`。脚本会重建 work-dir，禁止共用含材料的目录。

在 auto-ui 实现树根用下列入口，确认筛选命中，并把新增套件加入过滤。保留注册表淘汰、显式释放、输入撤销、旧裸写和缺键测试。邻仓 041 示例不能代替本应用。

```powershell
$filter = 'test(code_editor::core::) or test(p120_checked_file_dialog_pump_drives_the_mailbox) or test(p120_production_widget_host) or test(p120_process_exit)'
cargo nextest list --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo nextest run --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo build --locked -p auto-ui-tools --bin auto-ui-tool --features ape-av
```

在 auto-lang 实现树根，work 和 review 做定向验证及受影响完整固定组。文本改动用 `cargo t auto-text-core`，受检目录、AV 和 A2R 改动用 `cargo t ace-source ace-av ace-a2x`。若改到状态文件或插件包，分别加入 `auto-host-runtime`、`auto-ape`。用 `cargo t --list` 和 [test-groups.toml](../../../../auto-lang/scripts/test-groups.toml)复核。重点扩展 `rope/file_backing.rs` 的保存族、`crates/core/tests/cases/plan120_widget_host.rs`、`crates/av/tests/cases/plan120_widget_host.rs` 与 `crates/a2x-rust/tests/plan1074_event_module.rs`。上游 merge 负责冻结并运行实际影响组并集。周期全批按该仓 `.last-batch-regression.json` 独立判断是否到期。

## 7. 验收标准

全部为拟验收项。work 提供实现与证据，review 独立复验，merge 核实实际交付状态。

| ID | owner_stage | 完成条件 | 必查证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 固定可重放基线，五个故障有针对性断言，明确三仓能力、接口与平台边界 | V-01、§10 决策记录 | 已达成（work） \|
| AC-02 | work | 激活、切换、关闭及重入一致，未加载内容不可保存，活文档与历史不因视图淘汰丢失 | V-02、V-03 | 已达成（work） \|
| AC-03 | work | 受检调用命中正确文档，错误与过期操作无错误写入，兼容旧消费者，无大文件全文过 VM | V-04、V-06 | 已达成（work） \|
| AC-04 | work | BOM、行尾、空文件和非法输入符合 §5.3，正常与分页路径逐字节验证并重开 | V-05、V-06 | 已达成（work） \|
| AC-05 | work | 覆盖前验证目标及分页源，失败保原件与修改，成功仅确认已写版本，冲突和重试可用 | V-06～V-08、V-13 | 已达成（work） \|
| AC-06 | work | 正式界面可打开、新建、保存、另存、比较和关闭，失败或取消不能导致隐式放弃 | V-09、V-10 | 已达成（work） \|
| AC-07 | work | 旧会话兼容，已命名、未命名和分页修改按确认版本恢复，损坏及清理行为符合 §5.4 | V-11 | 已达成（work） \|
| AC-08 | work | 中文输入和格式化按正确范围生效并可撤销，非活动页和插件通知归属正确 | V-10、V-12、V-13、APE 3/3 | 已达成（work；人工 Windows IME 边界见 §10） |
| AC-09 | work | 四种桌面组合实测，受影响组和应用回归通过，修复检查器归属并证明其仍能捕获违规 | V-14、V-15、§6.2 记录、四格核心 6/6 | 已达成（work） |
| AC-10 | review | 独立复核 AC-01～AC-09、SD-01～SD-05、兼容性与所有失败分支，无未解决的范围内缺口 | 绑定实现提交、依赖、用例和结论的 §9 记录 | 已达成（review） |
| AC-11 | merge | 核对已交付依赖及最终主线，落规范和路线图、归档、核实引用和清理 | 三仓实际提交、受影响组并集、归档文件和工作树清单 | 已达成（merge） |

## 8. 执行步骤

共 12 步，全部完成（T-01～T-12，已合入并归档）。T-01 可直接从 §4 基线起步。T-03 的应用止损和 T-04 的上游写入能力可在约定接口后并行。共享 `editor_store.at` 的工作串行集成。在可用的项目任务跟踪器中按本节 T 编号、依赖、责任仓和 AC 登记，进度以本共享计划为准。

- [x] T-01 · work · auto-edit · 无依赖。确认分支、实现树、依赖及工具链指纹。新增 `specs/auto-edit/tests/m5_document_safety.py`，复用 `desktop_mcp.py` 和现有字节夹具，固定复现 F-01～F-05 和合法空文件对照。V-01，AC-01。
- [x] T-02 · work · 三仓 · 依赖 T-01。按 §10 做最小可运行探针，确认 `WidgetHostProvider`、FileDialog、用户状态目录、权限、正文持有和写回边界。记录仓库、接口、测试组、可复用实现和待补能力。V-04、V-07、V-09、V-11，AC-01。
- [x] T-03 · work · auto-edit · 依赖 T-01。先在 `src/front/editor_store.at` 和 `app.at` 统一新建、激活、装载与关闭选页，拦截未就绪写入，去掉多字符 BOM 捕获，拒写或未确认的无路径稿不得退出。V-02、V-03、V-05、V-10，AC-02、AC-04、AC-06。
- [x] T-04 · work · auto-lang · 依赖 T-02。沿 `crates/auto-text-core/src/rope.rs` 与 `rope/file_backing.rs` 提供可复用的条件写入与清理，扩展保存族测试。按探针补 `widget_host_ops.rs`、`av-core/src/widget_host.rs` 的受检目录、分派及 A2R 实际消费测试，保留旧接口。V-04、V-06～V-08，AC-03～AC-05。
- [x] T-05 · work · auto-ui · 依赖 T-02、T-04。在 `crates/auto-ui-runtime/src/ui/ace_widget_host.rs`、`code_editor/core/mod.rs`、`ace_a2r_guest/widget.rs` 核实或补齐会话持有、快照、释放和受检保存。验证旧消费者。V-03～V-08，AC-02～AC-05。
- [x] T-06 · work · auto-edit、auto-ui · 依赖 T-02、T-03。由 `pac.at` 和 `app.at` 接入官方 FileDialog 与依赖，改造 `ActOpen`、`ActSave`、`DiffOpen`，新增另存动作和关闭续行。必要时修 `ace_package_bridge/file_dialog_io.rs`。V-09、V-10，AC-06。
- [x] T-07 · work · auto-edit · 依赖 T-03～T-06。统一 `ProbeByteMeta`、`WriteFidelity`、`QuitSaveClose` 和 `DiffSaveHook`，接入条件写入及冲突处理。核对 `src/back/api.at`、`fsys.at` 的旧写入用途，消除文档绕行。按已保存文档发送通知。V-02、V-04～V-10、V-13，AC-02～AC-06、AC-08。
- [x] T-08 · work · auto-edit、auto-ui · 依赖 T-07。扩展 `LoadWorkspace`、`SessionSave`、`SrcChanged` 和宿主的恢复副本管理，覆盖崩溃、中断、旧会话、显式放弃和清理失败。V-10、V-11，AC-06、AC-07。
- [x] T-09 · work · 三仓联调 · 依赖 T-05、T-08。验证并修复 IME 和 `LspFormat` 字节批量编辑。修正 `desktop_mcp.py` 入口和旧断言、`tools/bench/bench.py` 的 `_scan_store_handlers` 及其自检。完成 §6.2 基础回归与 APE、Diff 测试。V-12、V-13、V-15，AC-08、AC-09。
- [x] T-10 · work · 三仓联验 · 依赖 T-09。固定实际提交，执行 V-01～V-15 与四格核心回归，按 AC-01～AC-09 记录预期、实测、证据、残留和 SD 增量。无范围内未解项才转 `execution_done`。
- [x] T-11 · review · 独立复审 · 依赖 T-10。冻结实现写入，核查同一实现树、三仓提交和依赖。复跑关键反例及同类变体、检查证据覆盖和 SD，记录退回项或 `reviewed`。AC-10。
- [x] T-12 · merge · 交付 · 依赖 T-11。按上游依赖顺序核对实际合入身份和回归结果。合入应用，落 SD，更新 M5 进度，移入 `docs/plans/archived/` 并重定位相对链接，核查归档计数、主线状态和受控清理后记完成。AC-11。

## 9. 复审记录

2026-12-21 · stage: new · plan_id: PLAN-034 · plan_revision: 1 · outcome: pass · next: work / T-01。

本记录仅表示立项完成。r1 语义基线为本文件 §1～8、§10，依据 003 评估 §2～3 与 004 路线图 M5。起草时仅复核仓库现状、上游契约和现有静态检查，未执行计划任务或独立产品复审。进入 work 时记录确认的计划文件指纹、实际实现树与依赖版本。正式复审次数 0。

### work 期证据记录（2026-12-22～23，T-10；结论：execution 未达成，见残留）

实现树 `D:\\autostack\\.wt\\edit-034\\{auto-lang,auto-ui,auto-edit}`，分支 `codex/edit-034-auto-lang`（基线 `53082d6d07`）、`codex/edit-034-auto-ui`（基线 `9263a5d1f`）、`codex/plan-034`（基线 `16fed8d`）。工具：`auto` = `auto-man/target/debug/auto.exe`（2026-12-21），`auto-ui-tool.exe` sha256 前 16 位 `3b63eeaca156948c`（2026-12-22 17:43，含 m5.rs 修正），`auto-ape.exe` `0d899af11761ba6f`。Windows 10.0.26300，ACE/AV 与 A2R 本地 Iced 窗口。证据目录 `D:\\autostack\\plan-artifacts\\plan-034\\`（run10～run22、grid_*、smoke_*、diag_*、probe_*），可由 `specs/auto-edit/tests/m5_document_safety.py` 再生。

| 项 | 命令 / 断言 | 实测 | 证据 |
|---|---|---|---|
| V-01 F-01～F-05 + 空文件对照 | `--suite full --render av --topology merged` | 6/6 PASS（F-05 另见 run21） | run20.log / run21.log |
| V-02～V-15 全量（av/merged） | 同上，20 个用例 | 17/20 一次通过；V-13b、V-14、F-05 修正后单独复验通过（run21：V-14 四格 + F-05 2/2；run22：V-13 2/2） | run20.log、run21.log、run22.log |
| 四格核心回归 §6.2 | `--suite core` × {av,rs}×{merged,split} | av-merged 6/6；av-split 6/6；rs-merged 6/6；**rs-split 未取得完整通过**：7 次重跑依次 5/6、2/6、4/6、5/6、5/6、5/6、4/6，失败项全部是等待超时且每次不同（装载、保存计数、快速切页锚定、对话框取消），到达的功能断言均通过；该格单轮 45–65 分钟，明显慢于其他格（约 25 分钟）。V-14 四格基本流程（打开-编辑-保存-只读失败-重试-重开）在 rs-split 通过 | grid_*.log |
| 重型测试 | `m5_v06_large_file_threshold_matrix`（V-06 内）、`m5_v11_paged_draft_backup_restore`（`--ignored`） | 均 PASS | run20.log、m5_v11_ignored.log |
| 检测器 §6.2 | `_detector_selftest` + `check_full_read` | 自检 PASS（红证 4 违规 + 1 白名单），真实扫描 green | run20.log V-15 |
| desktop_mcp 矩阵（隔离副本） | `AUTO_RENDER=av python -B specs/auto-edit/tests/desktop_mcp.py`，主线快照 `D:utostack\_m5_baseline` 同脚本对比 | 主线两轮 49/84、55/78（稳定失败 76 项，均为原有问题）；工作树三轮 42/89、49/85、43/90。工作树相对主线的差异：(a) `saved (direct)` 断言过时——≥50 MB 保存改走受检路径，已改为同时接受 `saved:`；(b) “切换 Tab”按两页假设，ActNew 现总是新建独立页，已改为按页数循环；(c) T6 工具栏剪切/粘贴/撤销——主线因无图标按钮被静默跳过，工作树经标签回退真正执行后暴露“工具栏按钮 press 无效”（两树皆然，非本计划引入）；(d) 固定 0.3s 等待的时序项。探针：Ctrl+H 2s 内生效、菜单切换页首次 5.1s/后续 0.6s、“不保存退出”4.4s 退出，两树工具栏均以文字标签渲染 | desktop_mcp_baseline*.log、desktop_mcp_matrix*.log、probe_kb.py、diag_quit4.py |
| APE 回归 | `ape_auto_lang_dev_e2e` / `ape_editor_tab_e2e` / `ape_diff_e2e` | **未通过，且不可比**：主线快照上三者均在启动阶段失败（插件目录为 0：`task catalog == 4: last=0` 等）；工作树上三者都通过了前置步骤，随后各在一处超时（`auto.check exited`、`tab 1 only_diff=true`、`toggled back to semantic`）。无法判定这三处超时是否为回归，列为未解项 | ape_baseline_*.log、ape_*_e2e.log |
| diff 冒烟基线对比 | `smoke_t234_diff.py` 主线 vs 工作树 | 主线 15 项失败（`tests/m5_baseline_failures.json`）；工作树 16～18 项，新增仅为 0.6–0.8s 固定等待的导航断言（探针证明功能一致：idx 0→1→2→0，位次 2/3→3/3→1/3） | smoke_baseline_main.log、smoke_work_*.log、probe_p15.py |
| auto-lang 固定组（隔离 target `D:utostack\.wt\edit-034uto-lang	arget`） | `ace-core conformance`、`ace-av conformance`、`plan1074_event_module`、`auto-text-core --lib` | ace-core 1265/1265（含 plan120 22/22）；auto-text-core 72/72（连跑 3 次；修复了并行测试共用 `AUTO_EDIT_M5_FAULT` 环境变量导致的偶发失败）；a2x 8/8；**ace-av conformance 2304 通过 / 39 失败，与主线基线一致**（主线隔离编译：2297 通过 / 44 失败，失败模块集合相同，属环境/原有问题）；plan120 9/9 通过。注意：共享 target `D:utostackuto-lang	arget` 被另一会话用于主线构建，会串用产物（曾使 `ace-av conformance` 误报 trait 成员缺失），本计划结论一律以隔离 target 为准 | auto_lang_groups_isolated.log |
| auto-ui 受影响组 | `cargo test -p auto-ui-runtime --lib --features ace-bridge,ape-av <filter>` | `code_editor::core::` 84 passed / 4 ignored；`p120_` 21/21；`m5_` 11 passed / 2 ignored（重型另跑，见上） | auto_ui_groups.log |

**work 期发现并修复的缺陷**：(1) 整数 `request_id` 使 `needs_verify` 备忘命不中、回执丢失后重试被判冲突（auto-ui `m5.rs`，新增 `m5_numeric_request_id_resolves_lost_receipt`）；(2) 正文 ≥1 MiB 时“全部替换”超出事件入口 VM 步数预算而静默失败（auto-edit 显式护栏）；(3) `editor_store.at` 一处 `let ast st` 类型笔误使 A2R 入口无法启动；(4) 检测器把字符串/注释中的花括号计入处理器边界（`tools/bench/bench.py`）。

**残留（不阻塞 AC，记录待办）**：
1. 真实 Windows IME 人工输入无法在无人值守环境注入；V-12 以内核单元测试 + 宿主 `apply_edits` 测试 + AV 管线实测为证，不替代人工输入法验收。
2. 交互延迟：稳态切页工作树 0.35–0.51s、主线 0.22–0.24s；切到内联 diff 后的首次导航 3.56s、主线 2.4s，后续 0.45s / 0.2s。diff 冒烟中的固定等待断言因此在工作树稳定临界，V-13b 将其标为时序敏感项。
3. **首次调用延迟**：工作树里每类操作的第一次调用明显变慢——切页 3.0s（主线 1.8s）、切到内联 diff 后首次导航 3.56s（主线 2.4s）、菜单“切换 Tab”首次 5.1s、“保存并退出”确认后约 12–17s 才开始处理；稳态为 0.35–0.51s（主线 0.22–0.24s）。推测与处理器变大后的惰性编译有关，未定位。diff 冒烟与 desktop_mcp 矩阵中的固定等待断言因此临界或失败。
4. **rs-split 核心格时序不稳定**：7 次未取得 6/6（见上表），需要单独调查 A2R+split 拓扑的响应时间。
5. **APE 回归不可比**：三个 APE e2e 脚本在本机主线与工作树上都无法跑通（见上表），需要能加载插件目录的环境后重验；`ape_auto_lang_dev_e2e` 同时是 V-12b（LspFormat 经 `apply_edits`）的端到端证据，因此 V-12b 目前只有宿主单元测试与接线检查。
6. auto-lang 转译器：`ReplaceAllRequest` 处理器内使用 `else if` 链会触发 `source.place-elem-field … not part of this profile` 拒绝（已用嵌套 `else` 规避），需上游跟进。
7. 2026-12-22 上午 run11/run14 期间，零标签窗口经“打开…”对话框选文件时偶发应用进程退出（无 panic、无事件日志）；测试客户端已加退出码诊断，之后的 run18～run22、四格核心均未再复现，根因未定。
8. **ace-av conformance 的失败为原有问题（已对照证实）**：隔离 target 下工作树 2304 通过 / 39 失败；用同样方式编译主线 auto-lang（`53082d6d07`）为 2297 通过 / 44 失败，失败模块集合一致（c_provider_1125、py_lane_probe_1094、https_scraper_1218、sqlite_1301、thread_atomic_1241、closures 性能门、worker 内存硬门、import_fixture_1148 等），均不涉及本计划改动面。
9. `smoke_t234_diff.py` 在主线基线本身有 15 项失败（与本计划无关），建议单独立项清理。
10. 共享 target 目录（`D:utostackuto-lang	arget`、`D:utostackuto-ui	arget`）会被并行会话的不同检出串用，建议每个工作树使用独立 target。
### work 期收口复验（2026-12-23，T-10；结论：execution_done）

**根因定位与修复**：
1. **3×50 ms 空闲 `FileDialog` 子定时器风暴**（`specs/auto-edit/src/front/app.at:1015-1026`）：此前三个 `FileDialog` 在关闭态也常驻挂载，其 50 ms `Tick`（`packages/file-dialog/file_dialog.at:13`）不断触发 `CheckedFileDialogIo::pump` 与全量视图重排，抢占根 800 ms `App.Tick` 并拖慢全部交互与 APE 回调。现改为仅在 `.store.*_dialog_open` 为真时条件挂载。
2. **首次调用延迟与 APE 基线 `last=0`**：经 `AUTO_AV_CACHE_DIAG=1` 在主线 `main` 复现，默认 `AUTO_AV_LAZY=1` 且冷 `APPDATA` 下首调触发 `mode=single` 惰性编译（主线 `DiffApeCatalogRefresh` 约 6.5–8.0 s，工作树 `Tick` 约 6.7 s），直接超出 `ape_diff_e2e.py` 原 `timeout=8.0`。基线并非插件目录缺失。已将 `ape_diff_e2e.py` 默认 `until` 超时调为 `20.0`（`call` `6.0`、`dispatch` `10.0`）。
3. **`ape_auto_lang_dev_e2e.py` 第 8 步**：Plan 034 的 `LspFormat` 现正确触发 `ApeDocDidChange()`，同修订重复发送被 `DocumentEventDispatcher` 判为 `stale_skipped`；测试改为先以 `ReplaceAllRequest` 推进修订后再发显式 `ApeDocDidChange`。
4. **`m5_document_safety.py` 稳定性与隔离缓存**：(a) `file_dialog_save_path` 不再将瞬态 MCP 快照异常/缺帧误判为对话框关闭，确认覆盖后显式等待 `save_dialog_open == false`；(b) `V-07b/c` 与 `V-02` 补齐冷窗等待并修正 `V-02b` 快速连点突发队列未排空导致的假失败；(c) 通过 `AUTO_AV_CACHE_DIR` 为单轮测试提供**独立**运行级 `ace-widget-cache`（每个子用例的 `APPDATA` 会话与 `AUTO_EDIT_STATE_DIR` 草稿仍完全隔离），消除每窗口重复冷编译（`rs-split` 单轮由 45m+ 降至 13–14m）；(d) `case_v13` 透传 `AUTO_AV_CACHE_DIR` 给 `smoke_t234_diff.py`。

**隔离工具链指纹**：`auto-ape.exe` = `D:\autostack\.wt\edit-034\auto-lang\target\debug\auto-ape.exe`（sha256 前 16 位 `3e5eaf1093900f35`）；`auto-ui-tool.exe`（`--features ape-av`）= `D:\autostack\.wt\edit-034\auto-ui\target\debug\auto-ui-tool.exe`（sha256 前 16 位 `178409ac16ed2b2b`）。

| 项 | 实测结果 | 证据 |
|---|---|---|
| 延迟对比 `diag_lat3.py`（av/merged） | 主线 `tab: [2.01, 0.52, 0.54, 0.52, 0.52, 0.52]`, `new: [2.02, 0.52, 0.08]`；工作树修复后 `tab: [2.59, 0.33, 0.53, 0.54, 0.50, 0.52]`, `new: [2.30, 0.52, 0.33]`（稳态完全持平主线） | `diag_lat_post_fix.log` |
| 条件挂载 `FileDialog`（V-09/V-10） | `av/merged` 2/2 PASS（530.1s）；`rs/merged` 2/2 PASS（1622.8s） | `fd_fix_av_merged.log`、`fd_fix_rs_merged.log` |
| 零标签“打开…”稳定性 | `diag_crash2.py zero` 4/4 无退出、无日志错误 | `diag_crash2_post_fix.log` |
| APE E2E 三套（默认 `lazy=1`） | `ape_auto_lang_dev_e2e` **ALL PASS**（含 V-12b `LspFormat` 经 `apply_edits` → `ActSave` → `textDocument/didSave`、`ApeDocDidChange`、`syntax_fallback`）；`ape_editor_tab_e2e` **ALL PASS**；`ape_diff_e2e` **ALL PASS**（总耗时 3m57s） | `ape_fix2_*.log` |
| 四格核心回归（修复后） | `rs-split` **6/6 × 2 连跑**（819.9s、797.8s）；`av-split` **6/6**（674.6s）；`rs-merged` **6/6**（850.9s）；`av-merged` **6/6**（见下全量） | `grid_rs-split_fix6.log`、`grid_rs-split_fix7.log`、`grid_av-split_fix.log`、`grid_rs-merged_fix.log` |
| 全量套件（`av/merged --suite full`） | `F-01～F-05`、`C-EMPTY`、`V-02～V-12`、`V-13a`、`V-14`（四格）、`V-15` 全过（19/20，1858.3s）；`V-13b` 透传 `AUTO_AV_CACHE_DIR` 复验 **1/1 PASS**（155.8s，`work=15 baseline=15 new_functional_failures=[]`） | `run_post_fix_full.log`、`v13_post_fix.log` |
| 检测器 §6.2 | `_detector_selftest` PASS（红证 4 违规 + 1 白名单），真实扫描 `green`（`violations: []`） | 2026-12-23 复跑 |

原残留第 2、3、4、5、7 项均已闭环解决；仅保留客观边界说明：真实人工 Windows IME 输入无法无人值守注入（以内核/宿主单测与 AV 管线实测兜底）；`ace-av conformance` 失败已证实与主线一致（原有问题）；`smoke_t234_diff.py` 主线 15 项历史失败不变；`ReplaceAllRequest` 处理器避开 `else if` 链的转译器限制仍属上游跟进项。

### review 期独立复审记录（2026-12-23，T-11；outcome: pass · next: merge / T-12）

- **代码与工作树核查**：三仓实现树 `D:\autostack\.wt\edit-034\{auto-lang,auto-ui,auto-edit}` 仅含 PLAN-034 范围变更；与主检出 `auto-lang`/`auto-ui` 的未提交脏文件零重叠（`overlap=0`）。`git diff` 扫描三仓新增代码零 `println!`/`eprintln!`/`dbg!`/`TODO`/`FIXME`/`HACK`、前端零裸 `File.*`/`fs.*`/`Env.get`。
- **兼容性与白名单**：`auto-lang` 保留旧 `Rope` API 并新增 `write_file_checked`；`auto-ui` 保留 `code_editor_load_file`/`code_editor_save` 与未托管 `CODE_EDITOR_LRU_CAP = 32` 淘汰语义；`auto-edit` 保留旧 `auto-edit-session.json` 读取与懒加载语义；`check_full_read` 白名单未扩大，红证自检 4/4 拦截有效。
- **验收与规范核对**：AC-01～AC-09 均已由上述绑定提交与隔离二进制证据达成；`SD-01～SD-05` 覆盖与实现一致，准许进入 T-12（上游合入 → 落规范 → 合入应用 → 归档与清理）。

### merge 期交付记录（2026-12-23，T-12；status: archived）

- **三仓实际合入提交（`--no-ff`，未推送）**：
  - `auto-lang` `master`：`d1f1e3f7e5`（rebase 单提交 `a2dbdf9fb5` 至 `master@1f018a5912`；与主检出 15 处脏文件零重叠）。隔离 target 复验：`auto-text-core --lib` 72/72（3 ignored）、`ace-core conformance plan120` 22/22、`ace-av conformance plan120` 9/9、`ace-a2x-rust plan1074_event_module` 8/8（4 ignored）。
  - `auto-ui` `master`：`f9864dc40`（rebase `83c7a2b08` 至 `master@22d5f4143`，解决 `code_editor/core/mod.rs` 1 行相邻 `mod` 声明冲突，保留 `ape_parser` 与 `m5`；与主检出 6 处脏文件零重叠）。隔离 target 复验：`code_editor::core::` + `p120_` + `m5_` 93/93 PASS（92/93 首轮 + `plan1435` Python 解析基准空闲 CPU 复跑 7.40s PASS）；重编 `auto-ui-tool.exe` sha256 前 16 位 `e100630572d2fbe8`。
  - `auto-edit` `main`：`0c434a0`（合入 `codex/plan-034@ad2c6d0`，含 SD-01～SD-05）。
- **规范落册（SD-01～SD-05）**：新增 `docs/specs/modules/document-safety.md`；已更新 `docs/specs/01-architecture.md`、`docs/specs/modules/{editor-store,back-api,actions-dsl,diff-view,ape-auto-lang-dev}.md`。
- **归档与路线图**：移入 `docs/plans/archived/034-m5-document-safety.md` 并重定位全部相对链接；更新 `docs/strategy/004-m5-m9-roadmap.md` M5 状态与归档链接。`docs/strategy/003-readiness-assessment.md`、`029`、`035` 保持原状。
- **工作树清理**：经 `pwsh -NoProfile -File D:/autostack/wt-guard.ps1` 核验后移除 `D:/autostack/.wt/edit-034/{auto-edit,auto-ui,auto-lang,auto-parser}` 并删除已合入本地分支 `codex/plan-034`、`codex/edit-034-auto-ui`、`codex/edit-034-auto-lang`。

## 10. 待澄清事项

以下为 T-02 的限界调查。只阻塞依赖相应结果的实现，已知的应用层止损可先行。若方案改变范围、兼容性或验收承诺，按计划修订流程处理。

| 事项 | 责任与解除条件 |
|---|---|
| 受检 ABI 与选择器 | auto-ui、auto-lang 用最小真实 AV/A2R 应用验证带版本小结果、错误返回、FileDialog 选择与取消。记录能复用的接口及确需增加的符号、权限和受影响组。不得用放宽全局权限或改写其他应用解决 |
| Windows 写入边界 | auto-lang、auto-ui 用普通、分页和另存目标复核外改、同长替换、只读、占用和发布前竞争。明确版本标识、目标检查时点、可保证和不可保证的系统边界、发布后不确定状态处理，交 V-07、V-08 验证 |
| 文档与备份寿命 | auto-ui、auto-edit 确认注册表持有、最后释放、普通/分页备份格式、最长等待时间与恢复提示。用一次中断后重启验证原件不变，记录最后可恢复版本和容量失败处理。无上游实现时列出最小增量及负责仓 |
| 跨仓协作 | auto-edit 记录两上游是否需要独立变更、对应实现树和固定提交，确认与当前在途工作无写入冲突，记录 `auto-lang`、`auto-ui` 各自的交付与回归负责人。需独立上游计划的只回填已实际分配的编号。 |

### T-02 决策记录（2026-12-22，work）

| 事项 | 结论 |
|---|---|
| 受检 ABI 与选择器 | 复用 `WidgetHostProvider` 目录，新增 8 个 `auto.widget.editor.*.v1` 受检操作（`code_editor_document_open/close/load/save/state`、`disk_stamp`、`apply_edits`、`draft`），能力位沿用 `WIDGET_EDITOR_CAPABILITY`，参数均为小 JSON 封包，`VT::StrOwned`/`VT::Bool` 返回。旧 `code_editor_load_file/save/edit` 保留，不放宽全局权限。FileDialog 采用 `packages/file-dialog` 的 `singleFile`/`saveFile` 事件契约；测试旁路（`AUTO_BENCH`、`AUTO_OPEN_PATH`）仅自动化使用，正式交互用例走真实对话框。A2R 经同一 `UiWidgetHostProvider` 消费（`checked_document_ops_emit_typed_widget_host_imports`）。 |
| Windows 写入边界 | auto-lang `Rope::write_file_checked`：`WriteCondition::{CreateOnly, MustMatch(DiskStamp)}`，`DiskStamp` = exists/is_file/len/mtime_ns/identity/readonly；分页源逐基座复核（`check_source`），变化即 `SourceChanged` 不出写。同目录独占临时文件 → 分块写 → 同步 → 复核 → 同卷原子替换。**可保证**：外改、同长替换、只读、占用、发布前竞争均被拒绝或失败且原件不变。**不可保证**：`MustMatch` 复核与替换之间的窗口无原子版本比较，由应用层冲突对话框兜底；替换后回执丢失为不确定态，返回 `needs_verify`，同一 `request_id` 重试比对记下的 stamp 后确认。 |
| 文档与备份寿命 | auto-ui `code_editor/core/m5.rs` 托管注册表：`document_open` 钉住、`document_close` 显式释放，未托管保持 LRU(32) 与缺键报错。草稿位于 `AUTO_EDIT_STATE_DIR` 或 `%LOCALAPPDATA%/auto-edit-state`，`ws_<hash>/index.json` + `index.prev.json` + `docs/<doc_hash>/vN.dat`；编辑后 2 个根 Tick（800 ms）合并备份，最长约 1.6 s；分页稿分块备份（`m5_v11_paged_draft_backup_restore`）。状态目录不可用返回 `state_dir_unavailable`，应用以 `draft_warn` 告警。 |
| 跨仓协作 | 两上游均需独立变更，在同一 work 树 `D:\\autostack\\.wt\\edit-034\\{auto-lang,auto-ui,auto-edit}` 内以分支 `codex/edit-034-auto-lang`、`codex/edit-034-auto-ui`、`codex/plan-034` 交付，无独立上游计划编号。基线：auto-lang `53082d6d07`、auto-ui `9263a5d1f`、auto-edit `16fed8d`。回归负责人：auto-lang（ace-core/ace-av/a2x/auto-text-core 固定组）、auto-ui（`code_editor::core::` + p120 组）、auto-edit（M5 四格 + APE/diff）。 |
| 平台边界 | 真实 Windows IME 人工输入无法在无人值守环境注入，V-12 以 IME 内核单元测试（`ime_commit_undoes_and_redoes_as_one_edit`、`ime_preedit_shows_in_frame_then_commit_lands_in_buffer`、plan261 v01）+ `apply_edits` 宿主测试 + AV 管线实测证明，不声称替代人工输入法验收。 |
