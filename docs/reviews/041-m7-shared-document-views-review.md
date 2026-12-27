---
plan_id: PLAN-041
plan_revision: 1
review_scope: final
verdict: pass
reviewer: Antigravity (single-session review pass against committed worktree diffs)
reviewed_at: 2026-12-27
worktree: D:/autostack/.wt/edit-041
auto_ui_base: 4ef403946
auto_ui_reviewed_commit: c1de06bdd
auto_edit_base: 3d815b7
auto_edit_reviewed_commit: 845ae84
auto_edit_docs_commit: 4ca2211
auto_lang_pinned: abffd3a0fc
---

# [REVIEW] PLAN-041 · M7 共享文档与独立视图

## 1. 结论

- **verdict**: `pass`（`review_scope: final`）
- **限制说明**：由执行同会话完成独立复核（对照实际 Git diff、单测计时与 E2E/回归原始日志），无外部独立审阅人；`auto-lang` 保持 detached `abffd3a0fc` 零改动。

## 2. 冻结基线与变更范围

| 仓库 | 分支 | Base | Reviewed HEAD | 变更统计 |
|---|---|---|---|---|
| `auto-ui` | `codex/edit-041-auto-ui` | `4ef403946` | `c1de06bdd` (`8042b5ffc` + `c1de06bdd`) | 6 files, `+1586 / -92` |
| `auto-edit` | `codex/plan-041` | `3d815b7` | impl `845ae84` / docs `4ca2211` | 3 files (`app.at`, `editor_store.at`, `m7_shared_document_views.py`, `+1155 / -43`) + 3 specs + plan |
| `auto-lang` | detached | `abffd3a0fc` | `abffd3a0fc` | 0 changes |

## 3. 代码与规范核验

- **无残留检查**：
  - `auto-ui` 新增 diff 中 `TODO`、`HACK`、`FIXME`、`dbg!`、`println!`、`eprintln!` 为 **0 命中**；仅 `code_editor_undo`/`code_editor_redo` 因提前释放 `CODE_EDITORS` 锁导致既有 2 行 `core.mark_external_dirty()` 缩进移动，**新增 `mark_external_dirty()` 为 0**。
  - `auto-edit` `specs/auto-edit/src/` 新增 diff 中 `TODO`、`HACK`、`FIXME`、`DEBUG`、`print(` 为 **0 命中**。
- **静态红线**：`tools.bench.bench.check_full_read(Path('specs/auto-edit'))` 返回 `status: "green"`, `violations: []`, `allowed: ["editor_store.at:2818 (EolConvert)"]`。
- **关键缺陷根因复核**：
  1. `shared_doc.rs` 与 `m5.rs` 消除了 `if let` / `.or_else` 临时 `MutexGuard` 作用域内的自死锁，且 `code_editor_set_text` / `code_editor_undo` / `code_editor_redo` 均在调用核心变更前释放 `CODE_EDITORS` 锁。
  2. `c1de06bdd` 将 `fs: Option<&mut FontSystem>` 透传至 `notify_shared_edit`、`notify_shared_rewrite`、`execute_shared_history`，消除从 `handle_input` / `handle_key` / `apply_span_edit` 重入 `font_system().write()` 的 UI 线程死锁。
  3. `ape.rs::ape_doc_event_json` 在 `host()` 未启用提前返回分支之前即解析 `canonical_key`。
  4. `editor_store.at` 保存原始 DSL 键（`tab-1#sv1` / `tab-1`）而非带 `__code_editor_` 前缀的返回值，避免 `app.at` 挂载副 `code_editor` 时被 `storage_key()` 双重加前缀。
  5. `PaletteDispatchCommand` 将 3 项共享视图命令及 `file.close-tab` / `tab.close-others` 入队至 `NavPendingTick`，规避 `PaletteInvoke` 超出 `65536` MIR table entries 预算；`PaletteBuildCommands` 中提前提升 `let can_shared bool = .shared_view_open` 避免列表字面量内生成越域 `self` 引用。
