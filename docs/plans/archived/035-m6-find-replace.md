---
plan_id: PLAN-035
status: completed
feature_name: M6 单文件查找、定位与安全替换
author: [Codex]
created_at: 2026-12-22
updated_at: 2026-12-23
plan_revision: 1
current_step: 11
total_steps: 11
supersedes_spec_components:
  - docs/specs/00-overview.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/back-api.md
  - docs/specs/modules/document-safety.md
new_spec_components: []
touched_goals:
  - 战略 v2 §2.2 查找替换与跨文件查找
  - 战略 v2 §4.2–4.3 单写者、快照和统一增量编辑
  - M6 日常文本编辑
affects:
  - specs/auto-edit/src/front/app.at
  - specs/auto-edit/src/front/editor_store.at
  - specs/auto-edit/src/front/status_bar.at
  - specs/auto-edit/src/back
  - specs/auto-edit/tests
  - tools/bench/bench.py
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
  - ../auto-lang/crates/core
  - ../auto-lang/crates/av-core
  - ../auto-lang/crates/a2x-rust
  - ../auto-lang/crates/auto-text-core
---

# [PLAN-035] M6 单文件查找、定位与安全替换

## 0. 变更摘要

在评估 F-06 的样本中按 Ctrl+F 输入 `beta`，编辑器应选中第二行的命中并滚到可见位置。多个命中时，按 Shift+F3 可以返回上一处。选中一段配置再按 Ctrl+H，可以只改这一段，按一次 Ctrl+Z 即可还原。即使文件超过 1 MiB，查找与替换也无需把正文从宿主传回应用。

