---
plan_id: PLAN-043
plan_revision: 1
review_scope: final
verdict: pass
reviewer: Antigravity (single-session review pass against committed worktree diffs)
reviewed_at: 2026-12-27
worktree: D:/autostack/.wt/edit-043
auto_ui_base: 93586737f
auto_ui_reviewed_commit: 4f4f61818
auto_edit_base: d476c88
auto_edit_reviewed_commit: 0462c63
auto_edit_docs_commit: 6c175a4
auto_lang_pinned: 65a33ebc6a
---

# [REVIEW] PLAN-043 · M7 双栏编辑与会话恢复

## 1. 结论

- **verdict**: `pass`（`review_scope: final`）
- **限制说明**：由执行同会话完成独立复核（对照实际 Git diff、变基后 nextest 计时与 E2E/回归原始日志），无外部独立审阅人；`auto-lang` 保持 detached `65a33ebc6a` 零改动。

## 2. 冻结基线与变更范围

| 仓库 | 分支 | Base | Reviewed HEAD | 变更统计 |
|---|---|---|---|---|
| `auto-ui` | `codex/edit-043-auto-ui` | `93586737f` | `4f4f61818`（自 `b3f49d8cc` 变基，`range-diff` `=` 等价） | 1 file (`devtools.rs`), `+26 / -0` |
| `auto-edit` | `codex/plan-043` | `d476c88` | impl `0462c63` / docs `6c175a4` | 4 impl/test files (`app.at`, `editor_store.at`, `status_bar.at`, `m7_dual_pane_session.py`) + 3 specs + plan (`+2248 / -267`) |
| `auto-lang` | detached | `65a33ebc6a` | `65a33ebc6a` | 0 changes |

## 3. 代码质量与约束核验

- `auto-ui` diff 审计：仅向 `devtools.rs::is_global_shortcut_when_captured` 增补 `"Ctrl+Alt+ArrowLeft"` / `"Ctrl+Alt+ArrowRight"` 并新增单测 `test_plan043_split_pane_global_shortcuts`；零 `println!`/`dbg!`/`TODO`/`FIXME`/`HACK`；`devtools.rs` 0 新增编译警告。变基越过 `19eb9149f` / `93586737f`（Windows wgpu teardown 修复）后 `git range-diff f0a4daad8..b3f49d8cc 93586737f..4f4f61818` 为精确 `=` 等价。
- `auto-edit` diff 审计：无 `TODO`/`FIXME`/`HACK`/`XXX`/`print(`/`dbg!`；`tools/bench/bench.py::check_full_read` → `{"status": "green", "allowed": ["editor_store.at:3303 (EolConvert)"], "violations": []}`。
- 原生根视图双栏挂载（不以 `DockLayout` 包裹编辑器，符合 Plan 449 快照约束），`left_docs`/`right_docs` 使用 `[]int` 并对 `right_views`/`left_tab_items`/`right_tab_items`/`split_restore_*` 字段全部做 `??` 强类型收敛；`SplitOp` 收敛为单尾 `store.*()` 调用，`pal_queued_action` + `PaletteDispatchViewDiff` 控制 `PaletteInvoke` 低于 `65536` MIR table entries 预算。
- `CloseTab` 在 `.active_pane == 1 && .right_docs.len() > 1` 时仅解除右栏共享视图，保持单共享文档场景下 PLAN-041 V-04 的副视图升格语义；`SyncActiveViewKey` 在单栏模式下恒返回 `.active_key` 并由 `ActivateAt` 同步 `.left_active_key`。

## 4. 验收矩阵与计时核验

