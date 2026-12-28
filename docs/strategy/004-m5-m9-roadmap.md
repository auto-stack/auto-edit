# 004 · AutoEdit M5～M9 路线图

2026-12-28 更新 · 承接[战略 v2 §6](002-north-star-v2.md) 的 M4 和[日常使用评估](003-readiness-assessment.md)。本页维护阶段顺序与进度，执行任务和验收记录归各阶段计划。

**先保护原稿，再把常用编辑、连续编码、工程修改和变更审阅依次做完整。** 用户只打开一份日志时，应当只承担文本编辑器的成本。进入工程后才按需启用任务和语言服务。优先支持 Windows 和 UTF-8，第一种真实工程选 AutoLang。

| 阶段 | 用户要完成的事 | 依赖与状态 |
|---|---|---|
| M5 文件与文档可靠性 | 打开、修改、保存、关闭、重启，原件和草稿都有明确去向 | 已完成（[PLAN-034](../plans/archived/034-m5-document-safety.md)，三仓已合入） |
| M6 日常文本编辑 | 用默认键位连续五个工作日处理日志、配置、笔记和源文件 | [035](../plans/archived/035-m6-find-replace.md)、[036](../plans/archived/036-m6-daily-editing.md) 与 [037](../plans/archived/037-m6-editing-performance.md) 均已合入归档；代码收口完成，五日试用待开展 |
| M7 连续代码编辑 | 在多个文件与视图之间快速定位和修改代码 | [038](../plans/archived/038-m7-command-palette-quick-open.md)、[039](../plans/archived/039-m7-symbols-navigation-history.md)、[040](../plans/archived/040-m7-line-editing-code-structure.md)、[041](../plans/archived/041-m7-shared-document-views.md)、[042](../plans/archived/042-m7-multi-cursor-column-select.md)、[043](../plans/archived/043-m7-dual-pane-session-restore.md) 均已合入归档；剩余 044 连续编码性能与试用（候选）。另有 [APE 默认语言支持](../plans/039-ape-autoparser-default.md) 在并行推进 |
| M8 轻量工程工作台 | 在 AutoEdit 内完成一次真实 AutoLang 工程的修复和验证 | 依赖 M7 的导航、命令和版本规则，候选 |
| M9 大文件与变更审阅 | 审查大体量文件或一批变更，逐块决定如何处理 | 复用 M5 保存、M7 性能基线和 M8 变更来源，候选 |

## 计划状态与执行顺序

**035～043 均已合入归档，M6 代码收口完成、M7 前六项 038～043 已交付。** 五个工作日日常试用（含 V-12 物理微软拼音候选窗与高 DPI 人工核对）待开展；下一步可启动 M7 候选 `044`（连续编码性能与试用）。任何阶段一旦确认原稿或草稿丢失，立即按 P0 处理。

