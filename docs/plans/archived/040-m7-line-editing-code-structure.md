---
plan_id: PLAN-040
status: archived
feature_name: M7 行编辑与代码结构操作
author: [Antigravity]
created_at: 2026-12-27
updated_at: 2026-12-27
plan_revision: 1
current_step: 10
total_steps: 10
supersedes_spec_components:
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/editor-store.md
new_spec_components: []
touched_goals:
  - M7 连续代码编辑
  - 候选 040 行编辑与代码结构操作
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-040] M7 行编辑与代码结构操作

## 0. 变更摘要

复用 PLAN-035 的受检 `code_editor_search` 宿主通道（`auto.widget.editor.search.v1`）、PLAN-036 的缩进与语言偏好以及 PLAN-038/039 的命令面板与导航历史，补齐 9 项键盘可达的行编辑与代码结构命令：行注释切换、缩进/反缩进、上下移动行、向下复制行、括号匹配跳转（语法跳过字符串与注释 + 纯文本回退）以及按光标最内层区域折叠/展开，并保证单步撤销、保留选区方向与字节级行尾保真。

## 1. 目标

1. 在 `actions {}`、菜单栏与命令面板注册 9 个新动作并打通编辑器聚焦时的全局快捷键放行（`Ctrl+/`、`Ctrl+]`、`Ctrl+[`、`Alt+ArrowUp`、`Alt+ArrowDown`、`Alt+Shift+ArrowDown`、`Ctrl+Shift+\`、`Ctrl+Shift+[`、`Ctrl+Shift+]`），`Alt+Arrow*` 在编辑器核心直接冒泡不抢移光标。
2. 在宿主 `code_editor_search` 内新增 `line_edit`、`bracket_match` 与 `fold_at_cursor` 三个动作（零 `auto-lang` 源码变更，AV 与 A2R 完全同源）。
3. `line_edit` 支持单行/多行选区、选区末端在下一行行首不多改一行、混合缩进、CRLF 与末尾无换行文件保真；每次操作单次撤销事务提交并保留选区方向。
4. 行注释仅对具备可靠规则的语言启用（`//`：`auto`/`rust`/`javascript`/`typescript`；`#`：`python`/`ape:.py`/`toml`/`ape:.toml`）；纯文本、JSON、Markdown、大文件、只读/锁定与零标签下明确禁用并在宿主拒绝（`comment_unsupported`）。
5. 括号匹配跳转（`Ctrl+Shift+\`）在代码语言下跳过注释与字符串（含 Python 三引号、Rust 原始字符串与生命周期、JS 模板字符串），纯文本明确以 `mode: "text"` 回退；只读零脏态、自动展开覆盖折叠并接入 PLAN-039 导航历史。
6. 按光标折叠/展开（`Ctrl+Shift+[` / `Ctrl+Shift+]`）定位光标所在最内层可折叠区域；保留旧 `ActFold`（`view.fold` / “折叠切换”）并支持 `allow_line2_fallback: true` 向后兼容既有测试；`FindApplyResponse` 命中隐藏区域时刷新 `.fold_hidden`。
7. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心矩阵、`av/merged full` 以及 M5/M6/PLAN-038/PLAN-039 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | `devtools.rs` 标点快捷键归一与全局放行；`core/mod.rs` 冒泡 `Alt+Arrow*`；`core/fold.rs` 增加最内层区域查询；新增 `core/structure.rs` 并在 `core/search.rs` 分派 `line_edit`/`bracket_match`/`fold_at_cursor` | 单事务撤销、零 `mark_external_dirty()`、零脏态结构跳转、CRLF 与 EOF 无换行字节保真 |
| `auto-edit` | `app.at` 增加 9 项动作/菜单/委托；`editor_store.at` 维护 `can_comment_active`、实现 `StructOp(op str)`、改造 `ActFold` 与 `FindApplyResponse` 刷新 `.fold_hidden`，命令面板经 `.nav_queued_action = "struct:<op>"` 入队避免 `PaletteInvoke` MIR 膨胀 | 与现有 `DraftTick`/`ApeDocDidChange`/`NavCommitHistory` 统一接线 |
| `auto-lang` | 保持 detached 依赖基线 `abffd3a0fc` | 零源码变更 |

## 3. 技术栈

AutoLang / AutoUI、`code_editor_search`（`auto.widget.editor.search.v1`）、`FoldMap`、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E（`specs/auto-edit/tests/m7_line_editing_structure.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../../strategy/004-m5-m9-roadmap.md)「候选 040 · 行编辑与代码结构操作」。
- **起始基线**：`auto-edit main @ 6cfd89c`、`auto-ui master @ a6c0d8753`、`auto-lang master @ abffd3a0fc`（`auto-down @ ec81459`、`auto-parser @ 1f0973b`、`auto-web @ f5ea253`）。
- **既有复用**：
  - `code_editor/core/search.rs::apply_span_edit` 已实现单撤销组 span splice 与 Rope 字节直更。
  - `code_editor/core/fold.rs::FoldMap` 已支持区域发现与 `unfold_line`。
  - `editor_store.at` 已具备 `pref_insert_spaces`/`pref_tab_width`/`lang_active`、`PaletteInvoke`/`PaletteInvokeNav` 双挂载与 `NavPendingTick` 队列。
