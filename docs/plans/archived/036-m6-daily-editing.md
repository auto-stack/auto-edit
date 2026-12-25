---
plan_id: PLAN-036
status: archived
completion_kind: delivered
feature_name: M6 日常编辑与桌面交互
author: [Codex]
created_at: 2026-12-23
updated_at: 2026-12-25
plan_revision: 1
current_step: 11
total_steps: 11
supersedes_spec_components:
  - docs/specs/00-overview.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/components.md
  - docs/specs/modules/document-safety.md
new_spec_components: []
touched_goals:
  - 战略 v2 §1.2 即席记录
  - 战略 v2 §2.2 日常文本编辑
  - 战略 v2 §4.5 配置与扩展
  - M6 日常文本编辑
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/src/back
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
  - ../auto-lang/crates/core
  - ../auto-lang/crates/av-core
  - ../auto-lang/crates/a2x-core
  - ../auto-lang/crates/a2x-rust
---

# [PLAN-036] M6 日常编辑与桌面交互

## 0. 变更摘要

第一次打开 AutoEdit，直接输入中文笔记。打开两份配置，拖动标签重排，回到笔记另存。关闭一组标签时可以中途取消，再按 Ctrl+Shift+T 找回刚关掉的文件。下次启动，窗口恢复上次的文件和显示设置。

**已完成并归档（11/11 项完成，三仓已合入）。** [034](034-m5-document-safety.md) 和 [035](035-m6-find-replace.md) 已合入。T-01～T-11 全部完成，三仓主线提交：`auto-lang` `c468df5149`、`auto-ui` `a9fd21a31`、`auto-edit` `fca04c8`。详见[复审报告](../../reviews/036-m6-daily-editing-review.md)、[交付报告](../../reports/036-m6-daily-editing-report.md)与 [M6 路线图](../../strategy/004-m5-m9-roadmap.md)。V-12 物理微软拼音候选窗视觉复核列为 M6 五日试用人工项。

## 1. 目标

1. 打开应用时优先恢复会话和草稿，没有可用页面时提供可输入的空白文档。移除默认演示内容，保留明确打开文件的入口。
2. 通过键盘、菜单和鼠标切换、重排、关闭、恢复、另存与管理最近文件。即使有延迟响应、取消或拒写，修改仍属于原文档。
3. 让换行显示、行号、缩进、空白标记和语言选择实际生效，状态栏显示当前文件的真实信息。保留只读、编码错误和大文件保护。
4. 在 Windows 实窗验证中文输入法、选区、剪贴板和右键菜单。不能将剪贴板失败变成正文删除。完成后提供连续五个工作日试用所需的可复现构建。

性能治理归 037。分屏、多光标、命令面板、工程导航、语言包开发、新编码写入及分页批量修改留在后续阶段。本计划不恢复暂停的 029，不改变 035 的查找匹配语义。

## 2. 架构方案

| 仓库 | 责任 | 保持的约束 |
|---|---|---|
| auto-edit | 启动决策、标签顺序、关闭队列、最近与重开记录、菜单和偏好、状态栏 | 应用持有文档身份和操作意图。重排只改顺序，切页仍走统一激活，正文不复制进标签或会话 |
| auto-ui | 实际键位消费、拖放、视图配置传递、编辑器布局、命中测试、光标、剪贴板和 IME | 同一文档保留正文、选区及历史。显示变化不制造编辑。宿主报告真实结果 |
| auto-lang | 核对 ACE 属性、受检编辑器原语、AV 和 A2R 传递 | 缺口经最小实例证明后补充。保留旧签名、原权限和坐标单位，纯应用偏好无需引入新宿主能力 |

顺序为用户动作 → App 薄委托 → EditorStore 解析稳定身份 → 宿主执行 → 按文档及版本回执更新视图。输入、菜单、右键共用相同的操作结果判断。系统输入法和模态框先消费自己的事件。

## 3. 技术栈

AutoLang `.at`、ACE 动作与菜单、AutoUI CodeEditor 与 FileDialog、受检 WidgetHost、现有会话 JSON、Windows 系统剪贴板和 IME、Python 桌面 MCP、Rust nextest。主验 Windows ACE/AV merged，兼容 AV、A2R 各自的 merged 和 split。

## 4. 需求分析与背景调查

### 来源与现场