| 顺序 | 计划与状态 | 下一步及交接条件 |
|---|---|---|
| 1 · 已交付 | [036 日常编辑](../plans/archived/036-m6-daily-editing.md) · 已归档，11/11 项完成 | 三仓已合入（`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`）；见[交付报告](../reports/036-m6-daily-editing-report.md)与[复审报告](../reviews/036-m6-daily-editing-review.md)。V-12 物理微软拼音候选窗视觉复核纳入五日试用 |
| 2 · 已交付 | [037 性能](../plans/archived/037-m6-editing-performance.md) · 已归档，11/11 项完成 | 已合入（`auto-ui` `6b3cde565`、`auto-edit` `7e6ffbb`，`auto-lang` 无变更）；1 MiB 逐键复制 `2,097,177→175 B`（11,984×↓）、全文读取 `2→0`、`p95` 5/5 改善（`-32.62ms`），V-11 持续输入落盘与强杀恢复通过，15 套桌面回归全过。详见[交付报告](../reports/037-m6-editing-performance-report.md)与[复审报告](../reviews/037-m6-editing-performance-review.md) |
| 3 · 已交付 | [038 命令面板与快速打开](../plans/archived/038-m7-command-palette-quick-open.md) · 已归档，10/10 项完成 | 三仓已合入（`auto-lang` `f6a74c21a8`、`auto-ui` `2896d12f4`、`auto-edit` `fe76f25`）；四格 M7 矩阵各 5/5、`av/merged full` 8/8、M5/M6 回归与 `check_full_read` 全绿。详见[交付报告](../reports/038-m7-command-palette-quick-open-report.md)与[复审报告](../reviews/038-m7-command-palette-quick-open-review.md) |
| 4 · 已交付 | [039 当前文件符号与导航历史](../plans/archived/039-m7-symbols-navigation-history.md) · 已归档，10/10 项完成 | 两仓已合入（`auto-ui` `a6c0d8753`、`auto-edit` `05c85bd`，`auto-lang` `abffd3a0fc` 零变更）；五格 M7 矩阵 27/27、5 套回归 27/27、`auto-ui-runtime` nextest 126/126 与 `check_full_read` 全绿。详见[交付报告](../reports/039-m7-symbols-navigation-history-report.md)与[复审报告](../reviews/039-m7-symbols-navigation-history-review.md) |
| 5 · 已交付 | [040 行编辑与代码结构操作](../plans/archived/040-m7-line-editing-code-structure.md) · 已归档，10/10 项完成 | 两仓已合入（`auto-ui` `4ef403946`、`auto-edit` `d4ba287`，`auto-lang` `abffd3a0fc` 零变更）；五格 M7 矩阵 27/27、6 套回归 32/32、nextest `132/132`+`58/58` 与 `check_full_read` 全绿。详见[交付报告](../reports/040-m7-line-editing-code-structure-report.md)与[复审报告](../reviews/040-m7-line-editing-code-structure-review.md) |
| 6 · 已交付 | [041 共享文档与独立视图](../plans/archived/041-m7-shared-document-views.md) · 已归档，10/10 项完成 | 两仓已合入（`auto-ui` `c1de06bdd`、`auto-edit` `b7162e6`，`auto-lang` `abffd3a0fc` 零变更）；五格 M7 矩阵 27/27、6 套回归全绿、M5 `core` 5/6（`V-09a` 夹具 `pick=False` 功能断言全过）、nextest `63/63` (`3.604s`) 与 `check_full_read` 全绿。详见[交付报告](../reports/041-m7-shared-document-views-report.md)与[复审报告](../reviews/041-m7-shared-document-views-review.md) |
| 7 · 已交付 | [042 多光标与矩形选区](../plans/archived/042-m7-multi-cursor-column-select.md) · 已归档，10/10 项完成 | 两仓已合入（`auto-ui` `f0a4daad8`、`auto-edit` `6bf4b74`，`auto-lang` `65a33ebc6a` 零变更）；五格 M7 矩阵 27/27、6 套回归全绿（040 V-01 复跑 1/1）、nextest `139/139` + 变基后 `7/7` 与 `check_full_read` 全绿。详见[交付报告](../reports/042-m7-multi-cursor-column-select-report.md)与[复审报告](../reviews/042-m7-multi-cursor-column-select-review.md) |
| 8 · 已交付 | [043 双栏编辑与会话恢复](../plans/archived/043-m7-dual-pane-session-restore.md) · 已归档，10/10 项完成 | 两仓已合入（`auto-ui` `4f4f61818`、`auto-edit` `0a31d52`，`auto-lang` `65a33ebc6a` 零变更）；五格 M7 矩阵 27/27、8 项回归 41/41、变基后 nextest `22/22` (`3.917s`) 与 `check_full_read` 全绿。详见[交付报告](../reports/043-m7-dual-pane-session-restore-report.md)与[复审报告](../reviews/043-m7-dual-pane-session-restore-review.md) |
| 并行 | M6 五日试用 · 待开始 | 基于 036 主线交付即可开始记录（含 V-12 物理微软拼音候选窗与高 DPI 人工核对），037 合入后复测受影响场景。035～037 验收与试用均通过才结束 M6 |
| 并行 · 实施中 | [PLAN-039 默认 APE 与 AutoParser、按需 LSP](../plans/039-ape-autoparser-default.md) · executing | 统一语言发现、实际高亮、语言智能与语言包发行。Linux 候选已做实窗验证，Windows、性能和部分回归待补，尚未合入 |
| 9 · 后续 | 044 → M8 → M9 · 候选 | M7 下一步评估 044（连续编码性能与试用），复用 037 测量工具与 038～043 交付结果。连续编码验收后推进工程工作台，再扩展大文件与变更审阅 |