| AC | 核验依据 | 结果 |
|---|---|---|
| AC-01 | 原生根视图双栏布局、右栏标签条、同文档共享与异文档并排；`m7_dual_pane_session.py` V-01（`tab-1#sv1` / `tab-2`） | PASS |
| AC-02 | `test_plan043_split_pane_global_shortcuts` (`0.079s`) + V-02 (`Ctrl+1`/`Ctrl+2`/`Ctrl+Alt+Arrow*`/折叠) + V-06（命令面板调宽/重置/合并） | PASS |
| AC-03 | V-01（跨视图单步撤销同步）+ V-03（两栏折叠/查找/多光标独立不串扰） | PASS |
| AC-04 | V-04（共享文档不弹确认、独占脏页关闭取消后继续编辑：`E!excl_b\n` / `!Eexcl_b\n`）+ V-06（组内关闭其他）+ `m7_shared_document_views` `av`/`rs` 5/5×2 | PASS |
| AC-05 | V-05（`w-6/10 h-full | w-4/10 h-full` 调宽与重启恢复：双栏布局/比例/焦点/每栏光标 `(3,2)` & `(2,3)`/磁盘全文精确一致） | PASS |
| AC-06 | V-05 + V-07（会话引用已删除右栏文件时优雅回退单栏，无崩溃） | PASS |
| AC-07 | 变基后 `auto-ui-runtime` nextest **22/22** (`3.917s`，每例 `<= 0.607s`)；`m7_dual_pane_session.py` `av/merged full` **7/7** (`523.0s`) + 四格 `core` **5/5×4** (`av/merged 315.2s`、`rs/merged 327.0s`、`av/split 296.1s`、`rs/split 321.0s`)；8 项回归 **41/41**；`check_full_read` `green` | PASS |

## 5. 回归与执行期修复闭环

- **回归全绿（41/41）**：
  - `m7_shared_document_views.py`：`av/merged core` **5/5**（`192.4s`，最终修复后复验）、`rs/merged core` **5/5**（`488.2s`）。
  - `m7_multi_cursor.py`：`av/merged core` **5/5**（`187.1s`）。
  - `m7_line_editing_structure.py`：`av/merged core` **5/5**（`297.2s`，最终修复后复验）。
  - `m7_symbols_navigation.py`：`av/merged core` **5/5**（`386.9s`，最终修复后复验）。
  - `m7_command_palette.py`：`av/merged core` **5/5**（`401.9s`）。
  - `m6_daily_editing.py`：`av/merged core` **5/5**（`405.3s`）。
  - `m6_find_replace.py`：`av/merged core` **6/6**（`484.0s`）。
- **执行期已闭环修复**：
  1. `left_docs`/`right_docs` 及局部整型列表改 `[]int` 并补齐 `Dyn` 字段 `??` 强类型转换（消除 `source.type-mismatch`）。
  2. `LoadWorkspace` 先读 `rleft[0]`/`rright[0]` 再移入 `.left_docs`/`.right_docs`（消除 `mir.use-after-move`）。
  3. 抽出 `detect_doc_lang`/`pane_tab_style`/`SyncPaneTabs` 与 `SplitOp` 单尾收敛、抽出 `pal_queued_action` 并拆分 `PaletteDispatchViewDiff`（控制低于 `65536` MIR table entries 预算）。
  4. `SplitOp("move_right")` 单栏下按 `.tabs` 判定与构造左组；`CloseTab` 增加 `.right_docs.len() > 1` 保护 PLAN-041 V-04 升格；`SyncActiveViewKey`/`ActivateAt` 同步单栏 `.left_active_key` 消除切页后旧键残留。
  5. `m7_dual_pane_session.py` 修复 `open_path_via_fixture` 相对路径与非空 `state`、`autoui_action(..., action="press")`、`a.rs *` 脏标签匹配、`edits >= 2` 等待、重启就绪/光标等待及 V-04 取消确认后 `col 1/2` 双态断言。

## 6. 规范增量（SD-01～SD-03）复核

- `docs/specs/modules/actions-dsl.md`（SD-01）：8 项分栏动作与快捷键、`devtools.rs` 全局放行与 `pal_queued_action` / `PaletteDispatchViewDiff`——与代码一致。
- `docs/specs/modules/editor-store.md`（SD-02）：单一 `.tabs` + `[]int` 组模型、`w-N/10` 比例、`right_cb_token`、`SplitOp` 单尾收敛、`SyncActiveViewKey` 单栏修复与 `split` 会话持久化——与代码一致。
- `docs/specs/modules/document-safety.md`（SD-03）：共享单侧关闭 vs PLAN-041 V-04 升格、独占脏页关闭取消保护、组内关闭其他与缺失文件/草稿优先回退——与代码一致。

## 7. 待收尾门禁（移交 merge）

- AC-09：`--ff-only` 合入 `auto-ui master` 与 `auto-edit main`（不推送）、产 `docs/reports/043-m7-dual-pane-session-restore-report.md`、更新 `docs/strategy/004-m5-m9-roadmap.md`（归档计数 → **43**，下一候选 `044`）、`git mv` 归档计划并核验链接/计数、执行 `wt-guard.ps1` 与工作树/产物清理。
