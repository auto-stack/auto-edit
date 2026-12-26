---
plan_id: PLAN-039
status: archived
feature_name: M7 当前文件符号与导航历史
author: [Antigravity]
created_at: 2026-12-26
updated_at: 2026-12-26
plan_revision: 1
current_step: 10
total_steps: 10
supersedes_spec_components:
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/editor-store.md
new_spec_components: []
touched_goals:
  - M7 连续代码编辑
  - 候选 039 当前文件符号与导航历史
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-039] M7 当前文件符号与导航历史

## 0. 变更摘要

复用 PLAN-038 的 `CommandPalette` 列表交互与 PLAN-035 的统一坐标定位链，新增 `Ctrl+Shift+O` 当前文件符号跳转（含嵌套容器、同名消歧、折叠展开与陈旧修订重定位/拒绝）和统一的跨文件导航历史（`Alt+ArrowLeft` 后退 / `Alt+ArrowRight` 前进），串联符号、快速打开、`Ctrl+G`、大纲、跨文件搜索、诊断与 Diff 编辑跳转。

## 1. 目标

1. 接入 `Ctrl+Shift+O`（`edit.goto-symbol`）、`Alt+ArrowLeft`（`nav.back`）与 `Alt+ArrowRight`（`nav.forward`），在编辑器持有键盘焦点时可达，与菜单栏同源。
2. 在宿主 `code_editor_search` 内新增 `symbols`、`capture_location` 与 `navigate_to` 三个动作，明确采用 `line_1_unicode_scalar_col_1_utf8_byte` 坐标单位并提供 UTF-16 ↔ Unicode 标量列双向换算；绝不自动拉起外部 LSP 服务。
3. 支持已加载 APE 大纲优先（`source: "ape"`）及进程内内置结构提取（`source: "builtin"`：AutoLang、Rust、Python、JS/TS、Markdown、JSON/TOML）；纯文本/无符号文件返回 `source: "none"` 并提示可用 `Ctrl+G`。
4. 统一导航历史栈（前进/后退上限各 100）：仅在显式跳转成功且位置变化时记录来源并清空前进分支；取消、`Escape`、失败跳转和普通光标移动不入栈；支持未装载/已关闭文件懒打开后落点，以及删除文件时的优雅 `missing` 提示。
5. 修订变更后跳转支持按 `anchor_text` / `symbol_name` 附近重定位；符号已删除且 `require_relocate: true` 时拒绝跳转且不破坏光标与历史。
6. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心矩阵、`av/merged full` 以及 M5/M6/PLAN-038 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | `devtools.rs` 放行 `"Ctrl+Shift+O"`；新增 `core/symbols.rs`（坐标换算、结构符号提取、位置快照、重定位/展开/滚入视口跳转）并在 `core/search.rs` 分派 `symbols`/`capture_location`/`navigate_to` | 零外部进程拉起、只读零脏态、UTF-8 字节与 Unicode 标量单位显式一致 |
| `auto-edit` | `app.at` 增加动作与菜单项；`editor_store.at` 实现 `PaletteOpenSymbols` 与统一 `NavCaptureCurrent`/`NavJumpTo`/`NavPendingTick`/`NavBack`/`NavForward`，串联 7 个显式跳转入口 | 复用 `CommandPalette` 条件挂载、`OpenPath`/`ActivateAt` 与 `RunPendingLoad` 后置消费 |
| `auto-lang` | 仅作为 detached 依赖基线（`abffd3a0fc`） | 零源码变更 |

## 3. 技术栈