**暂停**　[029 版本化审阅](../plans/029-l1-versioned-review.md) 保留 T-01（1/7）。其生命周期字段仍为 `executing`，以人工暂停记录为准。实现、准备和上游立项都不排期，迁移完成或进入 M9 均不自动恢复。

**已归档**　[001～028、030～043](../plans/archived/) 共 43 份，历史上两份 033 保留原编号。最近交付的 [034 文档保护](../plans/archived/034-m5-document-safety.md) 为 12/12，[035 查找替换](../plans/archived/035-m6-find-replace.md) 为 11/11，[036 日常编辑](../plans/archived/036-m6-daily-editing.md) 为 11/11，[037 性能](../plans/archived/037-m6-editing-performance.md) 为 11/11，[038 命令面板与快速打开](../plans/archived/038-m7-command-palette-quick-open.md) 为 10/10，[039 当前文件符号与导航历史](../plans/archived/039-m7-symbols-navigation-history.md) 为 10/10，[040 行编辑与代码结构操作](../plans/archived/040-m7-line-editing-code-structure.md) 为 10/10，[041 共享文档与独立视图](../plans/archived/041-m7-shared-document-views.md) 为 10/10，[042 多光标与矩形选区](../plans/archived/042-m7-multi-cursor-column-select.md) 为 10/10，[043 双栏编辑与会话恢复](../plans/archived/043-m7-dual-pane-session-restore.md) 为 10/10，均已合入主线。工作量估算见[评估 §1](003-readiness-assessment.md)。

## M5 · 文件与文档可靠性

**优先级 P0。** 评估 F-01～F-05 均要有修复前的失败样例和修复后的永久回归。首先阻止未加载文档写盘、BOM 多写、冲突覆盖和失败后退出，再完善文件入口、草稿与异常恢复。中文输入的提交、取消和撤销进入本阶段的数据正确性验收。

- **auto-edit** 管理文档身份和激活、读写状态、独立新建、另存、关闭和退出、新旧会话及草稿恢复。文件树、最近文件、搜索、Diff 和插件跳转复用同一文档。
- **auto-ui** 保护仍被持有的正文和历史，衔接官方 FileDialog、真实 IME 输入和有明确结果的保存操作。
- **auto-lang** 复用文本内核的分页写回，在需要处补足普通文件和另存目标的冲突检查、可靠发布，以及 AV/A2R 受检调用。保留现有字节与字符单位契约。

**完成条件**为 [PLAN-034 §7](../plans/archived/034-m5-document-safety.md) 通过（已完成并归档）。普通用户不依赖环境变量即可打开和另存。脏文档不会因新建、切换、拒写、关闭或恢复而静默消失。已确认保存的版本重开后字节正确。之后才用可恢复的真实项目副本试用。

## M6 · 日常文本编辑

### [PLAN-035 · 单文件查找、定位与安全替换](../plans/archived/035-m6-find-replace.md)（已完成并归档）