- **隔离工作树**：`D:/autostack/.wt/edit-040/`（`auto-edit codex/plan-040`、`auto-ui codex/edit-040-auto-ui` 及 4 个 detached 兄弟依赖树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 宿主快捷键归一、`Alt+Arrow*` 冒泡与结构操作（`auto-ui`）
- **`devtools.rs`**：`component_shortcut_key` 增加 `'[' | '{' => '['`、`']' | '}' => ']'`、`'\' | '|' => '\'`、`'/' => '/'` 映射，并在 `shift` 按下于 `'[' | '{' | ']' | '}' | '\' | '|'` 时保留 `"Shift+"` 前缀；`is_global_shortcut_when_captured` 增补 `"Ctrl+/"`、`"Ctrl+["`、`"Ctrl+]"`、`"Alt+ArrowUp"`、`"Alt+ArrowDown"`、`"Alt+Shift+ArrowDown"`、`"Ctrl+Shift+\"`、`"Ctrl+Shift+["`、`"Ctrl+Shift+]"`。
- **`core/mod.rs`**：`handle_key_inner` 在 `motion` 分支之前放行 `Alt+Arrow{Up,Down,Left,Right}`（无 `Ctrl`/`Logo`）返回 `CoreOutput::default()`。
- **`core/fold.rs`**：新增 `innermost_region_containing(&self, line: usize) -> Option<&FoldRegion>` 与 `regions(&self) -> &[FoldRegion]`。
- **`core/structure.rs` + `core/search.rs`**：
  - `line_edit`：拒只读（`readonly`）与分页（`paged_unsupported`）；按逻辑行切分并保留每行原始结束符（`\r\n`/`\n`/`\r`/`""`）；选区末端 `col == 0` 且跨多行时不纳入末行；支持 `toggle_comment`、`indent`、`outdent`、`move_up`、`move_down`、`duplicate_down`；经单次 `apply_span_edit` 提交并精确恢复选区方向。
  - `bracket_match`：只读；支持 `()`、`[]`、`{}`；代码语言 `mode: "syntax"` 跳过注释与字符串（含 Python 三引号、Rust 原始字符串与生命周期、JS 模板字符串），其余 `mode: "text"`；自动展开覆盖折叠并滚入视口。
  - `fold_at_cursor`：只读；按光标所在最内层区域执行 `fold`/`unfold`/`toggle`，`toggle` 可选 `allow_line2_fallback: true` 兼容旧 `ActFold`。

### 5.2 应用接线与命令面板防膨胀（`auto-edit`）
- **`app.at`**：在 `actions {}`、菜单栏「编辑」「视图」与 `on {}` 增加 9 项动作与委托（保留旧「折叠切换」）。
- **`editor_store.at`**：
  - 新增 `can_comment_active` 与 `struct_last_{status,code,mode,op}`；`SyncByteMeta` 按语言/只读/大文件实时重算 `can_comment_active`。
  - `StructOp(op str)` 统一分派修改型行编辑（排空 `code_editor_delta`、记脏态与 `DraftTick`/`ApeDocDidChange`）、括号跳转（接入 `NavCaptureCurrent`/`NavCommitHistory("jump")`）与光标折叠/展开（零脏态刷新 `.fold_hidden`）。
  - `ActFold` 改调 `fold_at_cursor(op: "toggle", allow_line2_fallback: true)`。
  - `FindApplyResponse` 在活动文档且 `.fold_hidden > 0` 时刷新 `.fold_hidden`。
  - 命令面板新增 9 条命令，经 `.nav_queued_action = "struct:<op>"` 交由 `NavPendingTick` 消费，避免 `PaletteInvoke` MIR 膨胀。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与全局放行 | 新增 9 项行编辑/括号/折叠动作、`Alt+Arrow*` 冒泡与标点 `Shift+` 快捷键全局放行 | AC-01 |
| SD-02 | `docs/specs/modules/editor-store.md` 结构操作契约 | 记录 `code_editor_search` 的 `line_edit`/`bracket_match`/`fold_at_cursor`、语言注释启用规则、`StructOp` 与 `struct:<op>` 队列化派发、`ActFold` 兼容与查找展开刷新 | AC-02～AC-07 |

## 6. 测试设计

