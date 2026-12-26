---
plan_id: PLAN-039
plan_revision: 1
delivered_at: 2026-12-26
status: delivered
---

# [REPORT] PLAN-039 · M7 当前文件符号与导航历史

## 1. 交付摘要

完成 M7 阶段第二项计划 PLAN-039：新增 `Ctrl+Shift+O` 当前文件符号跳转（含嵌套容器、同名消歧、折叠展开、陈旧修订重定位与已删除拒绝）和统一跨文件导航历史（`Alt+ArrowLeft` / `Alt+ArrowRight`，上限各 100），串联 7 个显式跳转入口。无外部 LSP 服务自动拉起，保持只读零脏态。

- **两仓合入结果**（`--ff-only`，未推送远端）：
  - `auto-ui master`：`6fe35ce3e..a6c0d8753`（完整 SHA `a6c0d87537d62496215cccefa3130676f1a45ade`，含 `a99885a93` + `a6c0d8753`；自 `reviewed_commit` `dc337fd21` 变基至 `6fe35ce3e`，`git range-diff` 100% 等价）
  - `auto-edit main`：`28befde..05c85bd`（实现 `3e365e3`，规范/证据 `bd6d4e7`，复审 `05c85bd`）
  - `auto-lang`：detached 基线 `abffd3a0fc`（零源码改动）
- **关联文档**：
  - 归档计划：[039-m7-symbols-navigation-history.md](../plans/archived/039-m7-symbols-navigation-history.md)
  - 复审报告：[039-m7-symbols-navigation-history-review.md](../reviews/039-m7-symbols-navigation-history-review.md)
  - 规范增量：[actions-dsl.md](../specs/modules/actions-dsl.md)、[editor-store.md](../specs/modules/editor-store.md)

## 2. 主要交付与根因修复

- **`auto-ui`**：
  - `devtools.rs::is_global_shortcut_when_captured` 新增 `"Ctrl+Shift+O"`（`"Alt+ArrowLeft"` / `"Alt+ArrowRight"` 既有在册）。
  - 新增 `code_editor/core/symbols.rs` 并接入 `core/search.rs`：`symbols`、`capture_location`、`navigate_to` 三动作与 `goto` 返回增补字段；统一坐标单位 `line_1_unicode_scalar_col_1_utf8_byte` 与 UTF-16 ↔ Unicode 标量列双向换算。
  - `core/mod.rs` 的 `EditorKey::Enter` 分支补 `self.bump_after_edit();`，保证回车换行递增文档修订并附单测 `m7_symbols_enter_key_bumps_revision`。
- **`auto-edit`**：
  - `app.at` 新增 `edit.goto-symbol`（`Ctrl+Shift+O`）、`nav.back`（`Alt+ArrowLeft`）、`nav.forward`（`Alt+ArrowRight`）及菜单项；并将 `CommandPalette` 拆分为互斥条件挂载的 `PaletteInvoke`（命令）与 `PaletteInvokeNav`（文件/符号），彻底消除 `auto-lang` 懒编译合并 33 条命令分支导致的 ~17s 首帧停顿（`V-04` 由 71s+/超时降至 22–35s）。
  - `editor_store.at` 实现 `PaletteOpenSymbols`、`PaletteInvokeNav`（符号分支同步调用 `store.NavCommitHistory("jump")`，避免立即按 `Alt+ArrowLeft` 弹出错误历史项）、统一 7 入口导航历史栈（上限各 100）与 `NavPendingTick`。
  - 新增端到端测试脚本 `specs/auto-edit/tests/m7_symbols_navigation.py`（V-01～V-07）。

## 3. 验证结果与耗时

| 验证项 | 结果 | 耗时 / 备注 |
|---|---|---|
| `auto-ui-runtime` nextest（变基后重跑，`a6c0d8753`） | **126/126 PASS** | `7.260s`（6 项 `m7_symbols_*` 均 `0.076s`–`0.958s`） |
| `m7_symbols_navigation.py` `av/merged core` | **5/5 PASS** | V-01 `70.515s`, V-02 `23.491s`, V-03 `35.71s`, V-04 `23.245s`, V-05 `22.095s` |
| `m7_symbols_navigation.py` `rs/merged core` | **5/5 PASS** | V-01 `213.029s`, V-02 `37.495s`, V-03 `52.526s`, V-04 `26.162s`, V-05 `24.605s` |
| `m7_symbols_navigation.py` `av/merged full` | **7/7 PASS** | V-01 `29.362s`–V-07 `44.11s` |
| `m7_symbols_navigation.py` `av/split core` | **5/5 PASS** | V-01 `27.557s`–V-03 `96.416s` |
| `m7_symbols_navigation.py` `rs/split core` | **5/5 PASS** | V-01 `33.22s`–V-05 `21.81s` |
| `m7_command_palette.py` `av/merged core` 回归 | **5/5 PASS** | 使用 `plan-039` `auto-ui-tool.exe` |
| `m7_command_palette.py` `rs/merged core` 回归 | **5/5 PASS** | 使用 `plan-039` `auto-ui-tool.exe` |
| `m6_daily_editing.py` `av/merged core` 回归 | **5/5 PASS** | 使用 `plan-039` `auto-ui-tool.exe` |
| `m6_find_replace.py` `av/merged core` 回归 | **6/6 PASS** | 使用 `plan-039` `auto-ui-tool.exe` |
| `m5_document_safety.py` `av/merged core` 回归 | **6/6 PASS** | `940.6s` |
| `tools.bench.bench.check_full_read` | **`green`** | `violations: []`（唯一白名单 `editor_store.at:2492 (EolConvert)`） |

## 4. 已知边界与后续

- 仅覆盖当前文件符号提取（APE 大纲优先、内置结构提取兜底，分页或 `>= 50 MiB` 返回 `none`）与进程内跨文件历史栈；跨工程定义/引用/诊断串联留待 M8。
- `PLAN-029` 保持暂停未动（`D:/autostack/.wt/edit-029/`）。
- 路线图下一步候选：`040` 行编辑与代码结构操作。