AutoLang / AutoUI、`packages/command-palette`、`code_editor_search`（`auto.widget.editor.search.v1`）、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E（`specs/auto-edit/tests/m7_symbols_navigation.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../../strategy/004-m5-m9-roadmap.md)「候选 039 · 当前文件符号与导航历史」。
- **起始基线**：`auto-edit main @ 28befde`、`auto-ui master @ 2896d12f4`、`auto-lang master @ abffd3a0fc`（`auto-down @ ec81459`、`auto-parser @ 2ecf7a3`、`auto-web @ f5ea253`）。
- **既有复用**：
  - `devtools.rs::is_global_shortcut_when_captured` 已含 `"Alt+ArrowLeft"` / `"Alt+ArrowRight"`，仅缺 `"Ctrl+Shift+O"`。
  - `auto-ui` `code_editor/core/search.rs` 已统一处理 `doc_id`/`gen`、`goto`、Unicode 标量列校验与 `unfold_line`。
  - `editor_store.at` 已具备 `CommandPalette` 条件挂载（PLAN-038）、`OpenPath`/`ActivateAt`、`OutlineJump`/`GotoConfirm`/`FifResultClick`/`TaskProblemJump`/`DiffEditOpen`。
- **隔离工作树**：`D:/autostack/.wt/edit-039/`（`auto-edit codex/plan-039`、`auto-ui codex/edit-039-auto-ui` 及 4 个 detached 兄弟依赖树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 宿主符号提取、坐标换算与安全跳转（`auto-ui`）
- **`devtools.rs`**：`is_global_shortcut_when_captured` 新增 `"Ctrl+Shift+O"`。
- **`core/symbols.rs` + `core/search.rs`**：
  - 坐标单位统一标记为 `"line_1_unicode_scalar_col_1_utf8_byte"`，提供 `utf16_col_to_scalar_col` 与 `scalar_col_to_utf16_col`。
  - `action: "symbols"`：分页或 ≥50 MiB 文档返回 `source: "none", symbols: []`；优先复用已加载 `core.ape_outline_json()`（`source: "ape"`），否则按语言/后缀走内置结构提取（`source: "builtin"`：AutoLang、Rust、Python、JS/TS、Markdown、JSON/TOML）；每项分配唯一 `id: "sym:<idx>"`，含 `name`/`kind`/`container`/`depth`/`line`/`col`/`start_byte`/`end_byte`/`anchor_text`。绝不自动拉起外部 LSP 进程。
  - `action: "capture_location"`：只读返回 `{doc_id, gen, revision, line, col, byte_offset, scroll_line, scroll_y, anchor_text}`。
  - `action: "navigate_to"`：校验 `(doc_id, gen)`；若 `expected_revision != rev`，从原 `line` 向外搜索 `anchor_text` 或 `symbol_name` 重定位；找不到且 `require_relocate == true` 返回 `rejected` / `stale_unrelocatable` 且不移动光标；否则展开覆盖折叠（报告 `unfolded`）、移动光标（零编辑零脏态）、恢复或滚入视口。
  - `action: "goto"` 返回中增补 `byte_offset`/`scroll_line`/`scroll_y`/`anchor_text`（严格向后兼容）。

### 5.2 应用符号面板与统一导航历史（`auto-edit`）
- **`app.at`**：`actions {}` 新增 `edit.goto-symbol`（`Ctrl+Shift+O` → `.PaletteOpenSymbols`）、`nav.back`（`Alt+ArrowLeft` → `.NavBack`）、`nav.forward`（`Alt+ArrowRight` → `.NavForward`），菜单栏同步挂接。
- **`editor_store.at`**：
  - `PaletteOpenSymbols`：复用 `CommandPalette`（`palette_mode: "symbols"`, `palette_filter_mode: "local"`），对同名符号追加容器与行号消歧（`<name> — <container> (L<line>)` / `<name> (L<line>)`），嵌套符号按 `depth` 缩进；零符号时显示 `"当前文件无符号（可用 Ctrl+G 按行跳转）"`。
  - `PaletteBuildCommands` / `PaletteInvoke` / `PaletteDispatchCommand` 新增 3 条命令（共 39 条）。
  - 统一历史栈 `nav_back` / `nav_forward`（各上限 100），通过 `NavCaptureCurrent` + `NavJumpTo` + `NavPendingTick`（位于 `Tick` 的 `RunPendingLoad` 之后）串联全部 7 个显式跳转入口：`PaletteInvoke(symbols)`、`PaletteInvoke(files)`、`GotoConfirm`、`OutlineJump`、`FifResultClick`、`TaskProblemJump`、`DiffEditOpen`。
  - 取消、`Escape`、失败跳转与 `CursorMoved` 均不写入历史也不清空前进栈；目标已关闭则经 `OpenPath` 懒开后在 `NavPendingTick` 落点；目标已从磁盘删除则报告 `nav_last_status = "missing"` 并保持当前位置不受损。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与全局放行 | 新增 `edit.goto-symbol`（`Ctrl+Shift+O`）、`nav.back`（`Alt+ArrowLeft`）、`nav.forward`（`Alt+ArrowRight`）及 `"Ctrl+Shift+O"` 全局放行 | AC-01 |
| SD-02 | `docs/specs/modules/editor-store.md` 符号面板与导航历史 | 记录 `code_editor_search` 的 `symbols`/`capture_location`/`navigate_to`、显式坐标单位、符号面板消歧与 7 入口统一前进/后退历史栈契约 | AC-02～AC-07 |

## 6. 测试设计

`specs/auto-edit/tests/m7_symbols_navigation.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | A 文件含中文+emoji 位置 → `Ctrl+P` 到未装载 B → `Ctrl+Shift+O` 选第二个同名 `helper` → `Alt+ArrowLeft` → `Alt+ArrowRight` | 精确定位 B 的第二个 `helper`；后退精确回到 A 的中文+emoji 列；前进回到 B | AC-01、AC-02、AC-03 |
| V-02 | 插入 3 行后重定位跳转；伪造已删除符号的过期修订跳转 | 插入后 `nav_last_relocated == true` 并命中新行；已删除符号 `stale_unrelocatable` 拒绝且不改光标与历史 | AC-04 |
| V-03 | 关闭目标页 B 后后退/前进；删除磁盘文件后导航 | 已关闭页自动重开到原行号；已删文件 `missing` 不崩不乱光标 | AC-05 |
| V-04 | 在 >60 行文件折叠块内跳转符号 | 自动展开折叠（`nav_last_unfolded == true`）、滚入视口、`dirty == false`、`edits == 0` | AC-02、AC-03 |
| V-05 | 取消、`Esc`、非法 `Ctrl+G`、普通光标移动；`1 -> 20 -> 40` → 后退 → 新跳 `5` | 非跳转操作不入栈；新跳转清空前进栈（`nav_forward_count == 0`） | AC-06 |
| V-06 | 无 APE 环境下打开纯文本 `.txt` 按 `Ctrl+Shift+O` | `source == "none"`、`count == 0`、显示提示且无外部服务报错，`Ctrl+G` 正常入栈 | AC-07 |
| V-07 | Python/Rust/Markdown 嵌套符号 + `Ctrl+G`/`FifResultClick` 混合历史 | 嵌套容器与层级展示正确，多入口共享同一后退/前进栈 | AC-02、AC-06 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | `Ctrl+Shift+O`、`Alt+ArrowLeft`、`Alt+ArrowRight` 在编辑器聚焦时可达且菜单同源 | V-01 + `auto-ui` 单测（`m7_symbols_ctrl_shift_o_and_alt_arrows_global_shortcuts`, 0.076s） | 已通过 |
| AC-02 | work | 当前文件符号面板支持嵌套、同名消歧、折叠展开与零脏态跳转 | V-01、V-04、V-07 | 已通过 |
| AC-03 | work | 跨文件中文+emoji 精确列与视口恢复（含未装载文件） | V-01、V-04 | 已通过 |
| AC-04 | work | 文本插入后重定位准确，已删除过期符号拒绝且不破坏光标与历史 | V-02 + `m7_symbols_enter_key_bumps_revision`（0.954s） | 已通过 |
| AC-05 | work | 已关闭文件可重开落点，已删除文件优雅报 `missing` | V-03 | 已通过 |
| AC-06 | work | 7 入口共享同一前进/后退栈；取消/失败/光标移动不入栈；新跳转清前进分支 | V-05、V-07 | 已通过 |
| AC-07 | work | 无符号/纯文本不自动拉起外部服务并保留 `Ctrl+G` 定位 | V-06 + `m7_symbols_plain_text_returns_none_without_spawning_external_service`（1.002s） | 已通过 |
| AC-08 | work | `av`/`rs` × `merged`/`split` 四格通过、`av/merged full` 全过、M5/M6/038 无回归、`check_full_read` green | nextest 126/126 + `m7_symbols_navigation` 27/27 + 5 回归 27/27 + `check_full_read` green | 已通过 |
| AC-09 | review | 独立复核 AC-01～AC-08、SD-01～SD-02 与两仓 diff（零调试残留） | [039-m7-symbols-navigation-history-review.md](../../reviews/039-m7-symbols-navigation-history-review.md) | 已通过 |
| AC-10 | merge | 合入主线、报告、路线图计数→39、归档、链接与守卫清理 | `auto-ui @ a6c0d8753`、`auto-edit @ 05c85bd` + [报告](../../reports/039-m7-symbols-navigation-history-report.md) | 已通过 |