`specs/auto-edit/tests/m7_line_editing_structure.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | 多行/选区行首 `col=0` 边界执行 `Ctrl+/` 注释与取消、缩进/反缩进、撤销 | 不多改下一行；单步 `Ctrl+Z` 完整还原；CRLF 与末尾无换行字节保真 | AC-01、AC-02、AC-03 |
| V-02 | `Alt+ArrowDown`/`Alt+ArrowUp`/`Alt+Shift+ArrowDown` 移动与复制行 | 行序与选区方向正确；末尾无换行与边界 `no_change` 安全；单步撤销 | AC-02、AC-03 |
| V-03 | 括号跳转 `Ctrl+Shift+\`（含字符串/注释内伪括号与纯文本回退） | 代码文件 `mode=syntax` 跳过伪括号准确跳配对；纯文本 `mode=text`；零脏态且入 `nav_back` | AC-04、AC-06 |
| V-04 | 嵌套块内 `Ctrl+Shift+[` 折叠、`Ctrl+Shift+]` 展开、以及 `Ctrl+F` 命中隐藏块 | 折叠/展开精确作用于最内层区域且零脏态；查找命中自动展开并刷新 `fold_hidden=0` | AC-05、AC-06 |
| V-05 | 纯文本 `.txt` / JSON 文件注释禁用 + 伪造/命令面板触发 | `can_comment_active=false`、宿主 `comment_unsupported` 拒绝且正文零变更 | AC-07 |
| V-06 | Python `#` 注释与 `pref_insert_spaces`/`pref_tab_width`（2/4/Tab）联动 | 使用 `#` 与当前缩进偏好；撤销完整还原 | AC-02、AC-07 |
| V-07 | 通过命令面板（`Ctrl+Shift+P`）搜索并执行行编辑/括号/折叠命令 | 经 `struct:<op>` 队列正常执行，权限与菜单同源 | AC-01、AC-06 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 9 项动作、快捷键、标点 `Shift+` 归一与 `Alt+Arrow*` 冒泡全部生效 | `auto-ui @ 35dbb5e15` + `4ef403946`（`m7_line_edit_shortcuts_and_shifted_punctuation` 0.106s、`m7_line_edit_alt_arrows_bubble_without_moving_caret` 1.132s、`m7_actions_parse_unescapes_backslash_shortcut` 0.097s）；V-01/V-03/V-07 | 通过 |
| AC-02 | work | 注释/缩进/反缩进/移动/复制单步撤销、选区方向保留且 `col=0` 不多改一行 | `m7_line_edit_comment_indent_outdent_and_single_undo` (1.149s)、`m7_line_edit_move_duplicate_selection_direction_and_col0_boundary` (1.185s)；V-01/V-02/V-06 | 通过 |
| AC-03 | work | 混合缩进、CRLF 与末尾无换行文件字节保真 | 原地前缀事务保留 `\r\n` 单步撤销 + EOF 无换行保留；V-01/V-02 全绿 | 通过 |
| AC-04 | work | 括号匹配语法态跳过字符串/注释，纯文本明确 `mode=text` 回退，零脏态且入导航历史 | `m7_bracket_match_syntax_skips_strings_comments_and_plain_text_fallback` (1.157s)；V-03 全格 PASS | 通过 |
| AC-05 | work | 光标折叠/展开作用于最内层区域且零脏态；查找揭示隐藏块并刷新 `fold_hidden`；旧 `ActFold` 兼容 | `m7_fold_at_cursor_innermost_unfold_and_find_reveal` (1.171s)；V-04 全格 PASS | 通过 |
| AC-06 | work | 括号跳转接入统一导航历史栈；命令面板经队列派发零 MIR 膨胀 | V-03 (`nav_back=2`、`Alt+ArrowLeft` 准确回退) + V-07 (`struct:<op>` 队列，36.038s) | 通过 |
| AC-07 | work | 无可靠注释规则语言、大文件、只读与零标签明确禁用并拒绝 `toggle_comment` | V-05 (plain/json `can_comment_active=False` + `comment_unsupported` 拒绝) + V-06 (Python `#`) | 通过 |
| AC-08 | work | `av`/`rs` × `merged`/`split` 四格通过、`av/merged full` 全过、M5/M6/038/039 无回归、`check_full_read` green | nextest 132/132 (9.712s) + `ace-bridge,ape-av` 58/58 (3.014s)；矩阵 5/5+5/5+7/7+5/5+5/5；回归 5/5+5/5+5/5+5/5+6/6+6/6；`check_full_read` green | 通过 |
| AC-09 | review | 独立复核 AC-01～AC-08、SD-01～SD-02 与两仓 diff（零调试残留） | [040-m7-line-editing-code-structure-review.md](../../reviews/040-m7-line-editing-code-structure-review.md) (`pass`) | 通过 |
| AC-10 | merge | 合入主线、报告、路线图计数→40、归档、链接与守卫清理 | `auto-ui @ 4ef403946`、`auto-edit @ d4ba287` + [交付报告](../../reports/040-m7-line-editing-code-structure-report.md)；`edit-040` 六仓守卫清理 | 通过 |

