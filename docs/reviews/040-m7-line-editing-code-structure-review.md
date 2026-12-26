---
plan_id: PLAN-040
plan_revision: 1
review_scope: final
verdict: pass
reviewer: Antigravity (single-session review pass against committed worktree diffs)
reviewed_at: 2026-12-27
worktree: D:/autostack/.wt/edit-040
auto_ui_base: a6c0d8753
auto_ui_reviewed_commit: 4ef403946
auto_edit_base: 6cfd89c
auto_edit_reviewed_commit: 68c14f9
auto_edit_docs_commit: 1354b86
auto_lang_pinned: abffd3a0fc
---

# [REVIEW] PLAN-040 · M7 行编辑与代码结构操作

## 1. 结论

- **verdict**: `pass`（`review_scope: final`）
- **限制说明**：由执行同会话完成独立复核（对照实际 Git diff、单测计时与 E2E/回归原始日志），无外部独立审阅人；`auto-lang` 保持 detached `abffd3a0fc` 零改动。

## 2. 冻结基线与变更范围

| 仓库 | 分支 | Base | Reviewed HEAD | 变更统计 |
|---|---|---|---|---|
| `auto-ui` | `codex/edit-040-auto-ui` | `a6c0d8753` | `4ef403946` (`35dbb5e15` + `4ef403946`) | 6 files, `+1419 / -22` |
| `auto-edit` | `codex/plan-040` | `6cfd89c` | impl `68c14f9` / docs `1354b86` | 4 files (`app.at`, `editor_store.at`, `m7_line_editing_structure.py`, plan) + specs |
| `auto-lang` | detached | `abffd3a0fc` | `abffd3a0fc` | 0 changes |

## 3. 代码与规范核验

- **无残留检查**：两仓新增 diff 中 `TODO`、`HACK`、`FIXME`、`dbg!`、`println!`、`eprintln!`、`print(`、`mark_external_dirty` 均为 **0 命中**。
- **静态红线**：`tools.bench.bench.check_full_read(Path('specs/auto-edit'))` 返回 `status: "green"`, `violations: []`, `allowed: ["editor_store.at:2530 (EolConvert)"]`。
- **关键缺陷根因复核**：
  1. `editor_store.at` `.StructOp` 拆开 `} else if st == "rejected"` 为独立 `if`，规避 `ace_source_prep.rs::parse_block_form` 未切分 `else if` 导致 `rewrite_element_field_writes` 吞没多行块的问题。
  2. `auto-ui` `ace_actions.rs`（`4ef403946`）修复了 `group_end()`、`fields()` 与 `parse()` 的字符串转义跳过及 `\\`/`\"` 反转义，确保 `Ctrl+Shift+\\` 在 `ace_actions` 与 `devtools::component_shortcut_key` 间精确匹配。
  3. `structure.rs` 对 `toggle_comment`/`indent`/`outdent` 采用单 `start_change()..finish_change()` 事务内逐行原地前缀编辑，实测 CRLF 文件单步 `Ctrl+Z` 逐字节无损还原。
  4. `PaletteDispatchCommand` 的 9 项新命令全部经 `.nav_queued_action = "struct:<op>"` 入队由 `NavPendingTick` 消费，避免 `PaletteInvoke` MIR 膨胀。
- **规范增量（SD-01～SD-02）**：`docs/specs/modules/actions-dsl.md` 与 `docs/specs/modules/editor-store.md` 已与实现精确对齐，无冗余或虚构契约。

## 4. 验收矩阵与实测证据

| AC | 结果 | 证据与计时 |
|---|---|---|
| AC-01 | pass | `m7_line_edit_shortcuts_and_shifted_punctuation` (`0.106s`)、`m7_line_edit_alt_arrows_bubble_without_moving_caret` (`1.132s`)、`m7_actions_parse_unescapes_backslash_shortcut` (`0.097s`)；V-01/V-03/V-07 |
| AC-02 | pass | `m7_line_edit_comment_indent_outdent_and_single_undo` (`1.149s`)、`m7_line_edit_move_duplicate_selection_direction_and_col0_boundary` (`1.185s`)；V-01/V-02/V-06 |
| AC-03 | pass | 原地前缀事务保留 `\r\n` 单步撤销 + EOF 无换行保留；V-01/V-02 全绿 |
| AC-04 | pass | `m7_bracket_match_syntax_skips_strings_comments_and_plain_text_fallback` (`1.157s`)；V-03 四格全过 |
| AC-05 | pass | `m7_fold_at_cursor_innermost_unfold_and_find_reveal` (`1.171s`)；V-04 四格全过 |
| AC-06 | pass | V-03 (`nav_back=2`、`Alt+ArrowLeft` 精确回退) + V-07 (`struct:<op>` 队列，`36.038s`) |
| AC-07 | pass | V-05 (plain/json `can_comment_active=False` + `comment_unsupported` 拒绝) + V-06 (Python `#`) |
| AC-08 | pass | nextest `--lib --features ace-bridge,ape-av` `58/58` (`3.014s`) + 既有 `132/132` (`9.712s`)；矩阵 `av/merged core` 5/5、`rs/merged core` 5/5、`av/merged full` 7/7、`av/split core` 5/5、`rs/split core` 5/5；回归 `m7_symbols_navigation` av 5/5 / rs 5/5、`m7_command_palette` av 5/5、`m6_daily_editing` av 5/5、`m6_find_replace` av 6/6、`m5_document_safety` av 6/6 (`1117.7s`)；`check_full_read` green |

所有新增 Rust 单测均 `<= 1.2s`（满足 `<= 10.0s` 约束）。

## 5. 待关闭门禁（交 merge 阶段）

- `AC-10`：`auto-ui master` 与 `auto-edit main` `--ff-only` 合入（不推送）、交付报告、路线图归档计数更新至 `40`、计划 `git mv` 归档与链接核验、`wt-guard.ps1` 清理 `edit-040` 六仓工作树与自有产物子目录（保留 `plan-artifacts/plan-040/{auto-forge,auto-os-config,auto-term}` 与 `edit-029`）。

## 6. 关联文档

- 计划：[040-m7-line-editing-code-structure.md](../plans/archived/040-m7-line-editing-code-structure.md)
- 规范：[actions-dsl.md](../specs/modules/actions-dsl.md)、[editor-store.md](../specs/modules/editor-store.md)