已按三仓合入交付（`auto-lang` `ad2e9837b4`、`auto-ui` `865b8c97b`、`auto-edit` `da5068d`）。通过宿主受检操作 `code_editor_search` 解决[评估 F-06](003-readiness-assessment.md#L34)，补全前后查找（`F3`/`Shift+F3`）、匹配序号、正则报错、`Escape` 分层消费和 `Ctrl+G` 行列跳转，支持当前命中替换、仅选区替换和 >1 MiB / >256 处普通文档单步撤销全部替换，并移除 `ReplaceAllRequest` 全文读豁免。保留分页保护与跨文件查找，验收见归档计划 §7。

### [PLAN-036 · 日常编辑与桌面交互](../plans/archived/036-m6-daily-editing.md)（已完成并归档）

已按三仓合入交付（`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`）。交付启动优先恢复与单一空稿、标签快捷键/拖动重排/关闭其他/`Ctrl+Shift+T` 重开与最近文件管理、软换行/行号/空白标记/缩进与语言偏好及状态栏真实数据、带写入确认的剪切/粘贴与 IME/鼠标交互修复、50 MiB 分页门槛修复、A2R `rs` 路由修复，并完成旧 `desktop_mcp.py` 迁移。

- **验证结果**：`m6_daily_editing` `av/merged full` 15/15、四组合 `core` 5/5；`m6_find_replace` `av/merged full` 11/11、四组合 `core` 6/6；`m5_document_safety` 可运行项 20/20（`V-01` 继承自 034）、四组合 `core` 6/6；`desktop_mcp.py` 138/139 + `T18` 定向 16/16；`auto-lang`/`auto-ui` 变基后 Rust nextest、`m5_v06_large_file_threshold_matrix` 与 dev 构建全部通过。详见[复审报告](../reviews/036-m6-daily-editing-review.md)与[交付报告](../reports/036-m6-daily-editing-report.md)。
- **保留项**：V-12 物理微软拼音候选窗跟随与高 DPI 视觉确认列入 M6 五日试用人工项；`ape_diff_e2e.py` 的 `m=20` 失败与 035 基线一致。

### [PLAN-037 · 编辑性能与响应性](../plans/archived/037-m6-editing-performance.md)（已完成并归档）

已合入主线交付（`auto-ui` `6b3cde565`、`auto-edit` `7e6ffbb`；`auto-lang` `c468df5149` 零源码变更）。交付 `m6_responsiveness.py` 可重放驱动与门控 `[M6-PERF]` 观测通道，修复 `DraftTick` 持续输入饥饿、实现局部行切片增量与 APE 惰性全文读取并缓存帧探针开关。1 MiB 逐键复制 `2,097,177→175 B`（`full_text_reads` `2→0`、`p95` 5/5 改善 `-32.62ms`），10 MiB `20,971,545→175 B`，V-11 与 15 套桌面回归全过；~4 Hz 空闲重绘与 10 MiB 剩余整形提交耗时（约 955ms）记为 M7 后续线索。详见[复审报告](../reviews/037-m6-editing-performance-review.md)与[交付报告](../reports/037-m6-editing-performance-report.md)。

### M6 完成条件

035～037 各自按计划验收。036 交付后即可开始收集试用记录，037 交付后对受影响场景复测。用默认键位在日志、配置、中文笔记和源文件上完成查找、替换、撤销、恢复和另存。连续 5 个工作日记录构建、任务、中断原因和是否切回其他工具。基础操作中断要能复现、修复并通过复测。发现数据损坏立即按 M5 级别处理。五日试用单独验收，计划归档不自动结束 M6。

## M7 · 连续代码编辑

**目标**是用键盘找到文件和函数，改动多处代码，在两个位置对照检查，撤销一批修改后继续工作。优先打通第一条路径，先做命令面板和快速打开，再接符号导航。分屏先验证同一文档能否安全地由两个视图使用。

以下 038～044 是 **7 个候选项的讨论编号**，不占用三仓计划号，不代表已立项或承诺排期。正式立项前按 M6 最终交付和各仓在途工作重新核对。038～043 已交付，下一步 044 推进连续编码性能与试用。 此处的 039 指已归档的符号导航，另见并行的 [039 默认语言支持](../plans/039-ape-autoparser-default.md)。

| 候选 | 可独立验收的结果 | 主要依赖 |
|---|---|---|
| [038 命令面板与快速打开](../plans/archived/038-m7-command-palette-quick-open.md)（已交付） | 不展开文件树就能找到文件并执行命令 | 036 键位、焦点和统一激活 |
| [039 当前文件符号与导航历史](../plans/archived/039-m7-symbols-navigation-history.md)（已交付） | 从 A 跳到 B 的函数，再准确退回 A | 038 的列表交互、035 的坐标与定位 |
| [040 行编辑与代码结构操作](../plans/archived/040-m7-line-editing-code-structure.md)（已交付） | 用键盘改动一组代码行并按光标折叠 | 036 缩进与语言、038 命令入口 |
| [041 共享文档与独立视图](../plans/archived/041-m7-shared-document-views.md)（已交付） | 用两个最小视图验证同一正文、同一撤销历史 | 034 文档寿命、035 查找状态、036 标签身份、037 基线 |
| [042 多光标与矩形选区](../plans/archived/042-m7-multi-cursor-column-select.md)（已交付） | 一次改动多处并一次撤销 | 035 匹配、040 行命令、041 视图状态 |
| [043 双栏编辑与会话恢复](../plans/archived/043-m7-dual-pane-session-restore.md)（已交付） | 并排编辑、切焦点、关闭与重开 | 036 关闭流程、039 导航、041 共享文档，联验接入 042 |
| 044 连续编码性能与试用 | 量化多视图代价，完成一周真实编码验证 | 037 测量工具及 038～043 的交付结果 |

### [PLAN-038 · 命令面板与快速打开](../plans/archived/038-m7-command-palette-quick-open.md)（已完成并归档）

已按三仓合入交付（`auto-lang` `f6a74c21a8`、`auto-ui` `2896d12f4`、`auto-edit` `fe76f25`）。交付 `Ctrl+Shift+P` 命令面板（36 条命令 `local` 权威权限复核）与 `Ctrl+P` 快速打开（`provided` 三组去重合并、同名目录消歧、陈旧结果防护、有界 `GET /api/quick_open_files` 端点与截断提示），条件挂载官方 `CommandPalette` 避免关闭态子定时器空转。修复 `auto-lang` 同级 handler 互调覆盖 outbound 队列根因缺陷及 `auto-ui` 在途根转发帧修订号同步与模态 `.key_*` 键路由。四格 M7 矩阵各 5/5、`av/merged full` 8/8、M5/M6 回归与 `check_full_read` 全绿。详见[复审报告](../reviews/038-m7-command-palette-quick-open-review.md)与[交付报告](../reports/038-m7-command-palette-quick-open-report.md)。

### [PLAN-039 · 当前文件符号与导航历史](../plans/archived/039-m7-symbols-navigation-history.md)（已完成并归档）

已按两仓合入交付（`auto-ui` `a6c0d8753`、`auto-edit` `05c85bd`；`auto-lang` `abffd3a0fc` 零变更）。交付 `Ctrl+Shift+O` 当前文件符号跳转（APE 大纲优先、内置结构提取兜底、嵌套与同名消歧、折叠自动展开、修订重定位与已删除拒绝）、统一坐标单位 `line_1_unicode_scalar_col_1_utf8_byte`、以及串联 7 个显式跳转入口的前进/后退历史栈（`Alt+ArrowLeft` / `Alt+ArrowRight`，上限各 100）。修复 `EditorKey::Enter` 未递增文档修订、拆分互斥条件挂载的 `PaletteInvoke`/`PaletteInvokeNav` 消除 ~17s 首帧懒编译停顿，并同步提交符号跳转历史。五格 M7 矩阵 27/27、5 套回归 27/27、`auto-ui-runtime` nextest 126/126 与 `check_full_read` 全绿。详见[复审报告](../reviews/039-m7-symbols-navigation-history-review.md)与[交付报告](../reports/039-m7-symbols-navigation-history-report.md)。

### [PLAN-040 · 行编辑与代码结构操作](../plans/archived/040-m7-line-editing-code-structure.md)（已完成并归档）

已按两仓合入交付（`auto-ui` `4ef403946`、`auto-edit` `d4ba287`；`auto-lang` `abffd3a0fc` 零变更）。交付 9 项键盘可达命令（`Ctrl+/` 行注释、`Ctrl+]`/`Ctrl+[` 缩进与反缩进、`Alt+ArrowUp`/`Alt+ArrowDown` 移动行、`Alt+Shift+ArrowDown` 向下复制行、`Ctrl+Shift+\` 语法感知括号跳转、`Ctrl+Shift+[`/`Ctrl+Shift+]` 按光标最内层折叠与展开），兼容旧 `ActFold` 并在查找命中隐藏块时刷新 `fold_hidden`。修复 `ace_actions.rs` 反斜杠转义解析并拆分 `StructOp` 内 `} else if` 规避 `ace_source_prep.rs` 吞没多行块。五格 M7 矩阵 27/27、6 套回归 32/32、nextest `132/132`+`58/58` 与 `check_full_read` 全绿。详见[复审报告](../reviews/040-m7-line-editing-code-structure-review.md)与[交付报告](../reports/040-m7-line-editing-code-structure-report.md)。

### [PLAN-041 · 共享文档与独立视图](../plans/archived/041-m7-shared-document-views.md)（已完成并归档）

已按两仓合入交付（`auto-ui` `c1de06bdd`、`auto-edit` `b7162e6`；`auto-lang` `abffd3a0fc` 零变更）。交付 `SharedDoc` 文档/视图解耦、`view_bind`/`view_unbind`/`view_state`/`view_deltas`/`view_focus` 宿主协议、`Ctrl+\`/`F6`/命令面板双视图挂载与路由、`CloseTab` 副视图升格、统一跨视图撤销/重做（含绑定前单视图历史与 CRLF 保真）、`RELEASED_VIEW_IDS` 永久拒收与规范 `doc_key` APE 去重。五格 M7 矩阵 27/27、6 套回归全绿、M5 `core` 5/6（`V-09a` 夹具 `pick=False` 功能断言全过）、nextest `63/63`（`3.604s`）与 `check_full_read` 全绿。详见[复审报告](../reviews/041-m7-shared-document-views-review.md)与[交付报告](../reports/041-m7-shared-document-views-report.md)。

### [PLAN-042 · 多光标与矩形选区](../plans/archived/042-m7-multi-cursor-column-select.md)（已完成并归档）

已按两仓合入交付（`auto-ui` `f0a4daad8`、`auto-edit` `6bf4b74`；`auto-lang` `65a33ebc6a` 零变更）。交付 `MultiCursorState` 与视觉列矩形选区（Tab/CJK/Emoji/短行对齐且不切分 UTF-8）、9 项 `edit.mc-*` 动作/菜单/命令面板队列、单事务原子批量编辑与单步撤销/重做（含单视图 CRLF 行尾保真修复）、多行粘贴分配/复用与剪切确认、IME 主选区单次提交、`SharedDoc` 仅同步正文与跨视图单步撤销、保留 `Ctrl+D` 切页与 `Escape` 分层退出及状态栏 `N 光标`。五格 M7 矩阵 27/27、6 套回归全绿（040 V-01 复跑 1/1）、nextest `139/139` + 变基后 `7/7` 与 `check_full_read` 全绿。详见[复审报告](../reviews/042-m7-multi-cursor-column-select-review.md)与[交付报告](../reports/042-m7-multi-cursor-column-select-report.md)。

### [PLAN-043 · 双栏编辑与会话恢复](../plans/archived/043-m7-dual-pane-session-restore.md)（已完成并归档）

已按两仓合入交付（`auto-ui` `4f4f61818`、`auto-edit` `0a31d52`；`auto-lang` `65a33ebc6a` 零变更）。交付原生根视图双栏编辑组、按组标签条、键盘切焦（`Ctrl+1`/`Ctrl+2`/`F6`）与移页（`Ctrl+Alt+ArrowLeft/Right`）、`w-3/10`..`w-7/10` 动态调宽、合并与关闭右栏保护（兼容 PLAN-041 V-04 升格）、组内“关闭其他”、命令面板 `pal_queued_action` / `PaletteDispatchViewDiff` 预算分拆、以及向后兼容的 `auto-edit-session.json` `split` 会话持久化与每栏光标恢复。五格 M7 矩阵 27/27、8 项回归 41/41、变基后 nextest `22/22`（`3.917s`）与 `check_full_read` 全绿。详见[复审报告](../reviews/043-m7-dual-pane-session-restore-review.md)与[交付报告](../reports/043-m7-dual-pane-session-restore-report.md)。

### 候选 044 · 连续编码性能与试用

- **auto-edit** 复用 037 工具，对照单栏、双栏同文、双栏异文，加入快速打开、跳转历史、多光标、语法着色、插件开关和备份重叠。**auto-ui** 记录输入到显示 P50/P95、真实滚动、重排与绘制、视图释放和峰值内存。**auto-lang** 按证据检查 Rope 快照、增量分发与 APE 消费成本。先定位瓶颈再改对应层。
- **候选验收**  在固定构建、机器和样本下复测。可比项沿用 037 的阈值，新增场景先冻结测法和预算。保留最长停顿和同文双栏的内存差异，检查是否重复复制全文、重复启动语言服务或遗漏通知。关闭插件时不启动语言服务。

### 实施顺序与 M7 完成条件

**单线执行建议为 038 → 039 → 040 → 041 → 042 → 043 → 044。** 有并行能力时，按下列依赖安排。各项立项时再确认 auto-ui、auto-lang 是否需要独立计划。

1. 038 先交付命令与列表入口。039 和 040 都依赖 038，彼此可并行，统一登记键位和命令。
2. 041 可先用独立样例验证双视图共享正文与撤销。等 037 固定基线并移交编辑内核后，再改共享实现。
3. 040、041 交付后推进 042。039、041 交付后可准备 043 的双栏布局和会话恢复。两项共用的视图、按键和撤销逻辑先由 042 交付，043 接入多选后联验。
4. 044 复用 037 的测量工具，等 038～043 交付后做四组合回归和一周连续编码试用。

普通 UTF-8 文档先通过 Windows AV、A2R 各自的 merged 与 split 核心回归。只读、大文件和分页模式保留已有保护，不支持的操作给出明确提示。完整跨页批量编辑留给 M9。

> 从当前工作区快速打开深层文件 → 跳到目标符号并返回 → 调整一段代码 → 双栏对照 → 批量修改 → 在另一栏撤销并检查 → 保存、关闭、重启。

在实际工程副本上连续一周完成上述工作流，记录退回其他工具的原因。键盘应能完成核心操作，数据损坏按 P0 处理。功能中断和性能退化须修复并复测，试用结果与各项代码交付分别记录。

## M8 · 轻量工程工作台

先支持任意目录和最近工程，树按需展开、刷新。跨文件查找独立输入，支持排除规则、取消和命中预览。搜索、诊断、定义、引用与 Diff 共用路径和行列定位。把[已有 APE 能力](../designs/003-ape-lightweight-ide-extensions.md)接入可发现的命令，按需运行真实任务和语言服务。Git 先提供变更列表与相对 HEAD 的差异，再评估分块暂存和回退。终端先支持在项目目录打开外部终端。

**完成条件**为在 AutoEdit 工程副本上只用普通菜单、键盘、鼠标和实际工具链完成下列操作。模拟语言服务器继续承担确定性回归。

> 打开目录 → Ctrl+P 打开文件 → 跨文件搜索并跳至第二处命中 → F12 看定义并返回 → 修改、格式化并保存 → 运行 auto check → 点击第二条诊断 → 修复并复跑 → 查看 Git Diff。

## M9 · 大文件与变更审阅

大文件的基本保存安全由 M5 验收，本阶段扩展可操作规模和审阅能力。

- 100 MiB 和 1 GiB 文件在首、中、尾各放不同标记。通过滚动、拖动、Ctrl+End、跨页搜索定位，真实修改后撤销、再修改、保存并重开。逐段对比未改区域，记录峰值内存与定位耗时。
- 复用[文件与目录 Diff](../specs/modules/diff-view.md)及[结构化比较设计](../designs/004-ape-diff-extensions.md)。明确截断、过滤和降级范围。对代表性 JSON、TOML、CSV 和普通文本，验证并排、内联与编辑后重比的一致性。
- 对外部工具或 Agent 的候选修改，探索按块接受、拒绝、修改后接受与撤销。版本变化时禁止把旧候选写入新正文。该方向与 L1 的边界需在立项前重核。

**完成条件**为大文件能够定位、编辑、保存、重开，审阅时用户能确认哪些差异已显示、忽略或实际写入。外部提案部分须在获得对应授权后独立验收。暂停的 PLAN-029 保持原状，本路线图不恢复其工作。

## 交付约束

沿用战略 v2 的轻量、单写者和被外部工具驱动原则。已有 APE 用来按需接入能力，新增插件市场、常驻重型服务、多人协作和内置 Agent 不在本轮范围。GBK、UTF-16 读写等待实际需求。旧性能记录与当前实测分别列示。每阶段以对应计划的验收结果和用户实际任务更新进度，未执行项保留待验状态。