## 8. 执行步骤

- [x] T-01 · work · 建 `edit-040` 六仓工作树与立项文档 `040-m7-line-editing-code-structure.md`
- [x] T-02 · work · `auto-ui` · `devtools.rs` 快捷键归一/放行 + `core/mod.rs` 冒泡 `Alt+Arrow*` + `core/fold.rs` 最内层查询 + `core/structure.rs` + `core/search.rs` 分派 + `ace_actions.rs` 反斜杠反转义 + 单测（`35dbb5e15`, `4ef403946`）
- [x] T-03 · work · `auto-ui` · nextest 验证（`132/132` 9.712s；补测 `--features ace-bridge,ape-av` `58/58` 3.014s）与离线构建 `auto-ui-tool.exe`
- [x] T-04 · work · `auto-edit` · `app.at` 增加 9 项动作、快捷键、菜单项与薄委托（`68c14f9`）
- [x] T-05 · work · `auto-edit` · `editor_store.at` 实现 `can_comment_active`、`StructOp`、`ActFold` 兼容、`FindApplyResponse` 折叠刷新与命令面板队列接线（`68c14f9`）
- [x] T-06 · work · `auto-edit` · 编写并运行 `m7_line_editing_structure.py`（`av/merged core` 5/5、`rs/merged core` 5/5、`av/merged full` 7/7、`av/split core` 5/5、`rs/split core` 5/5）
- [x] T-07 · work · 回归 · `check_full_read` green、PLAN-039 `av/rs` (5/5, 5/5)、PLAN-038 `av` (5/5)、M6 `daily`/`find` (5/5, 6/6)、M5 `safety` (6/6, 1117.7s)
- [x] T-08 · work · 更新规范增量 SD-01～SD-02 与计划实测证据
- [x] T-09 · review · 独立复审与文档核验，产 `docs/reviews/040-m7-line-editing-code-structure-review.md`
- [x] T-10 · merge · `--ff-only` 合入、报告、路线图更新（归档计数→40）、归档与 `wt-guard` 清理

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-27 | new | PLAN-040 r1 | pass | work | 依据路线图候选 040 与用户“继续”指令立项；`D:` 可用 38.16 GB，已建立 `edit-040` 六仓隔离工作树后进入执行。 |
| 2026-12-27 | work | PLAN-040 r1 | pass | review | 实现提交：`auto-ui @ 35dbb5e15` + `4ef403946`（base `a6c0d8753`）、`auto-edit @ 68c14f9`（base `6cfd89c`）、`auto-lang` detached `abffd3a0fc`（零改动）。修复项：①`editor_store.at` `.StructOp` 内 `} else if st == "rejected"` 拆为独立 `if`（规避 `ace_source_prep.rs::parse_block_form` 整块吞没）；②`ace_actions.rs` 补 `\\`/`\"` 反转义并刷新 `avcache`；③`m7_line_editing_structure.py` 补 `CaseResult` 字段、V-01 撤销轮询与 V-07 `palette_query` 稳定等待。证据：`av/merged core` 5/5、`rs/merged core` 5/5、`av/merged full` 7/7、`av/split core` 5/5、`rs/split core` 5/5；回归 5/5+5/5+5/5+5/5+6/6+6/6；`check_full_read` green。 |
| 2026-12-27 | review | PLAN-040 r1 | pass | merge | 复审 `final pass`，绑定 `auto-ui @ 4ef403946`、`auto-edit @ 68c14f9`（docs `1354b86`）；零调试残留、零 `mark_external_dirty`、AC-01～AC-08 与 SD-01～SD-02 全核通过。详见 [040-m7-line-editing-code-structure-review.md](../../reviews/040-m7-line-editing-code-structure-review.md)。 |
| 2026-12-27 | merge | PLAN-040 r1 | pass | done | `--ff-only` 合入 `auto-ui master @ 4ef403946`、`auto-edit main @ d4ba287`（未推送）；已产报告、更新路线图（归档计数→40）、`git mv` 归档并通过链接与 `wt-guard.ps1` 清理回执（保留 `plan-artifacts/plan-040/{auto-forge,auto-os-config,auto-term}` 与 `edit-029`）。详见 [040-m7-line-editing-code-structure-report.md](../../reports/040-m7-line-editing-code-structure-report.md)。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-edit` · T-06（已解除） | 新标点快捷键（`Ctrl+/`、`Ctrl+[`、`Ctrl+]`、`Ctrl+Shift+\`、`Ctrl+Shift+[`、`Ctrl+Shift+]`）经 `auto-ui @ 4ef403946` 反转义修复后在 Windows `av`/`rs` × `merged`/`split` 四格矩阵下全部实测通过。 |