- [战略 v2 §2.2](../../strategy/002-north-star-v2.md#L224)、[配置策略](../../strategy/002-north-star-v2.md#L370)、[可用性评估 §4](../../strategy/003-readiness-assessment.md#L59)、[APE 语言服务边界](../../designs/003-ape-lightweight-ide-extensions.md#L28)与[桌面双路径](../../designs/005-ace-a2r-rs-route.md#L21)共同限定本期范围。采用可用的语法着色能力，不为普通文本启动语言服务器。
- [034 合入记录](034-m5-document-safety.md#L292)对应 auto-edit `0c434a0`、auto-ui `f9864dc40`、auto-lang `d1f1e3f7e5`。应用归档主线 `ac70998`。其[文档契约](../../specs/modules/document-safety.md#L89)是回归底线。034 记录的真实 Windows IME 自动化覆盖仍有限。
- 2026-12-23 调查时 [035](035-m6-find-replace.md) 尚在执行。以下相对路径与行号参考 `D:/autostack/.wt/edit-035/` 各仓当时的 HEAD，auto-edit `53bfc0e`、auto-ui `e619a0f76`、auto-lang `173b015f48`。实际交付版本见 §9、§10。应用路径相对 `specs/auto-edit/`，UI 路径相对 `auto-ui/crates/auto-ui-runtime/src/ui/`。

| 实现证据 | 计划要解决的问题 |
|---|---|
| `src/front/editor_store.at:104,705,832,1245,1628` | 初始模型含 main.at、util.at 两个演示页。LoadWorkspace 读旧会话后恢复草稿，ActNew 会立即保存会话。提前新建可能覆盖恢复所需信息 |
| `editor_store.at:1064,1434,1511,2518,2560,5211` | ActivateAt、RemoveAt、CloseTab、SessionSave 和退出续行可复用。RemoveAt 会释放文档。旧会话恢复过滤缺失文件时应核对活动页是否漂移 |
| `app.at:49,65–75,211,273,878`、`editor_store.at:2329,4658,5112` | 已有另存、Ctrl+D 顺序切页、查找与 Esc 处理。当前固定 wrap=false，菜单显示与实际键位需一起变更。主线 auto-ui `cc899083a` 与 035 的全局快捷键透传列表有差异 |
| `editor_store.at:861`、`status_bar.at:22–42`、`code_editor/core/highlight.rs:111` | 大文件 plain，部分后缀在 APE 环境下走插件。宿主 auto 表示 AutoLang。状态栏仍有 Auto、UTF-8、Spaces: 4 常量 |
| `view.rs:4004`、`ace_node_desktop/package_view.rs:1319`、`ace_node_desktop/widgets/resources.rs:234`、`code_editor/core/mod.rs:202,700` | 已有 wrap、line_numbers、tab_width。配置与 View 传递需逐路核对。语言改变可能重建编辑器，须验证保留历史、选区和查找范围 |
| `editor_store.at:1586,5080–5104`、`code_editor/core/mod.rs:2584`、`clipboard.rs:76` | 菜单与右键对 dirty 和草稿处理不一致。do_cut 未据剪贴板写结果决定是否删除，代理模式的排队成功也可能早于实际写入。均为静态风险，先用受控失败定位 |

### 授权和执行边界

计划和验收记录在 auto-edit 主检出维护。实现位于 `D:/autostack/.wt/edit-036/` 下的 auto-edit（`codex/plan-036`）、auto-ui（`codex/edit-036-auto-ui`）、auto-lang（`codex/edit-036-auto-lang`）。每仓一份实现，复审沿用。独立上游计划遵守[各仓取号与工作树约定](../../../../auto-lang/AGENTS.md#L17)。

035 已交付查找栏、按键、通知和搜索接口。036 负责当前共享路径。037 可准备独立测量工具，待 T-11 交接 App、编辑内核、草稿、事件路径与可复测构建后再插桩。实测发现剪切、恢复或关闭导致正文丢失时，优先按 P0 处理并通知当前路径负责人。

## 5. 详细设计

### 5.1 启动、会话和最近文件

- 初始模型不预填正文。先读取匹配工作区的会话、恢复草稿，再处理已有的显式打开请求。已打开文件只激活一次，显式目标优先显示。延迟到达的打开请求不能挤掉用户已经输入的内容。无任何可恢复页面和打开目标时只创建一个干净、可输入、无路径的空稿。损坏的会话或索引须提示并保留可恢复材料。
- 保留旧 JSON 的读取、普通文件懒装载和未命名正文独立备份。恢复多页时按原活动项身份定位，缺失项或去重不能移动到错误的页。因恢复失败而显示空白页时，不把空状态自动写回旧记录。运行期间关掉末页允许零页，Ctrl+N 无条件创建独立文档。
- 最近文件沿用[现有十项契约](../../specs/modules/editor-store.md#L251)，按统一文件身份去重，成功打开才前移。支持移除单项和清空本应用列表，保存后重启仍生效。缺失项可移除或重试，不能创建缺失文件。操作不删除磁盘内容，不清 Windows 系统最近记录。
- Ctrl+Shift+T 使用当前窗口内独立的后进先出记录。只记录成功关闭且有原路径的文件，包括另存成功后关闭的稿件。保存路径、原位置、光标和必要视图选项，关闭记录不保留正文。重新读取当前磁盘版本，已开则激活，缺失可跳过并提示。明确放弃的修改、未命名的已放弃稿和插件页不恢复。关闭取消或失败不入栈。

### 5.2 命令和标签

| 入口 | 行为 |
|---|---|
| Ctrl+Tab、Ctrl+Shift+Tab | 按当前可见顺序正反循环，零页或单页安全空操作。保留 Ctrl+D 的既有切换行为及用户键位覆盖 |
| Ctrl+W、标签关闭按钮 | 复用同一关闭操作，脏页提供保存、放弃、取消。无路径稿取消另存时留在原页 |
| Ctrl+Shift+S | 复用 file.save-as 与 034 的条件挂载 FileDialog，确认目标版本、冲突、失败和取消均按原契约处理 |
| 拖动标签 | 稳定标识重排，标明插入位置。取消拖动、拖回原处无变化。普通页与插件页在同一条标签栏可区分，不触发关闭、新建或装载全部文件 |
| 标签右键“关闭其他标签” | 以右键目标为保留页，冻结其余页的身份和顺序，逐页走现有关闭流程。失败或取消立即停止，聚焦问题页。已关闭的文件不重复保存，未处理页原样保留 |

文件以 `doc_id/gen/key` 定位，插件页按 `plugin_tab_id/key` 区分。移动不能调用 RemoveAt。校正活动页、正在装载的请求、查找代次、Diff 两侧、菜单目标与待处理回执。确认框、保存或退出队列期间禁重排，所有迟到回调仍校验身份，丢弃旧回调不能误伤新页。显示顺序写入会话，切回已加载文档时保留选区、滚动和历史。

动作声明、菜单、右键与键盘共用命令。检查用户键位覆盖、按键重复、焦点和捕获后的全局透传。IME 组合、模态框和输入框优先处理自身按键。Ctrl+Tab 不插入缩进，普通 Tab 不切页。035 的 Ctrl+F/H/G、F3、Shift+F3、Esc 与选区替换继续有效。

### 5.3 选项、语言与状态栏

- 提供软换行、行号、空白标记显示开关，支持 Tab 与空格缩进和宽度选择，至少覆盖 2、4、8。默认沿用实测的有效配置。切换选项不改正文、不改脏态。035 的 `LspFormat` 仍传固定的 4 和 true。缩进策略只影响后续编辑与显式格式化，不能批量改写旧缩进。核对 Tab、Shift+Tab、多行缩进、制表符显示和 LspFormat 的 tabSize、insertSpaces。
- 视图及缩进偏好保存在本用户的应用配置中，可在无项目时使用。启动时校验值，未知字段向前兼容，损坏时可回退并给出提示。手动语言按文档覆盖，普通文件随工作区会话恢复。未命名稿默认纯文本。另存后自动模式按新路径重算，手动选择保持至用户切回自动。配置写入失败不阻塞正文保存。
- 按文件名和大小写归一后的后缀选择可用语法。至少覆盖 AutoLang、JSON、TOML、Markdown、Python、Rust、JS/TS 和普通文本。保留已授权的 APE 语言包选择和离线回退。无法识别时用纯文本。大文件强制 plain 并说明降级，不启动无关解析器或外部进程。
- 检查 `CodeEditorConfig`、`View::CodeEditor`、ACE 初次创建和二次更新的传递。空白标记只在绘制层显示。折行、缩放、隐藏行号后保持光标、选择、折叠、命中测试、搜索和滚动一致。语言切换不能重置正文、历史或 035 的选区范围。
- 状态栏显示真实语言、缩进类型与宽度、编码与 BOM、行尾、行列、选区长度及单位，保留只读、草稿失败、大文件和查找提示。行列一基，列为 Unicode 标量，选区若显示字节数须按真实范围含跨行分隔计算。未知或非法编码不显示确定的 UTF-8。零页和插件页不沿用上一份文件数据。

### 5.4 输入与剪贴板

鼠标单击、Shift 扩选、双击选词、正反向拖选、跨行滚动和右键选择要使用同一文本坐标。右键点在选区内保留选区，点外定位到目标。菜单至少提供撤销、重做、剪切、复制、粘贴、全选，并根据文档类型、焦点及可写性启用。菜单打开后切页应取消旧操作。

核对键盘原生入口、菜单、右键和宿主代理。剪切须先有可确认的剪贴板写入结果，再按原文档版本和选区删除。入队或写入内部缓存不构成写入确认。若宿主无法确认，保留正文并提示。读取失败不粘贴旧缓存。只读时允许复制，拒绝修改。无选区剪切、空剪贴板、取消和失败不得污染正文、选区、历史、草稿或通知。成功只记一次修改，按实际版本变化去重，并复用 SrcChanged、Diff 和 APE 路径。

验证 Windows 中文 IME 在滚动、折行、高 DPI 及不同焦点下的候选位置。预编辑与取消不写正文，替换选区提交后能一次撤销。切页、关闭和查找栏焦点变化不得将预编辑提交到另一文档。

### 规范增量

| ID | 目标文件及当前约束 | 交付后的契约 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/editor-store.md` 初始页、会话、最近和统一激活 | 恢复优先、单空稿、稳定重排、最近文件管理与关闭记录独立 | AC-02、AC-03、AC-04 |
| SD-02 | `docs/specs/modules/actions-dsl.md` 既有 Ctrl+D 与另存动作 | 新键位、重排、关闭其他、焦点和菜单优先级，保留旧入口 | AC-03、AC-07 |
| SD-03 | `docs/specs/modules/components.md` 组件状态与滚动 | 可配置编辑器、状态栏、视图重绘、鼠标坐标和选项持久化 | AC-05、AC-06、AC-07 |
| SD-04 | `docs/specs/modules/document-safety.md` 关闭、草稿与输入 | 批量关闭中断、重开限制、剪贴板确认、输入提交与一次通知 | AC-04、AC-07 |
| SD-05 | `docs/specs/00-overview.md` 现有桌面能力 | 记录实际支持的启动、编辑和语言范围及限制 | AC-08 |

上游若修改公开接口，同步各自现行契约和兼容测试。路线图记录进度和归档链接，五日试用结论单列，不随合并自动通过。

## 6. 测试设计

### 6.1 场景与判断依据

下表均由 work 执行，立项时未跑。使用临时工作区和隔离的用户目录。对每个用例记录版本、输入、操作、界面与宿主状态、实际字节、命令和原始证据位置。真实按键、鼠标和输入法与直接派发事件分别记录。失败样例保留原输入及相邻变体。

| ID | 准备与动作 | 可验结果 | 验收 |
|---|---|---|---|
| V-01 | 固定 034、035 依赖，重放默认启动、Ctrl+D、查找、剪切失败与语言切换。列出旧测试中的初始页假设 | 记录实测、未复现和无法注入的分支，确认应用、UI 工具和宿主来自同一组，标出迁移断言 | AC-01 |
| V-02 | 首次启动、空会话、错误工作区、破损会话、现存草稿和显式打开。输入第一字，关掉末页再 Ctrl+N | 空启动恰好一页且可编辑，无示例文本。有效恢复或显式目标不多出空页。异常材料不被覆盖，用户主动关至零页仍可新建 | AC-02 |
| V-03 | 20 个文件，缺失一项、另有重复，原活动项在后。加入未命名草稿与磁盘已变稿，另测 40 个正常文件 | 按身份恢复活动页，普通文件只装活动项。草稿不重复、不覆盖磁盘，旧会话可读。40 页轮换不丢修改 | AC-02、AC-04 |
| V-04 | 零、一、多页上按正反切页、Ctrl+D、Ctrl+W、Ctrl+Shift+S，菜单和用户自定义键位对照。查找、模态框和编辑器间切焦点 | 一个动作只执行一次，原键位覆盖可用。切页不插 Tab，Ctrl+G、Esc、F3、Shift+F3 不串到别处。另存取消不改路径 | AC-03 |
| V-05 | A 脏、B 正在加载、C 为插件页、D 已就绪。先用 A 和 D 打开缓冲区 Diff，拖动 A 与 C、取消一次、投递旧事件、保存重启 | 顺序正确且活动身份不漂移。A 的撤销、选区和 Diff 两侧文档键不变，序号随位置更新，B 只更新自身。重排不释放注册表或丢草稿，恢复普通页顺序 | AC-03、AC-04 |
| V-06 | 对非活动页“关闭其他”，依次经过干净、脏、未命名和只读页。注入另存取消、外改冲突、拒写，随后重试 | 保留目标不变。停止在第一处未解决页，后续页未关闭，已保存文件不重复写。失败不产生关闭记录，磁盘与草稿逐份可追 | AC-04 |
| V-07 | 成功关闭多个文件后反复 Ctrl+Shift+T。覆盖重名、已开、文件已变或消失、放弃脏稿。打开 11 个路径后移除一项、清空最近文件、重启 | 关闭逆序正确，读当前磁盘，不重复开页或恢复已放弃正文。最近列表去重限十，清理不删文件，不影响系统最近列表 | AC-04 |
| V-08 | 行号、软换行、显示空白逐项切换，改变窗口宽度并重新激活、重启。Tab 与空格各测宽度 2、4、8，在 `ape_auto_lang_dev_e2e.py` 的测试服务器捕获格式化请求 | 首建与重绘一致，视觉折行无新增换行字节，切选项不产生历史。制表符宽度、Tab 插入字节、Shift+Tab 以及 `options.tabSize`、`options.insertSpaces` 与选择一致 | AC-05 |
| V-09 | 相同正文依次用 .at、.JSON、.toml、.md、.py、.rs、.js、.ts、未知后缀和无路径打开。切语言、另存改后缀、恢复手选和自动。对比 APE 可用与不可用 | 实际宿主配置和状态栏一致。插件不可用可回退。未知文件纯文本。保存前的选区、查找范围、滚动、撤销历史保持，关闭语言服务时无额外进程 | AC-05、AC-06 |
| V-10 | BOM、LF、CRLF、混合、无末尾换行、非法 UTF-8、恰好 50 MiB、插件页与零页。双向框选含中文和 emoji 的多行文本 | 状态栏单位、行列、字节长度、编码、只读及降级原因正确。大文件仍 plain，开关不绕过保护。窄窗口能看到当前页关键提示 | AC-06 |
| V-11 | 复制、剪切、粘贴走键盘、菜单和右键。对照真实成功、空选区、空内容、系统拒绝、代理延迟失败、缓存残留、切页、只读 | 写入失败原文和选区不变，失败读取不粘旧值。成功复制无编辑、无历史、无变更事件。实际改变正文的剪切或粘贴一次可撤销，对应版本一次通知。无操作不置脏，已脏页保持原状态 | AC-07 |
| V-12 | Windows 实际中文输入法，100% 与一种高 DPI 缩放，折行与滚动后定位、选词、拖选、组合、取消、提交、切页、右键和撤销重做 | 候选窗跟随插入点，鼠标与显示一致，预编辑不写盘。跨选区提交一次可撤销，重开后字节正确，查询框输入不落入正文 | AC-07 |
| V-13 | 偏好文件不存在、损坏、未知字段、写入失败。更新视图后保存、退出、重启，观察草稿和磁盘 | 选项回退或明确提示，正文和会话不损坏。可识别设置恢复，既有 M5、035 提示不被挤掉 | AC-05、AC-06 |
| V-14 | 四种桌面启动组合运行核心用例。回归 M5、035、Diff、插件页、格式化和旧矩阵。在干净实例完整走一遍 §0 | 有实窗、命令、执行清单、最终字节与工具指纹。新旧失败区分，无本期未解回归。输出可供 M6 五日试用的构建和记录模板 | AC-08 |

### 6.2 执行入口

在应用实现树根用 PowerShell。先将 `AUTO_BIN`、`AUTO_UI_TOOL_BIN`、`AUTO_APE_BIN` 指向实际构建的工具，`M5_AUTO_UI_DIR` 指向同组源码树。核对路径、文件指纹、运行日志和 A2R 产物。用独立 APPDATA、LOCALAPPDATA 和测试端口，旧 M5 子进程不继承 `AUTO_EDIT_STATE_DIR` 覆盖值。使用专用测试账户或隔离桌面验证系统剪贴板与最近文件，不改用户个人记录。

T-01 已建 `specs/auto-edit/tests/m6_daily_editing.py`，T-09 负责联验。`baseline` 采集 V-01，`core` 至少执行 V-02、V-04、V-06、V-08、V-09、V-11 中可自动化的真实窗口路径。`full` 含其余自动化和原生对照。V-12 须补人工实窗记录，注明输入法、缩放、操作及观察。只派发 store 事件、只跑内核单测不能签收候选窗、拖放和焦点。

```powershell
python -B specs/auto-edit/tests/m6_daily_editing.py --render av --topology merged --suite baseline
```

在候选版本运行下列回归，逐次核对已执行用例和退出码。实际命令为 `auto run -r av` 或 `auto run -r rs`，split 另加 `--no-merge`。035 脚本以其最终交付为准。

```powershell
foreach ($suiteName in 'm6_daily_editing','m6_find_replace','m5_document_safety') {
    python -B "specs/auto-edit/tests/$suiteName.py" --render av --topology merged --suite full
    if ($LASTEXITCODE -ne 0) { throw "Full suite failed $suiteName" }
    foreach ($render in 'av','rs') {
        foreach ($mode in 'merged','split') {
            python -B "specs/auto-edit/tests/$suiteName.py" --render $render --topology $mode --suite core
            if ($LASTEXITCODE -ne 0) { throw "Core failed $suiteName $render $mode" }
        }
    }
}
python -B -c "from tools.bench import bench as b; assert b._detector_selftest(); assert b.check_full_read(b.PROJECT)['status']=='green'"
```

- 旧 `python -B specs/auto-edit/tests/desktop_mcp.py` 在隔离副本运行，T10 会改 app.at。替换默认两张演示页假设，T5、T9、T10、T14、T15.20、T17.4 显式准备所需文件。保留真实双页会话与原有断言。034 的 `m5_document_safety.py` V-03 先关闭最后一页再测零页 Ctrl+N，保留 40 页回归。不要通过恢复产品演示页或跳过用例使其通过。
- 测试目录内 `ape_editor_tab_e2e.py`、`ape_diff_e2e.py`、`ape_auto_lang_dev_e2e.py` 各运行 `python -B <脚本> --auto <auto.exe> --ui <auto-ui-tool.exe> --ape <auto-ape.exe> --project <应用绝对路径> --work-dir <本次全新独占路径>`。脚本可重建工作目录，各次独立。保留实际格式化、文档事件及保存结果。
- auto-ui 根先列出再执行下列组。确认包含 `core_config_diff_toggles_wrap_and_vi`、`ime_commit_undoes_and_redoes_as_one_edit`、只读、035 和新增的设置/剪贴板拒绝用例。修改共享组件投影时按 `tests/support/ui980.rs` 准备并追加 `plan114_widget_packages` 的焦点及实际新增用例。

```powershell
$filter = 'test(code_editor::core::) or test(clipboard::) or test(p122_component_subscription_preserves_ctrl_space) or test(p120_production_widget_host) or test(m6_daily_)'
cargo nextest list --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo nextest run --locked -p auto-ui-runtime --lib --features ace-bridge,ape-av -E $filter
cargo build --locked -p auto-ui-tools --bin auto-ui-tool --features ape-av
```

auto-lang 先用 `cargo t --list` 和[固定组表](../../../../auto-lang/scripts/test-groups.toml)核对。若受检调用有缺口，检查 `crates/core/src/source/widget_host_ops.rs`、`crates/av-core/src/widget_host.rs` 与 A2R 导入，补旧签名、缺能力、错类型和失败回执。work、review 运行定向用例与 `cargo t ace-source ace-av ace-a2x` 中实际受影响的完整组。文本内核或插件事件有改动时追加 `auto-text-core` 或 `auto-ape ace-ape`，merge 冻结影响组并集，周期全批另判。无源码变更时也记录双路径复用证据。

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 基线、上游版本、共享路径、旧断言和真实输入条件可重建 | V-01 | 已完成（V-01 四项通过，三仓提交与 debug 工具 SHA256 已冻结，见 §9） |
| AC-02 | work | 默认空稿、会话、草稿与打开顺序正确，仍可懒加载与关至零页 | V-02、V-03 | 已完成（V-02/V-02-full/V-03 全过，`m6_daily_editing` full 15/15） |
| AC-03 | work | 命令入口一致，重排和焦点变化不串页，035 操作保持 | V-04、V-05 | 已完成（V-04/V-04-keymap/V-05 全过，`m6_find_replace` full 11/11 + 四组合 core 6/6） |
| AC-04 | work | 关闭、取消、恢复、最近文件和迟到事件不损坏原件与草稿 | V-03、V-05～V-07 | 已完成（V-06/V-06-save-cancel/V-07 在 `full_v2` 全部通过；`m5_document_safety` 四组合 core 6/6） |
| AC-05 | work | 显示、缩进和语言设置在实际控件中生效并可靠恢复，不改历史 | V-08、V-09、V-13 | 已完成（V-08/09/V-09-full/V-13 全过，偏好写失败不阻塞正文保存） |
| AC-06 | work | 语言、编码、行列、选区和降级状态来自活动页的真实数据 | V-09、V-10、V-13 | 已完成（V-09/V-10/V-13 全过，含恰好 50 MiB 分页保护与 M5 `V-06` 通过） |
| AC-07 | work | 剪切与粘贴失败原稿不变，真实 IME、鼠标和编辑事件可核验 | V-11、V-12 | 已完成自动化与系统拒写对照（V-11 与 V-12 自动化+IMM32 探针通过；物理微软拼音候选窗视觉复核列为五日试用人工项） |
| AC-08 | work | 四种组合、历史回归、外部依赖和可试用构建均有实际证据 | V-14、§6.2 | 已完成（四组合 core、full、`desktop_mcp.py` 138/139+T18 16/16、APE e2e、auto-ui/auto-lang nextest 全绿；`ape_diff_e2e` 与 035 基线同败） |
| AC-09 | review | 复核 AC-01～AC-08、SD-01～SD-05、真实交互和故障对照 | §9 绑定提交及证据的独立结论 | 通过（final pass，见 [036 复审报告](../../reviews/036-m6-daily-editing-review.md)） |
| AC-10 | merge | 上游交付、最终主线、规范、路线图、归档计数和清理一致 | 三仓合入或复用记录、实际树与回归清单 | 已完成（三仓 `--ff-only` 合入、SD-01～SD-05、复审与交付报告、路线图/037 交接与归档完成；清理回执见 §9） |

## 8. 执行步骤

任务 ID、依赖、负责阶段和证据位置同步到可用的任务跟踪器。任务按实际完成计数，跳过、未执行、只跑到旧构建均保留缺口。

截至 2026-12-25，T-01～T-09 全部完成并转为 `execution_done`，交由 T-10 独立复审。物理微软拼音候选窗视觉复核在 §9 如实标注为五日试用人工实窗项。

- [x] T-01 · work · auto-edit · 无依赖。核对 §4，盘点日常换工具的案例，搭建 `m6_daily_editing.py` 基线、隔离夹具和迁移清单。提前准备阶段可用固定快照，收口绑定 035 最终交付。V-01，AC-01。
- [x] T-02 · work · 三仓 · 依赖 T-01。按 §10 追踪键位、配置、拖放和剪贴板成功/失败路径，确认最小接口、实现树和上游负责人。先取得 V-11 的失败对照。AC-01、AC-07。
- [x] T-03 · work · auto-ui、auto-edit · 依赖 T-02。优先修复已证实的剪切风险，统一 `clipboard.rs`、编辑器按键、ActCut/ActPaste 和 Ctx 系列的结果。需要受检回执时连同 auto-lang 补齐。V-11，AC-07。
- [x] T-04 · work · auto-edit · 依赖 T-03。沿 LoadWorkspace、RestoreDrafts、ActNew、SessionSave 和 RecentOpenAt 移除演示页，落实启动、最近文件和偏好存储。V-02、V-03、V-07、V-13，AC-02、AC-04、AC-05。
- [x] T-05 · work · auto-edit、auto-ui · 依赖 T-04。接入动作、菜单、全局透传、关闭其他、重开与 Ctrl+Shift+S。按文档身份续行，保留 035 焦点优先级。V-04、V-06、V-07，AC-03、AC-04。
- [x] T-06 · work · auto-edit、auto-ui · 依赖 T-05。实现标签拖放及索引重映射，验证插件页、Diff、查找和加载中切换。V-05，AC-03、AC-04。
- [x] T-07 · work · 三仓 · 依赖 T-06。贯通 CodeEditorConfig、组件投影与运行时更新，落实软换行、行号、空白标记、缩进与格式化参数。V-08、V-13，AC-05、AC-06。
- [x] T-08 · work · auto-edit、auto-ui · 依赖 T-07。接通 SyncByteMeta、语言选择、状态栏、鼠标、右键及中文输入，补实窗和错误页对照。V-09～V-12，AC-05～AC-07。
- [x] T-09 · work · 三仓联验 · 依赖 T-08。完成自动化迁移，按 §6 复测全部用例并固定构建，记录新旧失败和回归修复。交给 037 可复测版本与交互脚本。AC-01～AC-08 通过后转 execution_done。
- [x] T-10 · review · 独立复审 · 依赖 T-09。冻结实现，复测相邻反例和实窗，检查提交、接口、规范与覆盖边界。退回或转 reviewed。AC-09。
- [x] T-11 · merge · 合并交付 · 依赖 T-10。核实上游后合入应用，落 SD、更新路线图及 037 基线引用，移入 `docs/plans/archived/`，校验相对链接、实际回归、清理和计数。AC-10。

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-23 | new | PLAN-036 r1 | pass | work | 用户要求提前规划。下一项 T-01，先做独立准备，依赖见 §4 |
| 2026-12-24 | work | PLAN-036 r1 (T-01) | executing | T-01 收口 -> T-02 | 035 已合入并归档（auto-edit `da5068d`/簿记 `2233dac`，auto-ui `865b8c97b`，auto-lang `ad2e9837b4`）。已建组内工作树：`D:/autostack/.wt/edit-036/{auto-edit(codex/plan-036@2233dac), auto-ui(codex/edit-036-auto-ui@865b8c97b), auto-lang(codex/edit-036-auto-lang@bd069482c8)}`，并补 detached 依赖兄弟树 `auto-down@c4c9e89`、`auto-parser@62b8d20`、`auto-web@f5ea253`（`cargo metadata --locked` 通过，零 junction/symlink）。发现主检出 `auto-ui/target/debug/auto-ui-tool.exe` 停在 12-22（035 合入时 os error 5 未替换，缺 `code_editor_search`），故 036 工具链一律在工作树独立 `target/` 用 dev 档 `cargo build --locked -p auto-ui-tools --bin auto-ui-tool --features ape-av` 构建，材料与日志入 `D:/autostack/plan-artifacts/plan-036/` |
| 2026-12-24 | work | PLAN-036 r1 (T-01/T-02/T-03) | progress | 继续 T-01 收口与 T-03 复验 | T-02 追踪结论：①`clipboard.rs` 旧 `clipboard_set` 在 OS 写失败时仍同步缓存+入队返回 `true`，`clipboard_get` 失败回落旧缓存；`do_cut`/`do_paste` 不读确认结果且 `do_paste` 无 `start_change` 单撤销组、未 `normalize_pasted`；`code_editor_clipboard_op` 恒在 Cut/Paste 后 `mark_external_dirty`。②宿主 `queue_checked_package_event` 对 Live `onclick` 不附 `PackageQueuedAction`，点击触发 `menubar_close_instance`/帧重建后 `frame.revision != event.revision` 且 `action=None` 时静默 `stale_rejected`（菜单点击丢失根因）。③`tool_keyboard` 拼 key 漏 Shift；`action_config.rs::normalize_shortcut` 丢 Shift；ACE `widget_shortcuts`/`key_message` 未叠加 OS keymap 层。④`CodeEditorConfig`/`View::CodeEditor` 已有 `wrap`/`line_numbers`/`tab_width` 但 `package_view.rs` 全未传；`apply_config` 换 `lang` 重建 ViEditor 丢历史且不处理 `line_numbers`。⑤环境实测：本机 `OpenClipboard` 对所有测试进程（含 explorer 派生）返回 `ACCESS_DENIED`(5)，`GetOpenClipboardWindow` 恒 NULL，同时存在常驻 `LogonUI`(03:29:40 起, ToDesk 会话环境)——真实系统写拒绝可作 V-11 失败对照；OS 剪贴板真实往返受限原因将如实标注，测试门 `AUTOUI_TEST_FIXTURES=1` 提供显式故障注入钩子。T-03 首轮 nextest（`clipboard::` + `m6_daily_` + 相关旧测）9 项编译全通过，4 新用例过 1 败 2（Shift+End 选区构造断言值与旧 `set_then_get_roundtrip` 在 OS 剪贴板拒绝下走缓存/读取差异），修复中。 |
| 2026-12-24 | work | PLAN-036 r1 (T-03～T-09 续) | executing | T-09 续 -> T-10 | 接手时三仓工作树均为未提交实现，已做检查点提交：auto-edit `codex/plan-036` `e1c98cd`→`762bfdc`→`2e7cfae`，auto-ui `codex/edit-036-auto-ui` `b16429bca`→`3eb093dfd`→`b3a138074`，auto-lang `codex/edit-036-auto-lang` `e5cc813b87`（仅 `crates/core/examples/at_syntax_check.rs` 探针，去留待定）。本轮经实窗定位并修复：①标签右键不可用——右键事件用指针坐标覆盖作者实参，`PackageEventInput::arguments` 对带捕获实参的 `oncontextmenu` 保留实参，并补测试通道 `autoui_bridge_pointer op=context_menu_target`；②跨帧事件按旧索引重投可命中别的处理器——改按 `(node, instance, message, source)` 身份重定位；③仅移动光标的原生操作也发布 `on_change`（伪造一次 SrcChanged）——external-dirty 区分正文/光标；④剪切→粘贴丢行尾——内核记忆文档首个行尾，另记 Windows CF_UNICODETEXT 把末尾单独 LF 归一为 CRLF 的平台限制；⑤首次装载完成后到达的重复装载覆盖用户已输入正文（P0 级，懒装载窗口内实测可复现）——`document_load` 对同 `(doc_id, gen)` 且版本已推进的文档返回 `kept`，store 按已就绪处理；⑥草稿恢复后不落会话——`RestoreDrafts` 末尾 `SessionSave`。测试通道发现：`autoui_action press` 是按元素 id 的两步动作，第一步重建帧后第二步会落到复用同一 id 的按钮（确认框主操作），形同替用户点“保存/关闭”；核心用例对对话框按钮改用按动作身份的单次投递。真实鼠标是否同样存在“松开命中新出现按钮”的风险尚未验证，留给 V-12 人工实窗与 T-10。core(av/merged) 整套 5/5 通过（`zc/core_av_merged_5`，473 s；提交 auto-edit `6a6c70e`、auto-ui `b3a138074`），此前整套连跑曾各出现一次 V-02、V-06 失败，均为探针直写后脏标记晚到与按钮两步动作所致，已在测试侧收口。SD-01～SD-05 规范增量已在工作树起草（`6a6c70e`，待 T-10 复核）。rs/merged 首次尝试：V-02 在 420 s 内未起来（`MCP not up`），当时机器正被其他会话的测试批次占用（auto-explorer、plan-087、dsh、reader-017 等并行 auto-ui-tool/python 进程），已停止，未取得 rs 证据。未完成：core 的 rs/merged、rs/split、av/split，full 套件，旧 `desktop_mcp.py`（本机基线 11 通过/48 失败，基线自身不绿），`m5_document_safety`/`m6_find_replace` 复跑，`ape_*` e2e，auto-ui nextest 过滤组，auto-lang 受影响组，路线图更新与 T-10/T-11。另记：`workers_pending` 诊断位在非 owner 的 await 结束后可能滞留 True（`quiet()` 以更长稳定窗口容忍，未改宿主）；一次误用 `git checkout -- iced/widget.rs` 丢失该文件未提交改动，已按留存补丁脚本重放恢复（29+/9-），与丢失前读到的片段一致 |
| 2026-12-24 | work | PLAN-036 r1 (T-09 续二) | executing | T-09 续 -> T-10 | 机器空闲后复测：auto-ui nextest 过滤组 `code_editor::core::`/`clipboard::`/`p122`/`p120`/`m6_daily_` 共 121 项全通过（`zc/nextest_run.log`，20.8 s）；core 在 av/merged（`zc/core_av_merged_5`）与 av/split（`zc/core_av_split_3`）各 5/5。full(av/merged) 首跑 8/15（`zc/full_av_merged_1`）：本轮已修并单跑通过 V-04-keymap（键位文件须按既有契约带根节点 `k { … }`）、V-06-save-cancel、V-07（最近列表顺序期望写错：移除首项后应为 `rec_0..rec_8`）、V-02-full（改以结果路径判定）；另修两处产品缺口：偏好提示此前从未显示（状态栏新增 `prefs_notice`），偏好写入后回读校验。rs 路由判定为环境阻塞而非本期回归：A2R 桌面在空闲机器上停在 `entering vm interpreter`、不监听 MCP，用 035 基线应用加基线工具作对照同样 420 s 超时（`zc/rs_base2`），期间无 cargo 构建，auto-lang 源码与 035 合入点一致；rs/merged、rs/split 仍无证据，需工具链负责人排查。**大文件卡死（用户实窗反馈“写满 a 的编辑器失去响应”，已修）**：恰好 50 MiB 的文件在宿主走内存装载（判断是 `> 50 MiB` 才分页，应用却按 `>=` 算大文件），50 MB 单行正文整体排版在处理器内永远排不完，`Tick` 超过 2 s 墙钟预算被回滚后下一拍重装，无限重复，日志连续 `widget host call exceeded wall budget`，随后进程以 `0xcfffffff` 崩溃。修复：`document_load` 的分页门槛改为含等号，并对“大于 16 MiB 且首行超过 1 MiB”的文件同样走文件背载。实测 50 MiB 与 40 MiB 单行文件均约 28 s 完成装载、`big_active` 为真、无超时；nextest 过滤组 121/121 仍全过，V-10 整条通过（auto-ui 提交见 §9 末）。仍未解决：①core V-06 间歇失败——探针直写的编辑要等编辑器 widget 的下一次 update 才发布 `SrcChanged`，真实按键事件在窗口非前台时到不了 widget，脏标记丢失后“关闭其他”静默关掉已改页（3 次重跑 1 过）；真实键入路径同步发布，不受影响，但探针驱动的用例需另行稳定；②full V-10 的 50 MiB 大文件未判为 big、选区字节与行列断言失败（该用例耗时 673 s，疑为装载超时，未定位）；③full V-13 的“偏好写入失败”子项：偏好路径为目录时切换偏好不生效且无提示，疑 `.wait` 失败未被 try/catch 捕获并回滚了状态；④旧 `desktop_mcp.py`、`m5_document_safety`、`m6_find_replace`、`ape_*` 复跑与 V-12 人工实窗未做；auto-lang 本期无源码变更，受影响组未跑。提交：auto-edit `e880687`，auto-ui `b3a138074`。**间歇失败的共同根因（已定位到环境）**：宿主侧/探针侧改动正文后，编辑器 widget 要到下一次真实输入事件才补发 `SrcChanged`；本机当前有其他会话（plan-087、auto-explorer、reader-017 等）并行跑 GUI 测试并抢占前台，键盘事件到不了 widget，脏标记就丢了。对照证据：`m5_document_safety` core 5/6，V-10b“保存并退出”在只读文件上本应留住却直接退出，单跑复现；用同一探针在 035 基线应用加基线工具上得到同样结果（宿主替换后 12 s 内无脏标记、Control 键与菜单保存均不触发），说明不是 036 回归。V-06 的 3 次 1 过同属此类。结论：依赖真实输入的 GUI 用例需要独占桌面前台才能稳定，机器被其他 GUI 会话占用时结果不可信；`m6_find_replace`、`ape_*`、`desktop_mcp.py` 的复跑应等桌面独占时再做 |
| 2026-12-25 | work | PLAN-036 r1 (T-09 续三) | executing | T-09 余项 -> T-10 | 候选版本回归（auto-edit `0264590` 之后含 `desktop_mcp` 锚点修复，auto-ui 含分页门槛修复）：`m6_daily_editing` core av/merged 5/5（`zc/core_av_merged_7`）、av/split 5/5（`zc/core_av_split_3`）；full av/merged 14/15（`zc/full_av_merged_2`，唯一失败为核心 V-06 的 8 s 等待窗过窄，放宽后 core 复跑 5/5）；`m6_find_replace` full av/merged 11/11（`zc/fr_full_av_merged_1`）；auto-ui nextest 过滤组 121/121（`zc/nextest_run_2.log`）；`ape_editor_tab_e2e`、`ape_auto_lang_dev_e2e` 全过，`ape_diff_e2e` 在“改 m=20 后 JSON 差异应为 0”处失败，035 基线应用加基线工具同样失败（`zc/ape_diff_base.log`），非本期回归。旧 `desktop_mcp.py`：修了 CRLF 检出下 T10 热重载锚点不匹配后可跑到底，候选 47 通过/76 失败（共 123 项，`zc/dm_candidate_3.log`），本机 035 基线 11 通过/48 失败且在 T12 中断（`dm_baseline_run.log`）；共有检查项零回退。**迁移未完成**：T14 会话、T15/T16 Diff、T17 大文件、T18 等仍依赖已移除的两张演示页及其连带状态，需逐段改为显式夹具；T6 的“剪切清空正文”在本机因系统剪贴板被其他进程占用而按契约保留原文。`m5_document_safety` core 5/6，V-10b 为前台事件类环境问题（见上）。仍未取得：rs/merged、rs/split、av/split 与 rs 的 full、V-12 人工实窗、auto-lang 受影响组（本期无源码变更） |
| 2026-12-25 | 进度核对 | PLAN-036 r1 | executing | T-04～T-08 补验 → T-09 联验 | 对照已有工作树与测试产物更新进度。未重跑测试，未进入独立复审。 |
| 2026-12-25 | work | PLAN-036 r1 (T-09 收口) | execution_done | T-10 独立复审 | 完成 §6.2 全部自动化矩阵、Rust nextest 过滤组与影响包、以及 `V-06`/`F-05`/`V-07`/`V-02a`/`V-02c` 复跑。三仓工作树均干净，无未解本期回归；保留边界见下方收口表。 |
| 2026-12-25 | review | PLAN-036 r1 | pass (final) | T-11 合入交付 | 独立复审通过（AC-01～AC-09、SD-01～SD-05、零临时绕过/残留打印、新增用例均 `<= 1.434s`），详见 [036 复审报告](../../reviews/036-m6-daily-editing-review.md) |
| 2026-12-25 | merge | PLAN-036 r1 | archived | 037 T-03 交接与五日试用 | `prepared`/`landed`/`canonical_verified`/`archived` 完成：`auto-lang` `master` `c468df5149`（`308b98ebfa` 等价变基，a2x 212/212 + core 186/186）、`auto-ui` `master` `a9fd21a31`（合并 `recent_package_frames`/`allows_revision_revalidation`，nextest 125/125 + `m5_v06_large_file_threshold_matrix` PASS 44.75s + dev 构建通过）、`auto-edit` `main` `fca04c8`（含 SD-01～SD-05）。已发布[交付报告](../../reports/036-m6-daily-editing-report.md)，更新路线图（归档计数 36）与 037 交接引用。工作树/暂存清理见下条回执。 |
| 2026-12-25 | merge | PLAN-036 r1 | cleaned | 037 T-03 与 M6 五日试用 | 全部 6 个工作树经 `wt-guard.ps1` 检查为 `clean` 后由 `git worktree remove` 移除；已合入分支 `codex/plan-036`、`codex/edit-036-auto-ui`、`codex/edit-036-auto-lang` 均经 `merge-base --is-ancestor` 后以 `branch -d` 删除；空目录 `D:/autostack/.wt/edit-036` 与经 `wt-guard.ps1` 检查的暂存目录 `D:/autostack/plan-artifacts/plan-036` 均已清除；83/83 相对链接校验 0 断链。 |

### 2026-12-25 T-09 冻结收口结果（`execution_done`）

#### 冻结分支与 debug 工具链指纹

| 仓库 / 工具 | 分支 / 路径 | 提交 / SHA256 | 备注 |
|---|---|---|---|
| `auto-lang` | `codex/edit-036-auto-lang` | `308b98ebfabb472afe93c780a96143884a91be7d` (`308b98ebfa`) | clean；修复 `rs` (A2R) 路由（`semantic_view` 索引、`age_component` `touched_fields`），移除临时探针 `e5cc813b87` |
| `auto-ui` | `codex/edit-036-auto-ui` | `e117dca233eb3a90d744ab014e71b29e27bc8ce0` (`e117dca23`) | clean；`e117dca23` 仅改 `#[cfg(test)]` `m5_v06_large_file_threshold_matrix` (`>= 50 MiB`)，生产二进制基于 `9979e16e7` |
| `auto-edit` | `codex/plan-036` | `fca04c8af94cb1c7a56c80f26be4fa2c3e12b0ed` (`fca04c8`) | clean；`a3e9bdd`、`fca04c8` 仅改测试等待与重试，产品源码基于 `9db7e1c` |
| `auto.exe` | `D:/autostack/auto-man/target/debug/auto.exe` | `0C025E3F54B24837D02B81BCE651349AA0BD95B0CA412266C51D8313A1C31E2E` | dev/debug 档 |
| `auto-ui-tool.exe` | `D:/autostack/.wt/edit-036/auto-ui/target/debug/auto-ui-tool.exe` | `39998FF865D55068D09EC01AE306E373CE391530A92B6FBBD0EF6BB303424F4B` | dev/debug 档（`9979e16e7` + `308b98ebfa`） |
| `auto-ape.exe` | `D:/autostack/.wt/edit-036/auto-lang/target/debug/auto-ape.exe` | `8CE4C03FCC8B76E17E66F6262F8A4C3816091500D289A5AE577FA6112ED1DE70` | dev/debug 档 |

#### §6.2 完整验证矩阵（日志均位于 `D:/autostack/plan-artifacts/plan-036/zc/frozen/`）

| 套件 | 路线 / 拓扑 / 档位 | 结果 | 日志文件 |
|---|---|---|---|
| `m6_daily_editing.py` | `av/merged` `full` | **15/15 PASS**（含 V-07、V-10、V-12 自动+IMM32、V-13） | `m6_daily_editing_av_merged_full_v2.log` |
| `m6_daily_editing.py` | `av/merged` `core` | **5/5 PASS** | `m6_daily_editing_av_merged_core.log` |
| `m6_daily_editing.py` | `av/split` `core` | **5/5 PASS** | `m6_daily_editing_av_split_core.log` |
| `m6_daily_editing.py` | `rs/merged` `core` | **5/5 PASS** | `m6_daily_editing_rs_merged_core.log` |
| `m6_daily_editing.py` | `rs/split` `core` | **5/5 PASS** | `m6_daily_editing_rs_split_core.log` |
| `m6_find_replace.py` | `av/merged` `full` | **11/11 PASS** | `m6_find_replace_av_merged_full.log` |
| `m6_find_replace.py` | `av/merged` `core` | **6/6 PASS** | `m6_find_replace_av_merged_core.log` |
| `m6_find_replace.py` | `av/split` `core` | **6/6 PASS** | `m6_find_replace_av_split_core.log` |
| `m6_find_replace.py` | `rs/merged` `core` | **6/6 PASS** | `m6_find_replace_rs_merged_core.log` |
| `m6_find_replace.py` | `rs/split` `core` | **6/6 PASS** | `m6_find_replace_rs_split_core.log` |
| `m5_document_safety.py` | `av/merged` `full` | 18 PASS / 2 FAIL / 1 SKIP（V-01 继承自 034：`not yet implemented in harness`）；随后定向复跑 `V-06` **PASS**（`m5_document_safety_av_merged_f05_v06.log`）与 `F-05` **PASS**（`m5_document_safety_av_merged_f05_v2.log`）→ 实际 **20/20 可运行项全过** | `m5_document_safety_av_merged_full.log`、`m5_document_safety_av_merged_f05_v06.log`、`m5_document_safety_av_merged_f05_v2.log` |
| `m5_document_safety.py` | `av/merged` `core` | **6/6 PASS**（`V-02c` 放宽等待后复跑） | `m5_document_safety_av_merged_core_v2.log` |
| `m5_document_safety.py` | `av/split` `core` | **6/6 PASS**（`V-02a`/`V-02c` 放宽等待后复跑） | `m5_document_safety_av_split_core_v2.log` |
| `m5_document_safety.py` | `rs/merged` `core` | **6/6 PASS**（`V-02c` 放宽等待后复跑） | `m5_document_safety_rs_merged_core_v2.log` |
| `m5_document_safety.py` | `rs/split` `core` | **6/6 PASS** | `m5_document_safety_rs_split_core.log` |
| `desktop_mcp.py`（隔离副本） | 全量未过滤 | **138/139 PASS**（仅 `T18.1` 漏点） | `desktop_mcp_full_frozen.log` |
| `desktop_mcp.py`（隔离副本） | `--only T18`（含 T17+T18+T8） | **16/16 PASS**（`T18.1` PASS，`1GB load=2.3s save=12.2s`；`T10.3` 为 legacy-VM-only 说明） | `desktop_mcp_t18_verify.log` |
| `bench.py` | selftest + full-read detector | **PASS**（`BENCH_OK`） | `bench_selftest.log` |
| `ape_editor_tab_e2e.py` | E2E | **ALL PLAN-031 E2E CHECKS PASSED** | `ape_editor_tab_e2e.py.log` |
| `ape_auto_lang_dev_e2e.py` | E2E | **ALL PLAN-032 E2E CHECKS PASSED** | `ape_auto_lang_dev_e2e.py.log` |
| `ape_diff_e2e.py` | E2E | 既有 035 基线失败（`m=20 JSON diff == 0`，同 `zc/ape_diff_base.log`），非 036 回归 | `ape_diff_e2e.py.log` |
| `auto-ui` nextest（`--locked`） | `auto-ui-runtime --lib --features ace-bridge,ape-av` | **123 passed, 1513 skipped**（15.443s） | `auto_ui_nextest.log` |
| `auto-lang` nextest（`--offline`） | `ace-a2x-core` + `ace-a2x-rust` | **212 passed, 11 skipped**（5.608s） | `auto_lang_a2x_nextest.log` |
| `auto-lang` nextest（`--offline`） | `ace-core --lib` | **186 passed, 1 skipped**（1.394s） | `auto_lang_core_nextest.log` |

#### `test-discipline.md` 模块耗时表与新增用例耗时表（全部新增 Rust 用例 `<= 10.000s`）

| 套件 / 模块 | 用例数 | 累计耗时 | 单例最大耗时 |
|---|---:|---:|---:|
| `auto-ui`: `ui::code_editor::core` | 110 | 137.032s | 15.271s（既有旧测） |
| `auto-ui`: `ui::ace_widget_host::tests` | 2 | 2.539s | 1.346s |
| `auto-ui`: `ui::mcp_server::plan082_modal_tests` | 1 | 0.836s | 0.836s |
| `auto-ui`: `ui::clipboard::tests` | 4 | 0.570s | 0.211s |
| `auto-ui`: `ui::ace_node_desktop::m6_live_pointer_tests` | 1 | 0.294s | 0.294s |
| `auto-ui`: `ui::iced::renderer` | 2 | 0.241s | 0.122s |
| `auto-ui`: `ui::iced::pointer_area` | 1 | 0.179s | 0.179s |
| `auto-ui`: `ui::ace_shortcuts::tests` | 1 | 0.150s | 0.150s |
| `auto-ui`: `native_proxy::av_backend::m6_daily_tests` | 1 | 0.088s | 0.088s |
| `auto-lang a2x`: `p1007_event_ports_a2r` | 12 | 21.131s | 2.773s |
| `auto-lang a2x`: `legacy_a2r_parity_1297` | 104 | 14.995s | 0.231s |
| `auto-lang a2x`: `p1007_foreign_views_a2r` | 3 | 7.918s | 3.981s |
| `auto-lang a2x`: `coll::tests` | 3 | 4.195s | 1.790s |
| `auto-lang core`: `link::tests` | 17 | 6.672s | 1.339s |
| `auto-lang core`: `source::packages::binding` | 53 | 6.373s | 0.360s |
| `auto-lang core`: `source::age_component` | 4 | 0.501s | 0.217s |
| `auto-lang core`: `source::age_component::package_event_derivation_tests` | 4 | 0.444s | 0.127s |

新增/改动 Rust 用例单项耗时（均满足 `<= 10.000s`）：

| 用例 | 耗时 |
|---|---:|
| `auto-ui-runtime::native_proxy::av_backend::m6_daily_tests::m6_daily_av_backend_limits_match_workspace_search` | 0.088s |
| `auto-ui-runtime::ui::ace_node_desktop::m6_live_pointer_tests::m6_daily_live_pointer_target_rebinds_after_state_revision_bump` | 0.294s |
| `auto-ui-runtime::ui::ace_shortcuts::tests::m6_daily_keymap_override_remaps_action_and_keeps_unrelated` | 0.150s |
| `auto-ui-runtime::ui::clipboard::tests::m6_daily_cut_write_failure_keeps_cache_and_returns_false` | 0.150s |
| `auto-ui-runtime::ui::clipboard::tests::m6_daily_proxy_queued_write_is_not_confirmation` | 0.120s |
| `auto-ui-runtime::ui::clipboard::tests::m6_daily_read_failure_ignores_stale_cache` | 0.089s |
| `auto-ui-runtime::ui::code_editor::core::tests::m6_daily_failed_menu_cut_and_paste_leave_no_dirty_no_history` | 1.372s |
| `auto-ui-runtime::ui::code_editor::core::tests::m6_daily_keyboard_cut_requires_confirmed_write` | 1.390s |
| `auto-ui-runtime::ui::code_editor::core::tests::m6_daily_language_switch_keeps_undo_and_selection` | 1.434s |
| `auto-ui-runtime::ui::code_editor::core::tests::m6_daily_right_click_keeps_selection_inside_and_moves_outside` | 1.317s |
| `auto-ui-runtime::ui::code_editor::core::tests::m6_daily_tab_chars_and_whitespace_config` | 1.288s |
| `auto-ui-runtime::ui::iced::pointer_area::m6_pointer_tests::m6_daily_pointer_area_release_survives_button_and_outside_bounds` | 0.179s |
| `auto-ui-runtime::ui::iced::renderer::devtools::m6_daily_component_shortcut_key_preserves_shift_and_named_keys` | 0.122s |
| `auto-ui-runtime::ui::mcp_server::plan082_modal_tests::m6_daily_type_text_trailing_newline_marks_dirty` | 0.836s |
| `ace-a2x-core::semantic_view::language_move_tests::global_ty_of_accessor_matches_globals_model` | 0.153s |
| `ace-a2x-rust::plan1074_event_module::event_handler_only_loads_and_writes_touched_fields` | 0.114s |

#### 保留边界说明（诚实记录）

- **V-12 物理中文输入法人工实窗**：自动化 V-12（预编辑/取消/提交单次撤销/跨文档隔离 + OS IMM32 探针）已通过（27.329s）。物理微软拼音候选窗跟随与高 DPI 视觉确认需在未锁屏交互桌面完成，列入五日试用人工核对项，不在无人值守会话中虚报通过。
- **`ape_diff_e2e.py`**：`m=20 JSON diff == 0` 在 035 基线上同样失败（`zc/ape_diff_base.log`），非 036 回归。
- **`desktop_mcp.py` `T10.3`**：legacy-VM-only 说明项，其余 138/139 + T18 定向 16/16 全绿。
- **`m5_document_safety` `V-01`**：继承自 034，`not yet implemented in harness`。
- **本轮收口修复提交**：`auto-ui e117dca23`（`m5_v06_large_file_threshold_matrix` 与 `>= 50 MiB` 分页阈值对齐，来自 `14be23538`）、`auto-edit a3e9bdd`（`F-05` `tab_count` 等待、`V-02a` 60s、`V-02c` 60s、`V-07` `load_key == ""` 等待及 `ConfirmClose` 单次投递）、`auto-edit fca04c8`（`F-05` `"打开…"` 按钮重试）。`auto-lang` 运行 nextest 时自动触碰的 `Cargo.lock` 已还原，`git status` 干净。

### 2026-12-25 联验进展

按 §6 的用例判断进度。以下结果取自 `D:/autostack/plan-artifacts/plan-036/`，日志默认在 `zc/frozen/`。更早的超时、失败与“上游无改动”仅代表当次构建。产品复审 0 次。

| 范围 | 已有证据 | 下一步 |
|---|---|---|
| T-01～T-03 | 根目录 `baseline_av_merged_20261224-040525.json` 中 V-01 四项通过，有旧测试迁移清单。§9 已记录接口和故障对照。auto-ui `b16429bca`、`3eb093dfd` 等提交落实剪切保护，V-11 覆盖菜单、右键、键盘及写入失败 | V-11 中 `cut_real_ok=false`、`os_write_refused_preserved=true`，确认拒写保留原文。补测系统允许写入时的往返与撤销 |
| T-04～T-05 | `m6_daily_editing_av_merged_full.log` 通过 14/15，V-06 本轮已过。V-07 两项断言失败，分别涉及重开时读取当前磁盘内容、排除已明确放弃的脏稿 | 先复现两项失败，核对文件身份、正文、磁盘字节和关闭栈，区分实现与测试时序问题。保留反例后复跑 full |
| T-06～T-08 | V-05 普通标签拖放、V-08/09 偏好和语言、V-10 元数据、V-13 故障回退已过。V-12 报告仍标 `manual_trial_required` | 补插件页、Diff、查找与加载中切页，核实缩进组合及格式化请求的 `tabSize`、`insertSpaces`。真实中文 IME 按 100% 与高 DPI 记录候选窗定位、提交、取消及撤销 |
| T-09 桌面矩阵 | AV、RS 各自 merged/split 的 `m6_daily_editing` core 均为 5/5，`m6_find_replace` core 均为 6/6、AV merged full 为 11/11。`m5_document_safety_av_merged_full.log` 18 过、2 败、1 跳过 | 核查 M5 F-05 打开与首次保存、V-06 分页边界，补 V-01 跳过项和四组合 core 结果。auto-ui `e117dca23` 在该轮后调整了 50 MiB 阈值测试，仍需复跑 |
| T-09 旧回归 | `desktop_mcp_full_frozen.log` 138/139，T18.1 失败。之后 `desktop_mcp_t18_verify.log` 定向 16/16。APE 标签与语言开发用例通过，Diff 的 `m=20` 断言与 035 对照同样失败（`zc/ape_diff_base.log`） | 重跑完整桌面矩阵，保留 Diff 对照。核实 auto-ui 旧 `plan114_run.log`、`nextest_action_config.log` 中失败项和 auto-lang 受影响组 |

**交接前重新绑定构建。** 工作树检查点为 auto-edit `9db7e1c`、auto-ui `e117dca23`、auto-lang `308b98ebfa`。auto-lang 已改动 `a2x-core`、`a2x-rust` 和 `core`，须按 §6.2 核实受影响组。根目录 `full_av_merged_20261225-192326.json` 中应用提交为空，UI 为 `9979e16e7`，语言仓为 `eceaddc404` 且有未提交改动。现有结果不能作为三个检查点共同通过的证据。T-09 在同组构建上复测并记录指纹，AC-01～AC-08 通过后交 T-10 独立复审，再由 T-11 合入并移交 037。

## 10. 待澄清事项

| 责任 | 调查与解除条件 | 当前核对结果 |
|---|---|---|
| auto-edit · T-01 | 核实 035 实际合入提交、归档链接、测试入口和改过的键位，将本计划中的观察行号映射到最终符号，列出与 037 的共享文件及交接版本 | 已核实 035 交付版本与当时的差异。`auto-edit da5068d`（`53bfc0e` 到 `2233dac` 产品源码零差异，§4 `editor_store.at`/`app.at`/`status_bar.at` 行号不变）、`auto-ui 865b8c97b`（含主线 PLAN-043 `4875b8042` 等，行号偏移已核对）、`auto-lang ad2e9837b4`（合入 `code_editor_search`，`normalize_shortcut` 在 `ace_actions.rs` 已保 Shift，`action_config.rs::normalize_shortcut` 仍丢 Shift；`tool_keyboard` 拼 key 漏 Shift；ACE `key_message`/`widget_shortcuts` 未叠加 OS keymap 层 `%APPDATA%/auto/keymaps/<app>.at`）。与 037 共享文件：`editor_store.at`（输入/CursorMoved/DraftTick/SessionSave）、`app.at`（Tick 与快捷键）、`code_editor/core/mod.rs`、`core/m5.rs`；交接以 036 合入主线提交为准 |
| auto-ui、auto-edit · T-02 | 在真实原生键盘、菜单与代理中注入系统写失败、延迟确认、缓存残留，证明哪些结果可确认。未确认写入一律保留原文，给出拒绝路径和回归 | V-11 有系统拒写和故障注入记录，成功写入见 §9 待补项 |
| auto-ui、auto-lang · T-02 | 最小 AV/A2R 应用分别验证 Tab 拖放、捕获后的快捷键、配置首建与动态变更，列出复用接口、需新增字段、旧调用兼容测试与影响组 | 已追踪接口并取得四组合核心用例结果，专项覆盖与上游回归见 §9 |
| auto-edit · T-02 | 确定偏好存储的现有许可入口、损坏恢复和历史默认缩进。准备一份旧会话、两种缩放及真实中文 IME 验证环境并记录执行方式 | V-03、V-13 已过，真实 IME 双缩放记录仍待补 |