## 8. 执行步骤

- [x] T-01 · work · 建 `edit-039` 六仓工作树与立项文档 `039-m7-symbols-navigation-history.md`
- [x] T-02 · work · `auto-ui` · `devtools.rs` 放行 `"Ctrl+Shift+O"` + 新增 `core/symbols.rs`（坐标换算/符号提取/`capture_location`/`navigate_to`）+ `core/search.rs` 分派 + `EditorKey::Enter` `bump_after_edit()` + 单测（AC-01～AC-04、AC-07）
- [x] T-03 · work · `auto-ui` · nextest 126/126（7.671s）与离线构建 `auto-ui-tool.exe`（`dc337fd21`）（AC-08）
- [x] T-04 · work · `auto-edit` · `app.at` 增加动作、快捷键、菜单项与 `PaletteInvoke`/`PaletteInvokeNav` 互斥条件挂载（AC-01）
- [x] T-05 · work · `auto-edit` · `editor_store.at` 实现 `PaletteOpenSymbols`、`PaletteInvokeNav`（符号同步入栈）与统一 7 入口导航历史栈及 `NavPendingTick`（AC-02～AC-07）
- [x] T-06 · work · `auto-edit` · 编写并运行 `m7_symbols_navigation.py`（`av/merged full` 7/7 + 4 格 `core` 5/5×4 = 27/27）（AC-01～AC-08）
- [x] T-07 · work · 回归 · `check_full_read` green、PLAN-038 `av/rs` 5/5×2、`m6_daily_editing` 5/5、`m6_find_replace` 6/6、`m5_document_safety` 6/6（AC-08）
- [x] T-08 · work · 更新规范增量 SD-01～SD-02 与计划实测证据
- [x] T-09 · review · 独立复审与文档核验，产 `docs/reviews/039-m7-symbols-navigation-history-review.md`（AC-09）
- [x] T-10 · merge · `--ff-only` 合入、报告、路线图更新（归档计数→39）、归档与 `wt-guard` 清理（AC-10）

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-26 | new | PLAN-039 r1 | pass | work | 依据路线图候选 039 与用户“继续”指令立项；`D:` 可用 18.05 GB，已建立 `edit-039` 六仓隔离工作树后进入执行。 |
| 2026-12-26 | work | PLAN-039 r1 | done | review | 实现提交：`auto-ui @ dc337fd21`（含 `024ae98eb`、`Enter` 修订递增修复）、`auto-edit @ 3e365e3`（`auto-lang @ abffd3a0fc` 零源码改动）。拆分 `PaletteInvoke`/`PaletteInvokeNav` 消除 17s 首帧懒编译停顿并修复 `symbols` 同步入栈竞态。验证：`auto-ui-runtime` nextest 126/126（7.671s；6 项新增 `m7_symbols_*` 均 0.076s–1.011s）；`m7_symbols_navigation.py` `av/merged core` 5/5、`rs/merged core` 5/5、`av/merged full` 7/7、`av/split core` 5/5、`rs/split core` 5/5；回归：`m7_command_palette` `av/merged` 5/5 与 `rs/merged` 5/5、`m6_daily_editing` 5/5、`m6_find_replace` 6/6、`m5_document_safety` 6/6；`check_full_read` `green`（`violations: []`）。 |
| 2026-12-26 | review | PLAN-039 r1 | pass | merge | `final pass`（绑定 `auto-ui @ dc337fd21`、`auto-edit @ 3e365e3` / 文档 `bd6d4e7`）。AC-01～AC-08 与 SD-01～SD-02 全核通过，两仓 diff 零调试/临时补丁残留。详见[复审报告](../../reviews/039-m7-symbols-navigation-history-review.md)。 |
| 2026-12-26 | merge | PLAN-039 r1 | archived | done | `auto-ui master` 变基（`range-diff` 等价 `dc337fd21 -> a6c0d8753`，重跑 nextest 126/126 7.260s）并 `--ff-only` 合入 `a6c0d8753`；`auto-edit main` `--ff-only` 合入 `05c85bd`（`auto-lang @ abffd3a0fc` 零变更）。详见[交付报告](../../reports/039-m7-symbols-navigation-history-report.md)；路线图归档计数 → 39。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-edit` · T-06 | 验证 `Ctrl+Shift+O` 与 `Alt+ArrowLeft`/`Alt+ArrowRight` 在 `av`/`rs` × `merged`/`split` 四组合下的真实分发与焦点恢复表现。 |
