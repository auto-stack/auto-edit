---
plan_id: PLAN-042
plan_revision: 1
feature_name: M7 多光标与矩形选区
status: delivered
delivered_at: 2026-12-27
auto_ui_landed: f0a4daad8
auto_edit_landed: 6bf4b74
auto_lang_pinned: 65a33ebc6a
---

# [REPORT] PLAN-042 · M7 多光标与矩形选区

## 1. 交付摘要

在 PLAN-041 `SharedDoc` 文档/视图解耦底座上，交付单视图多光标与视觉列矩形选区编辑能力，包含 `Alt+J` 添加下一处匹配、`Ctrl+Shift+L` 选中全部匹配（支持 `>= 257` 处）、`Ctrl+Alt+ArrowUp/Down` 上下追加光标、`Ctrl+Alt+Shift+Arrow*` 视觉列矩形选择（Tab/CJK/Emoji/短行对齐且不切分 UTF-8）、单事务原子批量编辑与单步撤销/重做（含单视图 CRLF 行尾保真修复）、多行粘贴按行分配或整段复用、剪切确认、IME 主选区单次提交、`SharedDoc` 仅同步正文与跨视图单步撤销、`Escape` 分层退出（保留 `Ctrl+D` 切页）与状态栏 `N 光标` 显示。`auto-lang` 保持零源码变更。

## 2. 合入提交与变基映射

| 仓库 | 目标分支 | 合入提交 | 变更说明 |
|---|---|---|---|
| `auto-ui` | `master` | `eb46ebf42` + `f0a4daad8`（基线 `9c8769f87`） | `git range-diff` 等价映射：`8df1cd30a = eb46ebf42`、`bb5bd74ec = f0a4daad8`（10 files, `+2084 / -9`）；`master` 期间新增的 6 笔提交仅触及 `crates/autographics-auto-driver/` |
| `auto-edit` | `main` | `81a1945` → `2e38ea5` → `e5cb06a` → `6bf4b74`（基线 `9771743`） | 4 impl/test files + 3 specs + plan + review（`+1028 / -1`） |
| `auto-lang` | detached | `65a33ebc6a` | 零源码变更 |

## 3. 验证结果

- **Rust 单元测试（`auto-ui-runtime`）**：
  - 变基前 `bb5bd74ec`：`cargo nextest run -p auto-ui-runtime --lib --filter-expr 'test(code_editor)'` → **139/139 PASS**（`45.215s`），7 项 `m7_mc_*` 耗时 `0.724s–0.786s`；`multi_cursor.rs` **0 编译警告**。
  - 变基后 `f0a4daad8`：`cargo nextest run -p auto-ui-runtime --lib --filter-expr 'test(m7_mc_)'` → **7/7 PASS**（`3.045s`）。
- **桌面 E2E 矩阵（`specs/auto-edit/tests/m7_multi_cursor.py`）**：
  - `av/merged full`: **7/7**（`388.1s`）
  - `av/merged core`: **5/5**（`198.7s`）
  - `rs/merged core`: **5/5**（`631s`）
  - `av/split core`: **5/5**（`201.7s`）
  - `rs/split core`: **5/5**（`198.3s`）
- **回归与静态门禁**：
  - `m7_shared_document_views.py`: `av/merged core` **5/5**（`248.1s`）、`rs/merged core` **5/5**（`194.8s`）
  - `m7_line_editing_structure.py`: `av/merged core` 首跑 4/5（V-01 第 291 行在加载后元数据同步前单次读取 `can_comment_active`；后续 `Ctrl+/` 等全过），单独复跑 V-01 **1/1**（`29.4s`）
  - `m7_symbols_navigation.py`: `av/merged core` **5/5**（`308.9s`）
  - `m7_command_palette.py`: `av/merged core` **5/5**（`352.1s`）
  - `m6_daily_editing.py`: `av/merged core` **5/5**（`350.2s`）
  - `m6_find_replace.py`: `av/merged core` **6/6**（`514.6s`）
  - `check_full_read`: `{"status": "green", "allowed": ["editor_store.at:2828 (EolConvert)"], "violations": []}`

## 4. 执行期闭环与遗留边界

- 首轮 `m7_multi_cursor.py`（3/7）发现并修复：3 处测试脚本参数 bug（`autoui_code_editor_input op="key"` 需传 `code` 而非 `key_name`，及 V-02 列选择右移后缺等待）和 1 处真实单视图 CRLF 重做缺陷（`HistorySelectionMeta` 记录每行 EOL 并在 `apply_buf`/`restore_history_endings` 恢复精确 `LineEnding`）。
- 已知非阻塞项：`m7_line_editing_structure.py` V-01 第 291 行存在既有单次读取时序竞争（不属本期范围）；复审由执行同会话完成（详见复审报告 §1）。

## 5. 关联文档

- 归档计划：[042-m7-multi-cursor-column-select.md](../plans/archived/042-m7-multi-cursor-column-select.md)
- 复审报告：[042-m7-multi-cursor-column-select-review.md](../reviews/042-m7-multi-cursor-column-select-review.md)
- 路线图：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)
