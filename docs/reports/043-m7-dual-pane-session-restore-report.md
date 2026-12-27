---
plan_id: PLAN-043
plan_revision: 1
feature_name: M7 双栏编辑与会话恢复
status: delivered
delivered_at: 2026-12-27
auto_ui_landed: 4f4f61818
auto_edit_landed: 0a31d52
auto_lang_pinned: 65a33ebc6a
---

# [REPORT] PLAN-043 · M7 双栏编辑与会话恢复

## 1. 交付摘要

基于 PLAN-041 `SharedDoc` 文档/视图解耦与 PLAN-042 多光标内核，在 `auto-edit` 原生根视图落地左右双栏编辑组、按组标签条、键盘切焦（`Ctrl+1` / `Ctrl+2` / `F6`）、移页（`Ctrl+Alt+ArrowRight` / `Ctrl+Alt+ArrowLeft`）、动态比例调宽（`w-3/10`..`w-7/10`，步进 10%）、合并与关闭右栏、组内“关闭其他”、状态栏栏位指示（`左栏` / `右栏`），以及向后兼容的 `auto-edit-session.json` `split` 会话持久化与每栏光标恢复。`auto-ui` 仅补充 `Ctrl+Alt+ArrowLeft` / `Ctrl+Alt+ArrowRight` 全局放行与单测；`auto-lang` 保持零源码变更。

## 2. 合入提交与变基映射

| 仓库 | 目标分支 | 合入提交 | 变更说明 |
|---|---|---|---|
| `auto-ui` | `master` | `4f4f61818`（基线 `93586737f`） | `git range-diff f0a4daad8..b3f49d8cc 93586737f..4f4f61818` 等价（`b3f49d8cc = 4f4f61818`）；1 file (`devtools.rs`), `+26 / -0` |
| `auto-edit` | `main` | `2b6a4c8` → `0462c63` → `6c175a4` → `0a31d52`（基线 `d476c88`） | 4 impl/test files + 3 specs + plan + review（`+2325 / -267`） |
| `auto-lang` | detached | `65a33ebc6a` | 零源码变更 |

## 3. 验证结果

- **Rust 单元测试（`auto-ui-runtime`）**：
  - 变基前 `b3f49d8cc`：`test(devtools) | test(m7_mc_) | test(shared_doc)` → **22/22 PASS**（`5.818s`）
  - 变基后 `4f4f61818`：`test(devtools) | test(m7_mc_) | test(shared_doc)` → **22/22 PASS**（`3.917s`，`test_plan043_split_pane_global_shortcuts` `0.079s`）
- **桌面 E2E 矩阵（`specs/auto-edit/tests/m7_dual_pane_session.py`）**：
  - `av/merged full`: **7/7**（`523.0s`，最终修复后复验）
  - `av/merged core`: **5/5**（`315.2s`）
  - `rs/merged core`: **5/5**（`327.0s`）
  - `av/split core`: **5/5**（`296.1s`）
  - `rs/split core`: **5/5**（`321.0s`）
- **回归与静态门禁（41/41）**：
  - `m7_shared_document_views.py`: `av/merged core` **5/5**（`192.4s`，最终修复后复验）、`rs/merged core` **5/5**（`488.2s`）
  - `m7_multi_cursor.py`: `av/merged core` **5/5**（`187.1s`）
  - `m7_line_editing_structure.py`: `av/merged core` **5/5**（`297.2s`，最终修复后复验）
  - `m7_symbols_navigation.py`: `av/merged core` **5/5**（`386.9s`，最终修复后复验）
  - `m7_command_palette.py`: `av/merged core` **5/5**（`401.9s`）
  - `m6_daily_editing.py`: `av/merged core` **5/5**（`405.3s`）
  - `m6_find_replace.py`: `av/merged core` **6/6**（`484.0s`）
  - `check_full_read`: `{"status": "green", "allowed": ["editor_store.at:3303 (EolConvert)"], "violations": []}`

## 4. 执行期闭环与遗留边界

- 修复 `left_docs`/`right_docs` 与局部整型列表 `[]int` 强类型及 `Dyn` 字段 `??` 收敛；修复 `LoadWorkspace` `rleft`/`rright` `mir.use-after-move`。
- 抽出 `detect_doc_lang`/`pane_tab_style`/`SyncPaneTabs` 与 `SplitOp` 单尾收敛、抽出 `pal_queued_action` 并拆分 `PaletteDispatchViewDiff` 控制 `65536` MIR table entries 预算。
- 修复 `SplitOp("move_right")` 单栏左组构造、`CloseTab` `.right_docs.len() > 1` 守卫（兼容 PLAN-041 V-04 升格）与 `SyncActiveViewKey`/`ActivateAt` 单栏旧键残留。
- 复审由执行同会话完成（详见复审报告 §1）；下一步候选为 `044`（连续编码性能与试用）。

## 5. 关联文档

- 归档计划：[043-m7-dual-pane-session-restore.md](../plans/archived/043-m7-dual-pane-session-restore.md)
- 复审报告：[043-m7-dual-pane-session-restore-review.md](../reviews/043-m7-dual-pane-session-restore-review.md)
- 路线图：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)