这是 [M6 的首项交付](../../strategy/004-m5-m9-roadmap.md#L27)。本次仅立项。以 PLAN-034 的实际交付为实施基线。下一步 T-01 可以先整理复现输入和取证方法，生产代码等三仓依赖核实后再改。

## 1. 目标

1. 复测[评估 F-06](../../strategy/003-readiness-assessment.md#L34)，让查找框、选区、高亮、匹配序号、滚动和状态栏指向同一处。支持键盘、菜单与按钮，提供 Ctrl+G 行列跳转。
2. 支持字面、大小写、整词、正则、捕获组，提供当前命中替换、选区内替换和全部替换。一次命令产生至多一个撤销步骤。失效、取消、拒绝和无变化都有可见反馈。
3. 去掉普通文档替换对 VM 全文往返和最近一次装载长度的依赖。保持 M5 的文档保护、恢复、格式化和保存契约，保留跨文件查找以及旧宿主调用。
4. 在 Windows ACE/AV merged 上跑完整场景，在 AV、A2R 各自的 merged、split 上核对核心行为。使用实际窗口的焦点、正文与重开后的字节验收。

**范围**包括已就绪的普通文本文件与未命名稿。已装载的只读文本允许查找和定位。大文件与分页文档保留既有可用的只读查找路径和替换保护。M9 负责完整跨页搜索、分页批量修改和规模优化。跨文件替换、工程结果精确跳转、命令面板、默认启动、标签整理、换行设置及全局性能改造均不在 035。候选 036、037 不构成本计划的前置条件。

## 2. 架构方案

| 责任仓 | 拥有的状态及操作 | 交付边界 |
|---|---|---|
| auto-edit | 查找框与跳转框、快捷键、范围意图、活动文档和请求序号、错误与撤销入口 | 发出绑定文档和版本的命令，只消费对应回执。保留 M5 的通知、草稿、保存和 Diff 流程 |
| auto-ui | 同一编辑器内的文档快照、原始选区、正反定位、匹配计数、视口高亮、替换事务和历史 | 在宿主中匹配，验证后一次提交。只传回序号、总数、当前范围、版本和状态等小结果 |
| auto-lang | 受检操作目录、类型与能力检查、AV 分派及 A2R 导入，现有 Rope 和坐标转换 | 优先复用已有原语。对缺失的搜索命令做最小增量，验证两条运行路径。只有文本原语存在可复现缺口才改内核 |

数据从用户输入进入 App 和 EditorStore，经受检宿主到达持有正文的实例。查询在同一版本上计算，显示和写入消费相同的匹配结果。任何异步计算都由单一写者在提交时再校验。split 的后端继续提供目录搜索，不拥有窗口内的编辑器。完整正文、匹配列表和编辑列表均留在宿主。

## 3. 技术栈

AutoLang `.at`、ACE 桌面动作与输入事件、AutoUI 原生 CodeEditor、Rust `regex` 与 `auto-text-core`、AV WidgetHost、A2R 共享桥、Python 桌面 MCP 和 Rust nextest。兼容现有用户键位覆盖。无新常驻服务、插件权限、脚本引擎或磁盘写入口。[APE Wave VII](../../designs/003-ape-lightweight-ide-extensions.md#L73) 的符号查找独立推进，本计划的纯文本匹配不依赖语言包。

## 4. 需求分析与背景调查

### 依据与基线

- [战略 v2](../../strategy/002-north-star-v2.md#L233)与[单写者约束](../../strategy/002-north-star-v2.md#L329)要求查找与编辑符合快照和统一增量协议。[005 启动设计 §2](../../designs/005-ace-a2r-rs-route.md#L21)区分 `-r rs` 和旧路径。[上游需求 §12](../../upstream/2026-09-m1-supply.md#L241)记录上一处、单次替换、计数和定位的历史缺口。
- [现行 EditorStore](../../specs/modules/editor-store.md#L144)约定查询变化后自动首跳，光标在命中末端，关闭清高亮。[动作](../../specs/modules/actions-dsl.md#L15)由声明、菜单和用户键位共同驱动。[后端契约](../../specs/modules/back-api.md#L61)保留 `regex_replace` 和 `search_files` 两个端点。
- 2026-12-23 已确认 PLAN-034 交付合入：auto-edit `0c434a0` / `ac70998`（归档至 [034-m5-document-safety.md](034-m5-document-safety.md)）、auto-ui `f9864dc40`、auto-lang `d1f1e3f7e5`。`docs/specs/modules/document-safety.md`（SD-04）已在主线就位。下列历史观察来自 034 实施期快照，实施时以三仓最新工作树为准，禁止在 034 的树上继续写入。
- 以下应用路径相对 `specs/auto-edit/`，UI 路径相对 `auto-ui/crates/auto-ui-runtime/src/ui/`。行号指上述观察快照，以符号复核。F-06 当时用测试事件在 6 秒内读到光标 1:1、选区 0，尚无真实键盘定因。下表是待验证的源码线索。

| 观察位置 | 已有行为与本期要核实的差异 |
|---|---|
| `src/front/app.at:64–69,311–365,825–830`，`editor_store.at:1979–2055` | Ctrl+F/H、F3、三开关、下一处、全部替换和 `search` 绑定已在。关闭清 `find_effective`，重开只打开栏。先确认重开、首跳、焦点和回读时序 |
| `ace_node_desktop/package_view.rs:1319`、`iced/renderer/devtools.rs:282`、`desktop_protocol/native_projector.rs:2928` | 组件属性传递、模式改变时自动首跳与仅设置非空模式的路径有差异。追踪实际使用的桥和存储键，排除未传递、未清除和双跳 |
| `code_editor/core/mod.rs:510,1187,1216,1369`、`core/render.rs:326` | 旧查找只向前，按行从光标后的切片匹配，高亮看整行。行首、词界、零宽和非法表达式可能分歧。`selection_range` 比从 `selection_len` 反推起点可靠 |
| `editor_store.at:118,1763,2141–2175`、`src/back/fsys.at:85–103,156` | `loaded_bytes` 是最近装载值。替换读取全文，经 `.wait` 后按当前键整篇回写。旧接口用 `~~AM09REPLMARK~~` 估算次数，模式首字符为左括号时不补默认大小写。需验证切页、粘贴扩容、标记碰撞和分组 |
| `code_editor/core/m5.rs:320,1035`、`core/ape.rs:499` | 034 实现的 `apply_edits` 读取 `revision/source/edits`，拒绝只读、分页和过期操作。不能假设它已校验 doc_id/gen，或把磁盘长度当正文长度。插件校验有 [256 条上限](../../../../auto-lang/crates/auto-ape/src/abi.rs#L20) |
| `tests/desktop_mcp.py:1147–1246`、`tests/m5_document_safety.py:610,1467,2133`、`tools/bench/bench.py:102` | T13 依赖首次匹配和替换计数。M5 依赖跨行清空，并在 V-04a 断言超过 1 MiB 拦截。全文检查仍豁免 ReplaceAllRequest。迁移旧断言时保留其数据安全目的 |

### 授权、依赖与工作树

用户已明确要求正式建立 035 并考虑两个上游。当前授权工作为计划和路线图，未启动实现、分配上游计划、合并 034 或恢复 029。035 在 auto-edit 主检出维护。此处未发现本仓取号脚本，已核对活动与归档编号。原计划归档后同步更新引用，避免以临时工作树为长期链接。

进入 work 时建议使用 `D:/autostack/.wt/edit-035/auto-edit`、`codex/plan-035`。上游拟用同组 `auto-ui`、`auto-lang` 兄弟树及 `codex/edit-035-auto-ui`、`codex/edit-035-auto-lang` 分支，已有独立计划则遵循各仓约定。每仓一份实现，复审沿用同一树，不复制仓库或建立目录链接。按 [auto-lang 的取号和工作树规则](../../../../auto-lang/AGENTS.md#L17)办理独立上游计划，须由 Spark 分配时只登记实际编号。核对 `pac.at`、Cargo、工具路径、相邻依赖和环境覆盖。034 若尚未交付，先完成不写产品的调查，待可复现的依赖就绪再执行依赖项。

## 5. 详细设计

### 5.1 用户操作与可见状态

| 操作 | 结果 |
|---|---|
| Ctrl+F / Ctrl+H | 打开查找或查找与替换，聚焦查询输入框并选中已有查询文本。先获取原始光标和选区，再触发首跳。重开时根据当前页、查询和开关重算 |
| 输入或切换选项 | 从打开时的位置开始，首选覆盖该位置或其后的命中，末尾回绕。连续键入沿用原锚点。高亮并选中当前命中，光标落在末端，输入焦点保留。显示当前序号/总数，区分空查询、无匹配、计算中和错误 |
| Enter、F3、Shift+F3 | 查询框 Enter 和 F3 前进，Shift+F3 后退，按钮与菜单同义。一个事件只移动一次，显示首尾回绕。关闭后 F3 可按上次查询继续。组合输入确认键先交给输入法 |
| Esc 或关闭按钮 | 关闭当前浮层，取消待显示的旧结果并清高亮，焦点回正文，保留最后定位。Esc 先由组合输入、模态框或当前查找/跳转框消费，避免同时关闭 Diff 或触发退出 |
| Ctrl+G | 接受一基 `行` 或 `行:列`，行单独输入取首列，列按 Unicode 标量计，允许行末后一位。越界、零、格式错误仅提示。成功时展开折叠、滚入视口、更新状态栏并聚焦正文。取消保留原位置 |
| 替换、全部替换、仅选区 | 当前替换只改有效命中，向原命中之后推进。手动挪动光标导致命中失效时先定位供确认。全部替换在当前范围执行一遍。界面显示实际变化数及拒绝原因，保留原有 Console 消费者所需反馈 |

正文内的 Enter 仍可换行。输入框内 Ctrl+Z 作用于该框，回到正文后撤销编辑器的上一步。重绘、重复设置相同查询、键位和菜单同时命中都不得重复执行。保留 `edit.find`、`edit.replace`、`edit.find-next` 与 `search.find-in-files` 及原用户键位覆盖。

### 5.2 一套匹配结果

- 默认字面、不区分大小写、非整词。字面查询只转义一次，字面替换原样插入，包括 `$1` 和反斜杠。正则沿用 Rust regex，内联旗标按引擎语义生效。整词对整个表达式加边界并用非捕获组包裹，保持捕获组编号。非法正则清旧命中并禁用替换。
- 普通文档在同一版正文上确定不重叠的匹配，保留逐行 `^` 与 `$` 语义和原有显式跨行能力，如 `(?s).+`。按实际行尾处理 CRLF，不能把回车当作一列或在 CR 与 LF 之间写入。起点、反向导航和选区只筛选结果，不能截取光标后的子串再解释行首、词界或捕获。
- 用 UTF-8 字节半开区间 `[start,end)` 表示命中。正反访问同一组区间，零宽结果显示插入点。按引擎在有效字符边界的顺序推进，单次遍历不得重复同一位置。一个命中也能回绕并反馈。空查询不产生零宽替换。
- 正则替换支持 `$1`、`${name}` 与 `$$`。未参与匹配的可选组展开为空，无此组或非法模板给出错误且不写入。全部替换只消费原快照的命中。单次替换跳过本次插入段，零宽命中按原文下一边界推进，回绕时不自动继续修改。
- 仅选区使用打开栏时保存的正文选区，允许显式重选。按真实两端归一化顺序，只接受完整落入范围的命中，零宽含左端、排除右端。空选区禁用此模式。导航产生的选区不能覆盖原范围。成功编辑按净字节差更新范围，外部编辑、撤销或切页使旧范围失效时提示重选，禁止静默放宽到全文。
- 目录查找仍用 `search_files` 的逐行结果。共用查询和开关的语义，给后端明确的大小写旗标，保留原参数、排除规则、上限、预览及点击打开。单文档显示匹配次数，目录结果按命中行计。单文档的选区、方向和替换参数不传给目录搜索。

### 5.3 宿主边界与上游改动

先在[操作目录](../../../../auto-lang/crates/core/src/source/widget_host_ops.rs#L164)复核 `code_editor_find`、`code_editor_set_cursor`、M5 的 `code_editor_document_state` 和 `code_editor_apply_edits`。Ctrl+G 优先复用零基行和标量列的光标设置，调用前验证输入，避免依靠宿主越界钳制。应用显示一基行列，编辑使用同一快照的字节坐标。不得从光标减选区长度推算跨行范围。

**拟增接口**为 `code_editor_search(key, request_json) -> str`，T-02 按实际合入能力冻结名称与最小字段。如已有等价受检入口，复用其协议并记录映射。旧布尔查找、光标设置和格式化批量接口保持兼容。

| 参与层 | 实现及核对点 |
|---|---|
| auto-lang | `crates/core/src/source/widget_host_ops.rs` 注册版本化操作、两串参数与自有字符串返回，沿用编辑器能力。`crates/av-core/src/widget_host.rs` 核对 SPECS、provider、默认拒绝、类型和分派。验证 `crates/a2x-rust/src/module.rs` 按目录生成导入。需要文本原语时从 `crates/auto-text-core/src/rope.rs` 的快照、行与切片开始 |
| auto-ui | `ace_widget_host.rs` 按实际会话键取得实例，`ace_a2r_guest/widget.rs` 复用同一 provider。`code_editor/core/mod.rs` 负责查询与定位，`core/render.rs` 和 `iced/widget.rs` 消费可见命中。可新增 `code_editor/core/search.rs` 分离会话逻辑。复用 `core/m5.rs` 的版本、受检修改和历史约束 |
| auto-edit | `app.at` 保持薄委托。`editor_store.at` 从 FindOpen、SyncFindEffective、FindNext、FindClose、ReplaceAllRequest、TabActivate、RemoveAt 等入口维护请求和回执。`status_bar.at` 与查找栏读取同一光标及计数。`FifSearch` 仍走目录搜索 |

请求携带操作、请求号、会话内文档身份 `doc_id/gen`、预期正文版本、查询代次与必要的小参数。响应回显请求和文档身份，报告实际版本、状态、序号、总数、当前范围、回绕、修改数及可展示的错误。缺 provider、未授权、签名错误、缺键、超预算、过期和非法范围应可区分。保留 [MAX_CALL_BYTES](../../../../auto-lang/crates/av-core/src/widget_host.rs#L18)，不抬高 1 MiB 调用预算。内部索引和范围不得按命中数序列化给 VM。

仅一个位置负责首次跳转。若采用显式命令，原 `search` 属性只同步显示或按查询代次去重，保留其他应用的旧属性行为。核对 ACE 元素到 View、渲染器、注册表的全链路。异步结果不得覆盖新一轮高亮。关栏、关页、替换文档或释放最后一个视图时清理对应会话和快照。

### 5.4 写入、撤销与容量

1. **准备。** 捕获文档、代次、版本、范围和查询。按同一快照计算全部变更并检查字节边界、重叠、模板和输出容量。复杂输入在提交前可以取消。按当前正文长度和宿主分页状态判断能力，禁止用 `loaded_bytes`、磁盘长度或显示窗口替代。
2. **提交。** 写入前在宿主再次核对请求、文档、版本、范围和可写状态。提交前切页或关窗使待执行请求失效。冲突、只读、未装载、插件页、取消和资源不足均不得留下部分修改、撤销项或新脏标记。一次命令通过一个撤销组生效，重做可重现同一正文。全部相同的替换报告零处变化。
3. **回执。** 已提交后才切页的结果按原文档记账，不能改动新活动页。重复回执不得重复修改或通知。成功更新正确文档的版本、dirty、草稿调度、Diff 与适用的 APE 文档事件。与原生 oninput 去重。只在用户发起保存时进入 M5 受检写入，保持 BOM、行尾、末尾换行及冲突判断。
4. **规模。** 普通文档超过 1 MiB 时仍可在宿主中替换。内置命令复用批量校验与一次撤销的底层机制，不借用插件身份或放宽 APE 的 256 条限制。避免为每条命中反复扫描全文前缀。分块计算不得分成多个可见提交。T-02 记录密集命中及输出膨胀策略，资源不足须在首次修改前明确拒绝。
5. **保护。** 当前正文达到 52,428,800 字节、应用大文件标记或宿主分页任一成立，继续保护写入。本期禁用该类文档的替换操作并说明原因。保留原可用查找和定位，局部结果标明覆盖范围，禁止将窗口统计标成全文总数。对恰好达到阈值、编辑后跨界和既有分页源分别验收。

### 规范增量

| ID | 精确目标与原契约 | 交付后应记载的变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/editor-store.md` 查找替换节，effective 串触发自动首跳、单向定位、整篇回写 | 统一匹配、范围、反向导航、代次失效、原生替换与撤销。列明跨行、零宽、标量与字节单位 | AC-02、AC-03、AC-04、AC-05 |
| SD-02 | `docs/specs/modules/actions-dsl.md` 动作与用户键位覆盖 | 补前后查找、跳转、替换入口、焦点、输入法和 Esc 消费顺序 | AC-02 |
| SD-03 | `docs/specs/modules/back-api.md` 搜索服务端点，前端整篇调用 regex_replace | 保留旧接口及返回形状，标注旧计数方式局限。编辑器消费受检结果，目录搜索保留逐行语义 | AC-03、AC-07、AC-08 |
| SD-04 | `docs/specs/modules/document-safety.md` §3.1，由 034 新增，旧全文路径在 1 MiB 附近拦截 | 说明 VM 请求预算、当前文档保护阈值和版本校验的不同作用。移除 ReplaceAllRequest 全文读取豁免，保留拒绝分支 | AC-05、AC-06、AC-07 |
| SD-05 | `docs/specs/00-overview.md` PLAN-009 能力摘要仍列为上游缺项 | 补单次替换、方向、统计、定位和支持范围，保留历史交付记录 | AC-02、AC-04、AC-08 |

SD-04 以 034 落入主线的实际文件为准。当前主检出尚无该文件，T-01 在 034 交付后将最终路径补入 `supersedes_spec_components`，不重复新建。若 034 改变交付位置，先核对契约归属。设计和路线图进度另记，合入时只更新 `docs/strategy/004-m5-m9-roadmap.md` 的 035 进度和归档链接。候选项保持原状态。

## 6. 测试设计

### 6.1 场景与断言

以下均为 **work 待执行**。以当前实现采集基线，再以固定的候选构建复测。使用独立 APPDATA、LOCALAPPDATA、草稿目录、插件目录、端口和临时副本。界面证据含焦点、可见选区、状态栏及序号，宿主证据含文档、代次、版本、当前字节范围和撤销深度。写入用保存前后与重启读取的实际字节判断。记录输入来源，直接调用 handler 只用于辅助定位。

| ID | 输入及操作 | 应观察到的结果 | 对应验收 |
|---|---|---|---|
| V-01 | 按评估 §2 重建含 BOM 的 `alpha 中文🌲\r\nbeta alpha\r\n`。先重放原事件，再在同一版本的真实窗口按 Ctrl+F 输入 `beta` 和 F3。记录输入、属性、宿主键、回执和绘制 | 区分原问题复现、已消失和测试读取失真，记录首个分歧与反例。目标为选中第二行四个字节，状态栏 2:5、1/1，F3 回绕，正文不变 | AC-01、AC-02 |
| V-02 | 现有 `find_basic.txt` 从首行首列查 `alpha`。依次输入、Enter、F3、Shift+F3、菜单/按钮、两端回绕。反复重绘、关栏、重开 | 4 处，首次 1:6，接着 1:12、1:18，反向回 1:12，末处 3:6。重绘不动，关栏清高亮，重开可用。状态与实际选区一致 | AC-02 |
| V-03 | Ctrl+H、Ctrl+F、Esc、关闭按钮、用户键位覆盖、输入法确认、正文 Enter、Diff 同时打开。光标外的折叠命中 | 只触发当前焦点允许的动作，查询不写入正文，确认输入不额外跳转。关栏后可继续打字，命中可见并展开 | AC-02 |
| V-04 | 第二行 `中🌲ab`。Ctrl+G 输入 `2`、`2:3`、`2:5`、`2:6`、0、负数、空值、超大数及取消。再跳到屏幕外的折叠行 | 2:3 落在 a 前，行内 UTF-8 偏移 7，2:5 在行尾。非法值、取消保留原位置，不改历史，成功后焦点和视口正确 | AC-02 |
| V-05 | 在 `a.b axb Alpha alpha xfoo barz foo bar` 里查 `a.b`、`(alpha)` 与 `foo\|bar`，切换字面、大小写、整词、正则。在单词中间开始查 `^` 和 `\b`。再输入 `(`、空串和无匹配词 | `a.b` 字面命中 1 处、正则 2 处，分组默认 2 处、区分大小写 1 处，整词分支仅独立两词。光标处不造伪边界。错误明确、清旧结果，恢复合法输入后可用 | AC-03 |
| V-06 | 对 `中🌲\n甲` 查零宽 `^`，正反导航，替换为 `>`。对 CRLF 和跨行样本试显式换行、`(?s).+`、空替换并保存重开 | 两个行首各插一次，无切断字符或重复循环。跨行高亮、计数、替换一致。M5 V-02e/f 的 `alpha\nbeta\n` 可整体清空并重开为 0 字节 | AC-03、AC-04 |
| V-07 | `A12 A34 ~~AM09REPLMARK~~` 用 `(?P<key>A)(\d+)` 替换为 `$2-${key}-$$`。对照字面 `$1`、不存在的组、可选组和原文已有旧标记时的零命中 | 两处得到 `12-A-$ 34-A-$`，尾部标记不变。字面不展开，错误不写入，未参与组展开为空。计数不受原标记影响 | AC-03、AC-04 |
| V-08 | 对首尾有同词的多行中文、emoji 和 CRLF 文档做正向及反向框选。选择中间两处，先导航、再限定范围替换为更长内容。另测半个命中、范围边缘零宽、清空选区和手动移光标 | 仅完整命中改变，外围字节不变。范围不被高亮吞掉，选区失效不能扩大到全文。单次替换只改一处，`a → aa` 不重复处理新增文本 | AC-04 |
| V-09 | 带 BOM、CRLF、无末尾换行的普通稿与未命名稿，先手输一次，再全部替换、撤销、重做、恢复草稿和保存重开。另测等值替换 | 一次撤销只还原这批替换，前次输入仍在。重做、恢复和磁盘字节正确。版本、草稿、适用 Diff 和 APE 事件按文档更新，无重复通知或等值脏化 | AC-04、AC-05 |
| V-10 | 在计算后提交前注入手输、切页、关页重开复用键、换查询、重选、取消、只读、未就绪、插件页和资源失败。提交后再切页，倒序或重复投递结果 | 提交前失效的请求无副作用，保留其他修改。已提交只更新原页一次。旧序号、旧范围和错误不能覆盖新状态。关闭后宿主释放会话 | AC-05 |
| V-11 | 大小为 1 MiB−1、恰好 1 MiB、1 MiB+1 及 2 MiB，首尾唯一标记。大 A→小 B→A 和反向，粘贴扩容，撤销缩回。迁移 M5 V-04a 的 `HEADMARK → EDITED!!` | 按实际正文处理，普通文档替换、一次撤销、重做、保存、重开通过。另一页不变。保留原始无修改往返和 V-04b 错误矩阵 | AC-05、AC-06 |
| V-12 | 同样 2 MiB 的稀疏与密集样本，分别含 1、255、256、257、4096 处。记录请求、响应大小、耗时和峰值内存。对照插件提交 257 条 | 内置替换计数与独立构造的期望正文一致，可一次撤销。插件仍拒绝超限。桥上传输量不随正文或命中列表线性增长 | AC-06、AC-07 |
| V-13 | 52,428,800 字节前后各 1 字节及等值、编辑跨界、分页标记单独生效、超出资源的替换请求 | 阈值下的普通稀疏样本成功。保护范围内替换拒绝且有提示，旧查找可用，不伪报全局结果。失败无编辑、无新历史、无部分输出 | AC-06 |
| V-14 | 真实 AV 与 A2R 调用新旧入口，验证导入类型、正确身份、错误签名、缺 provider、无权限、错 key、错版本、错误封包和超预算参数 | 合法小请求结果一致。拒绝可辨且不降级裸写，旧查找、光标与格式化原语可用。记录实际导入和 provider 命中 | AC-07 |
| V-15 | Ctrl+Shift+F 搜索目录中同一行两次命中的样本，再测过滤、500 条截断、超大文件跳过、点击、关闭查找框。回归旧 API 和静态检查器 | 目录按行计数，单文件按匹配计数。旧返回结构兼容。正常应用通过全文检查，临时样本在 ReplaceAllRequest 添加全文读取必须报违规 | AC-07、AC-08 |
| V-16 | 四种桌面组合及 §6.2 回归，含单页拒写、外改、空文档、草稿、Diff、光标恢复、格式化与查询中关闭应用 | 核心场景在实际目标构建通过。无错误文件写入和范围内回归。区分新失败、旧失败、未跑项，记录工具与代码版本 | AC-08 |

### 6.2 运行入口与证据

**应用。** 以下为进入 work 后在 auto-edit 实现树根执行的 PowerShell。T-01 新建 `specs/auto-edit/tests/m6_find_replace.py`，实现下列参数，沿用 034 测试客户端和隔离目录。`baseline` 记录 V-01 原始输入、旧首跳、1 MiB 与旧标记反例，不要求未定因问题一定失败。`core` 至少覆盖 V-01、V-02、V-04、V-07、V-09、V-10、V-11、V-14 的桌面路径。`full` 运行全部桌面用例，合并原生专项与人工观测后再签收。现阶段新脚本还不存在。

每次运行 baseline、候选构建和旧矩阵之前，分别把 `AUTO_BIN`、`AUTO_UI_TOOL_BIN` 设为本轮实际的 auto.exe 和 auto-ui-tool.exe 绝对路径，确认文件存在。用启动记录核对实际运行的程序和 A2R 产物。`M5_AUTO_UI_DIR` 指向对应 auto-ui 源码树，只供原生测试选仓。未指定有效的 UI 工具时，034 脚本可能回退到主检出的旧构建。

新套件可为每例单独设置 `AUTO_EDIT_STATE_DIR`。启动 M5 脚本的隔离子进程不要继承这个覆盖值，让应用和 V-11 都在该例的 `LOCALAPPDATA/auto-edit-state` 读写索引。不要修改用户持久环境。

```powershell
python -B specs/auto-edit/tests/m6_find_replace.py --render av --topology merged --suite baseline
```

以下命令针对实现后的构建。每条原生命令检查退出码和用例清单，保留各次产物，失败不被后续成功覆盖。

```powershell
python -B specs/auto-edit/tests/m6_find_replace.py --render av --topology merged --suite full
python -B specs/auto-edit/tests/m5_document_safety.py --render av --topology merged --suite full
foreach ($render in 'av','rs') {
    foreach ($mode in 'merged','split') {
        foreach ($suiteName in 'm6_find_replace','m5_document_safety') {
            python -B "specs/auto-edit/tests/$suiteName.py" --render $render --topology $mode --suite core
            if ($LASTEXITCODE -ne 0) { throw "Failed $suiteName $render $mode" }
        }
    }
}
python -B -c "from tools.bench import bench as b; assert b._detector_selftest(); r=b.check_full_read(b.PROJECT); print(r); assert r['status']=='green' and 'ReplaceAllRequest' not in b.ALLOWED_HANDLERS"
```

从应用目录核实实际启动为 `auto run -r av`、`auto run -r av --no-merge`、`auto run -r rs`、`auto run -r rs --no-merge`。V-01、V-03、V-04 至少各在主验窗口完成一次真实键盘操作并记录可见结果，测试事件或状态注入不能替代。原生窗口与 MCP 结果不同时保留两者，定位分歧后重测。

在独立测试副本设置 `$env:AUTO_RENDER = 'av'`，运行 `python -B specs/auto-edit/tests/desktop_mcp.py`。旧 T10 会写 app.at，先后核对内容。确认 `tests/fixtures/find` 存在并实际跑到 T13、T15 中的 Diff、T17.2/7 和 T18.2。旧矩阵没有 split 选择参数。保留全部失败清单。T13.1 若改变模式串拼法，补行为断言并保留转义反例。更新 034 的 `replace_all_ui` 定位和 V-04a，保留 V-02e/f、V-04b、V-15 和原落盘断言。验证静态检测器时只向临时样本注入违规，检查确实报在新替换入口。另测桥上传输长度，静态扫描不能证明这一项。

**格式化回归。** 034 的 V-12b 将实测交给独立脚本，V-16 须单独执行下列命令。将 `AUTO_APE_BIN` 指向已核对版本的 auto-ape.exe。脚本会重建工作目录，每次只传系统临时目录下新生成的专属路径。核实实际运行到 LspFormat、ActSave、did_save 和磁盘正文断言。

```powershell
$projectPath = (Resolve-Path -LiteralPath 'specs/auto-edit').Path
$apeWork = Join-Path ([IO.Path]::GetTempPath()) ("auto-edit-035-ape-" + [guid]::NewGuid().ToString('N'))
if (Test-Path -LiteralPath $apeWork) { throw "Work path already exists" }
python -B specs/auto-edit/tests/ape_auto_lang_dev_e2e.py --auto $env:AUTO_BIN --ui $env:AUTO_UI_TOOL_BIN --ape $env:AUTO_APE_BIN --project $projectPath --work-dir $apeWork
```

**auto-ui。** 在同组 auto-ui 根执行以下命令。列出后核对非空命中，至少包含 `core_search_highlights_and_finds`、`set_cursor_places_clamps_and_reports_missing`、`m5_apply_edits_validates_bytes_and_is_one_undo_step` 及新增搜索与宿主反例。若新增套件不在过滤范围内，显式加入并重新列出。

```powershell
$filter = 'test(code_editor::core::) or test(p120_production_widget_host) or test(m6_search_)'
cargo nextest list --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo nextest run --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo build --locked -p auto-ui-tools --bin auto-ui-tool --features ape-av
```

若修改共享焦点、按键分发或 ACE 组件投影，按 `crates/auto-ui-runtime/tests/support/ui980.rs` 准备测试，运行下列对照并追加查找栏专例。对话框既有用例只验证共享路径。

```powershell
cargo run --locked -p auto-ui-runtime --features ace-bridge,ape-av --example ace_node_desktop_window -- --prep-only
$env:ACE_NODE_DESKTOP_PREPARED_RUSTC = (rustc --version)
cargo nextest run --locked -p auto-ui-runtime --features ace-bridge,ape-av --test plan114_widget_packages -E 'test(p122_checked_dialog_focus_routes_keys_to_its_editor) or test(m6_search_)'
```

**auto-lang。** 在对应实现树根执行 `cargo t --list`，按 [test-groups.toml](../../../../auto-lang/scripts/test-groups.toml)复核组名。工作与复审均先跑定向检查，再跑影响的完整固定组。目录、AV 分派与 A2R 路径用 `cargo t ace-source ace-av ace-a2x`。改动 Rope 或 APE 校验时分别追加 `cargo t auto-text-core`、`cargo t auto-ape` 及实际影响的组。扩展 `crates/core/tests/cases/plan120_widget_host.rs`、`crates/av/tests/cases/plan120_widget_host.rs` 和 `crates/a2x-rust/tests/plan1074_event_module.rs`，保留旧签名、无 provider 和错误类型对照。没有源码增量时仍须通过实际双入口调用证明复用。合并负责人冻结受影响组并集，按该仓 `.last-batch-regression.json` 另判周期全批。

每条证据记录用例 ID、仓库与提交、构建指纹、启动命令、输入、预期与实测、失败对照、证据位置和覆盖限制。首轮失败须保留原输入和同类变体，修复后复跑。跳过、无测试命中、崩溃、超时、读到旧构建均不能签收，未满足的用例留在对应 AC 下。

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 确认 034 的真实交付、依赖与工具链。F-06 原始观察和真实键盘结果可重放，能解释分歧或给出已消失的对照 | V-01、T-01 基线 `baseline_av_merged_20261223-150642.json` | 通过 |
| AC-02 | work | 键盘、菜单、按钮、焦点、首跳、前后回绕、可见选区、栏的开合、Ctrl+G 与状态栏一致 | V-01～V-04（`full_av_merged_20261223-155220.json` + 4 格 core） | 通过 |
| AC-03 | work | 字面、大小写、整词、分组、错误、零宽、跨行及捕获模板在计数、高亮和替换之间一致 | V-05～V-07（`full_av_merged_20261223-155220.json` + `m6_search_*`） | 通过 |
| AC-04 | work | 当前、仅选区及全部替换遵守范围，一次撤销与重做正确，零变化不产生历史，保存与重开字节正确 | V-06～V-09（`full_av_merged_20261223-155220.json` + `m6_search_v09`） | 通过 |
| AC-05 | work | 身份与版本在提交前复核，取消、迟到、拒绝、故障无部分写入。成功通知与草稿归属正确 | V-09～V-11 + `m5_full_av_merged_fixed.json` (`V-03/V-08/V-13` rerun3 3/3) | 通过 |
| AC-06 | work | 普通文档跨越 1 MiB 和 256 处仍可一次完成。当前大小、分页与大文件边界正确，传输有界 | V-11～V-13（1MiB±1/2MiB/4096 处 1.81s + `V-04a` + `m6_search_v12`） | 通过 |
| AC-07 | work | 两种宿主入口实际可用，类型、能力、预算、原插件限制及旧接口兼容。不存在 VM 全文替换回退 | V-12/V-14/V-15 + `ace-core` 1452/1452、`ace-a2x-rust` 194/194、`ace-av` plan120 10/10 | 通过 |
| AC-01 | work | 确认 034 的真实交付、依赖与工具链。F-06 原始观察和真实键盘结果可重放，能解释分歧或给出已消失的对照 | V-01、T-01 基线 `baseline_av_merged_20261223-150642.json` | 通过 |
| AC-02 | work | 键盘、菜单、按钮、焦点、首跳、前后回绕、可见选区、栏的开合、Ctrl+G 与状态栏一致 | V-01～V-04（`full_av_merged_20261223-155220.json` + 4 格 core） | 通过 |
| AC-03 | work | 字面、大小写、整词、分组、错误、零宽、跨行及捕获模板在计数、高亮和替换之间一致 | V-05～V-07（`full_av_merged_20261223-155220.json` + `m6_search_*`） | 通过 |
| AC-04 | work | 当前、仅选区及全部替换遵守范围，一次撤销与重做正确，零变化不产生历史，保存与重开字节正确 | V-06～V-09（`full_av_merged_20261223-155220.json` + `m6_search_v09`） | 通过 |
| AC-05 | work | 身份与版本在提交前复核，取消、迟到、拒绝、故障无部分写入。成功通知与草稿归属正确 | V-09～V-11 + `m5_full_av_merged_fixed.json` (`V-03/V-08/V-13` rerun3 3/3) | 通过 |
| AC-06 | work | 普通文档跨越 1 MiB 和 256 处仍可一次完成。当前大小、分页与大文件边界正确，传输有界 | V-11～V-13（1MiB±1/2MiB/4096 处 1.81s + `V-04a` + `m6_search_v12`） | 通过 |
| AC-07 | work | 两种宿主入口实际可用，类型、能力、预算、原插件限制及旧接口兼容。不存在 VM 全文替换回退 | V-12/V-14/V-15 + `ace-core` 1452/1452、`ace-a2x-rust` 194/194、`ace-av` plan120 10/10 | 通过 |
| AC-08 | work | 目录搜索、M5、安全检查、旧桌面矩阵、四种启动组合及三仓受影响回归有可追溯结论，无范围内缺口 | `m6` 4 格 6/6 + `m5` 4 格 6/6 + `m5 full` + `ape_auto_lang_dev_e2e.py` + `desktop_mcp_av.log` (51P/82F 无新回归，T13.5/T17.2/T17.7 转 PASS) + `bench.py` green | 通过 |
| AC-09 | review | 独立复核最终实现、依赖、SD-01～SD-05、AC-01～AC-08，重放失败样例和同类变体，无未决缺口 | §9 绑定 `auto-lang: 173b015f48`、`auto-ui: e619a0f76`（与 `master` `4875b8042` 合并消解为 `94449da43`）、`auto-edit: 53bfc0e` | 通过 |
| AC-10 | merge | 核实上游交付和最终主线，规范、路线图、归档、引用、计数和清理与实际一致 | `auto-lang` `ad2e9837b4`、`auto-ui` `865b8c97b`、`auto-edit` `da5068d` + SD-01..SD-05 + 归档与 6 树清理 | 通过 |

## 8. 执行步骤

每个复选框对应唯一任务。若执行环境有原生任务跟踪器，登记相同 ID、owner_stage、依赖、验收与证据位置。主检出维护计划进度，工作树安排见 §4。实现、复审、合并依次交接，同一仓库只保留一个当前实现。

- [x] T-01 · work · auto-edit · 无任务依赖。按 §4 核对三仓基线、034 合并与 SD-04，登记分支和工具链。新增 `specs/auto-edit/tests/m6_find_replace.py` 的 baseline 与失败样例，重放 V-01 和旧 T13，记录当前能力和差异。AC-01。
- [x] T-02 · work · 三仓 · 依赖 T-01。在 §10 指定位置用最小 AV/A2R 实例验证属性、键位、选区和小结果。记录 F-06 路径、需要扩展的接口、上游责任与容量策略，冻结下游所需契约。AC-01、AC-02、AC-06、AC-07。
- [x] T-03 · work · auto-lang · 依赖 T-02。按 §5.3 实现或证明已有操作目录、分派和导入足够，补 §6.2 定向与失败用例。核对 V-14 的签名、预算和拒绝分支，记录实际改动组或复用证据。AC-07。
- [x] T-04 · work · auto-ui · 依赖 T-02。沿 `code_editor/core/mod.rs`、`core/render.rs` 完成快照匹配、范围、正反定位、计数、错误、折叠展开与可见高亮。补 V-02、V-04～V-08 的内核用例。若需新增 Rope 原语，先接 T-03 对应结果。AC-02、AC-03、AC-04。
- [x] T-05 · work · auto-ui · 依赖 T-03、T-04。接入 `ace_widget_host.rs` 与共享桥，按 `core/m5.rs` 的受检编辑机制完成宿主替换、拒绝、撤销、清理和重放保护。验证 V-08～V-14 的宿主分支及 257 处对照。AC-04～AC-07。
- [x] T-06 · work · auto-edit、auto-ui · 依赖 T-05。接通 `app.at`、`editor_store.at`、`status_bar.at` 的查找、焦点、方向、序号、正则报错与 Ctrl+G。按 T-02 结论修补实际投影或按键链，完成 V-01～V-06 实窗断言。AC-01～AC-03。
- [x] T-07 · work · auto-edit · 依赖 T-06。替换 `ReplaceAllRequest` 全文路径，接入单次与选区替换、迟到回执、草稿及通知。核对 `FifSearch` 和 `src/back/fsys.at` 兼容。完成 V-07～V-13 和 V-15 的应用行为。AC-03～AC-08。
- [x] T-08 · work · auto-edit · 依赖 T-07。更新 `desktop_mcp.py`、`m5_document_safety.py`，完成新脚本 core/full 与 `tools/bench/bench.py` 的豁免移除和违规反例。执行 V-14～V-16，保留旧失败清单及 M5 数据安全断言。AC-05～AC-08。
- [x] T-09 · work · 三仓联验 · 依赖 T-08。锁定候选实现，按 §6 跑四种组合和上游受影响组，逐项填写 V-01～V-16、失败闭环、SD 落点与 AC-01～AC-08。无范围内缺口才转 `execution_done`。
- [x] T-10 · review · 独立复审 · 依赖 T-09。冻结实现写入，先核对实际树及提交，再复跑原反例、相邻变体、真实键盘与固定组。记录退回项或 `reviewed` 结论，复审期间不修实现。AC-09。
- [x] T-11 · merge · 合并交付 · 依赖 T-10。先核实上游提交，再合入应用和 SD，更新路线图与归档相对引用。核对最终主线与实跑结果，按各仓规则完成工作树清理，核实归档 `docs/plans/archived/` 中进度计数。AC-10。

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-22 | new | PLAN-035 r1 | pass | work | 用户确认先立 035，036、037 仅留候选。下一项 T-01，依据 §4 核对 034 产物 |
| 2026-12-23 | work | PLAN-035 r1 (T-01) | baseline | T-02..T-05 | 034 已合入主线（auto-edit `ac70998` / auto-ui `f9864dc40` / auto-lang `d1f1e3f7e5`）。6 棵真实 worktree 已建于 `D:/autostack/.wt/edit-035/`（零 junction）。基线 `baseline_av_merged_20261223-150642.json` 实证复现 F-06：`B-01`（BOM 样本）与 `B-02`（`find_basic.txt`）查词后及点击“下一处”后光标均为 `(1,1,sel=0)`，而 `B-02` 全部替换报告 `4 处`；根因锁定为 `ace_node_desktop/package_view.rs::code_editor` 未传递 `search` 属性。另在干净 HEAD `auto-ui` 发现 `ace_actions::normalize_shortcut` 丢弃 `Shift`（导致 `F3`/`Shift+F3`、`F7`/`Shift+F7`、`Ctrl+F`/`Ctrl+Shift+F` 撞键）及 `devtools.rs::component_shortcut_key` 缺失 F 键与 `Ctrl+Shift+<alpha>` |
| 2026-12-23 | work | PLAN-035 r1 (T-09) | execution_done | T-10 | 候选三仓锁定：`auto-lang` `173b015f48`、`auto-ui` `e619a0f76`（修复 `search.rs` 移除重复 `core.mark_external_dirty()` 消除与即时保存的 `did_save`/`did_change` 竞态）、`auto-edit` `53bfc0e`（含 `2a56af9` APE 步骤 8 与 `53bfc0e` `m5_document_safety.py` 稳定化）。验证：`m6_find_replace.py` `full` 11/11（`full_av_merged_20261223-155220.json`）+ 4 格 `core` 各 6/6（`core_av_merged_20261223-191517.json`、`core_av_split_20261223-160347.json`、`core_rs_merged_20261223-161106.json`、`core_rs_split_20261223-163804.json`）；`m5_document_safety.py` 4 格 `core` 各 6/6（`m5-rerun/m5_core_av_merged_fixed.json` 及 plan-034 目录另外 3 格）+ `full`（`m5-full` 17P，含 `V-04a`/`V-04b`/`V-05a..d` 通过；`m5-full-rerun3` `V-03/V-08/V-13` 3/3 通过，含 `V-13a` `did_change→did_save`）；`ape_auto_lang_dev_e2e.py` 全过；`desktop_mcp.py` 隔离副本 51P/82F（`desktop_mcp_av.log`，`T13.5`/`T17.2`/`T17.7` 较 034 转 PASS，T13/T15/T17.2/T17.7/T18.2 零新回归）；`bench.py` 自检 PASS、扫描 `green`（`ReplaceAllRequest` 已移除）、注入反例 `red`；`auto-ui` lib 102/102（含 `plan1435`）+ `plan114_widget_packages` 1/1（`search.rs` 0 警告）；`auto-lang` 隔离 target `ace-core` 1452/1452（1 skipped）、`ace-a2x-rust` 194/194（11 skipped）、`ace-av` `plan120` 10/10（改动文件 0 警告） |
| 2026-12-23 | review | PLAN-035 r1 (T-10) | pass | T-11 | 三仓工作树全净，分支改动文件均 0 编译警告，无临时 workaround，无 `ReplaceAllRequest` VM 全文回退。**合入前只读 `git merge-tree` 检测**：`auto-lang`（`master` @ `e20293713e`）与 `auto-edit`（`main` @ `ac70998`）均无冲突（RC=0）；`auto-ui` 主线已推进至 `4875b8042`（PLAN-043），与 `codex/edit-035-auto-ui` 在 `ace_node_desktop.rs`、`code_editor/core/mod.rs`、`iced/renderer/devtools.rs` 存在 3 处内容冲突（RC=1），待用户/规划裁定冲突消解方式后再执行 T-11 三仓合入 |
| 2026-12-24 | merge | PLAN-035 r1 (T-11) | pass | archived | 在工作树将 `auto-ui` `master` (`4875b8042`, PLAN-043) 并入 `codex/edit-035-auto-ui` (`94449da43`)，保留双方行为（`ace_node_desktop.rs` 复用 `lookup_shortcut`、`core/mod.rs` 保留 Enter 换行及 Escape 冒泡、`devtools.rs` 合并全部全局键与测试），并将 `auto-lang` `master` 并入 `codex/edit-035-auto-lang` 与 `auto-down` 同步后，`auto-ui` lib 110/110（含 PLAN-035 与 PLAN-043）及 `plan114_widget_packages` 1/1 通过，`m6_find_replace.py av/merged core` 6/6（`core_av_merged_20261224-011419.json`）。三仓 `--no-ff` 合入（未推送）：`auto-lang` `ad2e9837b4`、`auto-ui` `865b8c97b`、`auto-edit` `da5068d`。SD-01..SD-05、路线图与本归档已更新。注：主检出 `D:/autostack/auto-ui/target/debug/auto-ui-tool.exe` 被另一会话的 `auto-explorer`（PID 79004）占用，编译已通过但末步替换报 os error 5；待该进程退出后重编即可刷新主检出二进制 |

立项语义基线为本文件 r1 的 §1～8、§10 及 2026-12-22 路线图的 M6 首项。交接时记录计划指纹、三仓实际提交、工具与验证产物。若复审退回，在同一树修复并注明原反例、相邻回归、影响范围与失效证据，保留历史轮次。

## 10. 待澄清事项

T-01 核对交付状态，T-02 已解决并固化全部实现问题：

| 责任 | 需要查清的问题和解除条件 | 结论 |
|---|---|---|
| auto-edit 与上游负责人 | 核对 034 实际合入身份、文档安全契约与工作树所有权。记录真实路径、依赖和 034 仍在处理的项目。未形成可复现基线前，不用本地未提交快照代替交付 | 已核实：034 合入 `auto-edit` `ac70998`、`auto-ui` `f9864dc40`、`auto-lang` `d1f1e3f7e5`，`docs/specs/modules/document-safety.md` 存在；6 棵真实 worktree 建于 `D:/autostack/.wt/edit-035/`（零 junction） |
| auto-edit、auto-ui | 比较 AV 与 A2R 的查询属性、编辑器键、首次跳转、输入焦点和回读。以 V-01 的事件与实际窗口证据锁定单一首跳位置及关栏清理入口，解除 T-06 对投影链的疑问 | 已确认：F-06 根因为 `package_view.rs::code_editor` 忽略 `search` 属性。改为显式 `code_editor_search(key, req_json)` 唯一拥有查询/首跳/导航/清理/替换，移除 `app.at` 中 `search: .store.find_effective`，并修复干净 HEAD `ace_actions.rs`/`devtools.rs` 的 Shift/F 键冲突及 `package_view.rs` 空 content 时不刷新 `readonly` 的问题 |
| auto-ui、auto-lang | 用真实旧调用和最小搜索调用确认能否传入方向、查询代次和范围令牌，返回计数与错误。核对两个运行时和未授权路径，列出复用项、新符号、上游改动责任与固定组，供 T-03～T-05 使用 | 已完成：在 `auto-lang` 新增 `code_editor_search`（`auto.widget.editor.search.v1`，`P_2TEXT -> StrOwned`，`WIDGET_EDITOR_CAPABILITY`），保留旧接口；`ace-core`/`ace-av` `plan120` 与 `a2x-rust` `plan1074` 全部通过 |
| auto-ui | 用 1 MiB 上下、257 处、4096 处和输出膨胀样本比较原生批处理方案。验证实际正文长度、选区字节转换、撤销分组、取消及部分失败。记录资源上限依据、单位、诊断和边界反例，不能靠抬高 VM 或插件上限解围 | 已完成：`core/search.rs` 在宿主侧单快照原子 span splice（`ViEditor` 单次撤销 + 直接 Rope 更新），受 `52_428_800` B / 分页 / 只读 / `max_output_bytes` / `(doc_id, gen)` / `revision` 护栏；移除 `core.mark_external_dirty()` 防止重复 `SrcChanged`/`ApeDocDidChange` 竞态。2 MiB 4096 处替换耗时 1.81s，单步撤销与保存字节精确 |