- **规范增量（SD-01～SD-03）**：`docs/specs/modules/{actions-dsl,editor-store,document-safety}.md` 已与实现精确对齐，无冗余或虚构契约。

## 4. 验收矩阵与实测证据

| AC | 结果 | 证据与计时 |
|---|---|---|
| AC-01 | pass | `m7_shared_document_views.py` V-01 (`97.285s`) / V-06 (`86.141s`)：`Ctrl+\`、`F6`、菜单与命令面板开/关/切焦点全绿，`shared_view_key='tab-1#sv1'` 无双前缀 |
| AC-02 | pass | `m7_shared_doc_head_tail_edit_relocates_sibling_and_cross_view_undo_redo` (`1.228s`) + V-01 (`line=6 col=2`) + V-07 (`41.18s` CRLF 字节全等) |
| AC-03 | pass | `m7_shared_doc_prior_single_view_edits_undoable_after_second_view_binds` (`1.437s`) + V-01/V-02 (`44.362s`)/V-07 |
| AC-04 | pass | `m7_shared_doc_independent_folds_search_scroll_and_non_stealing_deltas` (`1.244s`) + V-03 (`51.775s`, `fold_hidden=2` 而非 `4`, `find_count=1`) |
| AC-05 | pass | `m7_shared_doc_view_lifecycle_last_view_close_and_released_view_rejection` (`1.107s`) + V-04 (`47.75s`, 关副/升格跳过 M5 确认且保脏态，关最后视图触发 M5 确认) |
| AC-06 | pass | `m7_shared_doc_view_lifecycle_last_view_close_and_released_view_rejection` (`1.107s`) + V-05 (`36.332s`, 过期 `vid` 回调静默丢弃、新视图不受影响) |
| AC-07 | pass | `m7_shared_doc_ape_canonical_doc_key_deduplicates_notifications` (`1.075s`) + V-06 (`edits: 1 vs 0`) |
| AC-08 | pass | `auto-ui-runtime` nextest `63/63` (`3.604s`)；矩阵 `av/merged full` 7/7 (`6m46s`)、`av/merged core` 5/5、`rs/merged core` 5/5、`av/split core` 5/5、`rs/split core` 5/5；回归 040 `av` 5/5 & `rs` 5/5、039 `av` 5/5、038 `av` 5/5、M6 daily `av` 5/5、M6 find `av` 6/6；M5 `core` 5/6（见 §5 非回归说明）；`check_full_read` green |

所有新增 Rust 单测均 `<= 1.44s`（满足 `<= 10.0s` 约束）。

## 5. 观察项与非回归说明

- **`m5_document_safety.py` `V-09a`（未改动夹具，不属 PLAN-041 回归）**：在 `av/merged core`（`1252.8s`）与 `--only V-09`（`288.7s`）中，未改动的 `m5_document_safety.py::file_dialog_open_path` 返回 `pick=False`，但 `V-09a` 的全部实际功能断言（`ready=True dlg=True/True load=True edit=True save=True title_active='中文 路径.txt' disk=b'HELLO alpha\nbeta\n' cancel=True`）及 `V-09b/c/d/e`（含 `V-09e picks=True/True/True`）全部通过。确认 PLAN-041 未改动任何 `FileDialog` 代码；`m5_document_safety.py` 已按最小范围保持未修改，后续可单开夹具修复。

## 6. 待关闭门禁（交 merge 阶段）

- `AC-10`：`auto-ui master` 与 `auto-edit main` `--ff-only` 合入（不推送）、交付报告、路线图归档计数更新至 `41`、计划 `git mv` 归档与链接核验、`wt-guard.ps1` 清理 `edit-041` 六仓工作树与 `plan-artifacts/plan-041/auto-edit/`（保留 `edit-029` 与其他仓产物目录）。

## 7. 关联文档

- 计划：[041-m7-shared-document-views.md](../plans/archived/041-m7-shared-document-views.md)
- 规范：[actions-dsl.md](../specs/modules/actions-dsl.md)、[editor-store.md](../specs/modules/editor-store.md)、[document-safety.md](../specs/modules/document-safety.md)
