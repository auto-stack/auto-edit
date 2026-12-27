---
plan_id: PLAN-041
plan_revision: 1
feature_name: M7 共享文档与独立视图
status: delivered
delivered_at: 2026-12-27
auto_ui_commit: c1de06bdd
auto_edit_commit: b7162e6
auto_lang_pinned: abffd3a0fc
---

# [REPORT] PLAN-041 · M7 共享文档与独立视图交付报告

## 1. 交付摘要

在两仓（`auto-ui`、`auto-edit`，`auto-lang` 保持 detached `abffd3a0fc` 零变更）将编辑器文档身份与视图身份彻底解耦，交付 `SharedDoc` 底座与双视图独立交互链路：

- **文档/视图解耦（`auto-ui` `core/shared_doc.rs`）**：文档正文、版本号、撤销/重做历史、脏态、保存、草稿与 APE 规范 `doc_key` 通知归属 `SharedDoc`；光标、选区、滚动、折叠、查找会话、IME 预编辑与焦点归属视图。
- **宿主协议与生命周期保护**：在 `code_editor_search` 新增 `view_bind`、`view_unbind`、`view_state`、`view_deltas`（非破坏读取）、`view_focus`；`m5::document_close` 仅在最后一个视图关闭时释放 `DOC_META`/后备文件；已释放 `view_id` 永久登记于 `RELEASED_VIEW_IDS`（`view_released` 拒收）。
- **双视图 UI 与路由（`auto-edit`）**：新增 `view.open-shared-view`（`Ctrl+\`）、`view.focus-shared-view`（`F6`）、`view.close-shared-view` 动作、菜单项与命令面板入口；无共享视图时保持原有单视图树，开启时并排挂载主/副 `code_editor`；视图级命令按 `.active_view_key` 路由；关闭主标签时将副视图升格为主键并保留脏态/草稿，跳过 M5 退出确认与 `reopen_stack`。
- **关键修复**：
  - 消除 `shared_doc.rs` 与 `m5.rs` 中 `if let` / `.or_else` 临时 `MutexGuard` 作用域的自死锁；`code_editor_set_text`/`undo`/`redo` 先释放 `CODE_EDITORS` 锁。
  - `c1de06bdd` 向 `notify_shared_edit` / `notify_shared_rewrite` / `execute_shared_history` 透传 `fs: Option<&mut FontSystem>`，消除 `handle_input`/`handle_key`/`apply_span_edit` 路径重入 `font_system().write()` 的 UI 线程死锁。
  - `ape.rs::ape_doc_event_json` 在 `host()` 未启用提前返回前即解析 `canonical_key`。
  - `editor_store.at` 保存原始 DSL 键（`tab-1#sv1` / `tab-1`），避免 `app.at` 挂载副 `code_editor` 时被 `storage_key()` 双重加前缀。
  - `PaletteDispatchCommand` 将 3 项共享视图命令及 `file.close-tab` / `tab.close-others` 入队至 `NavPendingTick`，规避 `PaletteInvoke` 超出 `65536` MIR table entries 预算；`PaletteBuildCommands` 提前提升 `let can_shared bool = .shared_view_open`。

## 2. 提交映射

| 仓库 | 分支 | Base | 合入 HEAD | 说明 |
|---|---|---|---|---|
| `auto-ui` | `master` | `4ef403946` | `c1de06bdd` (`8042b5ffc` + `c1de06bdd`) | `SharedDoc`、`view_*` 协议、`m5`/`ape` 归并、`FontSystem` 透传 |
| `auto-edit` | `main` | `3d815b7` | `b7162e6`（含实现 `845ae84`、规范 `4ca2211`、复审 `b7162e6`）+ 归档提交 | 3 项共享视图动作/路由/升格、E2E 与文档 |
| `auto-lang` | detached | `abffd3a0fc` | `abffd3a0fc` | 零变更 |

## 3. 验证结果与计时

### Rust 单测（`auto-ui-runtime`）
- `cargo nextest --offline --build-jobs 2 -p auto-ui-runtime --lib --features ace-bridge,ape-av -E 'test(/m5_|m6_|m7_|p120_actions/)'`：**63/63 PASS**（`3.604s`）。
- 5 项新增 `m7_shared_doc_*` 单测：`1.075s` / `1.107s` / `1.228s` / `1.244s` / `1.437s`（均 `<= 10.0s`）。

### 桌面 E2E 矩阵（`specs/auto-edit/tests/m7_shared_document_views.py`）
| 渲染 | 拓扑 | 套件 | 结果 |
|---|---|---|---|
| `av` | `merged` | `full` | **7/7 PASS**（V-01 `97.285s` / V-02 `44.362s` / V-03 `51.775s` / V-04 `47.75s` / V-05 `36.332s` / V-06 `86.141s` / V-07 `41.18s`，总 `6m46s`） |
| `av` | `merged` | `core` | **5/5 PASS**（V-01 `36.731s` / V-02 `28.961s` / V-03 `35.451s` / V-04 `32.61s` / V-05 `27.177s`） |
| `rs` | `merged` | `core` | **5/5 PASS**（V-01 `281.918s` 含 A2R 编译 / V-02 `35.522s` / V-03 `35.046s` / V-04 `44.365s` / V-05 `41.702s`） |
| `av` | `split` | `core` | **5/5 PASS**（V-01 `43.878s` / V-02 `35.87s` / V-03 `33.864s` / V-04 `42.891s` / V-05 `39.542s`） |
| `rs` | `split` | `core` | **5/5 PASS**（V-01 `34.743s` / V-02 `25.851s` / V-03 `29.03s` / V-04 `28.223s` / V-05 `26.158s`） |

### 回归与静态检查
- `m7_line_editing_structure.py` `av/merged core`：**5/5 PASS**
- `m7_line_editing_structure.py` `rs/merged core`：**5/5 PASS**
- `m7_symbols_navigation.py` `av/merged core`：**5/5 PASS**
- `m7_command_palette.py` `av/merged core`：**5/5 PASS**
- `m6_daily_editing.py` `av/merged core`：**5/5 PASS**
- `m6_find_replace.py` `av/merged core`：**6/6 PASS**
- `m5_document_safety.py` `av/merged core`：**5/6**（`1252.8s`；未改动夹具 `V-09a` 的 `file_dialog_open_path` 返回 `pick=False`，全部实际功能断言 `load=True edit=True save=True disk=b'HELLO alpha\nbeta\n' cancel=True` 与 `V-09b/c/d/e` 均通过，非 PLAN-041 回归）
- `tools.bench.bench.check_full_read(Path('specs/auto-edit'))`：`green`（`violations: []`，`allowed: ["editor_store.at:2818 (EolConvert)"]`）。

## 4. 保留边界与后续

- `m5_document_safety.py::file_dialog_open_path` 在 `V-09a` 上的 `pick=False` 夹具超时问题按最小改动原则未在 PLAN-041 内修改，后续可单开小修。
- 双栏会话布局持久化、拖拽调宽与多标签组将在候选 `043 双栏编辑与会话恢复` 中完成；下一步候选为 **`042 多光标与矩形选区`**。
- 本期未推进远程推送（仅本地 `--ff-only` 合入）；`PLAN-029` 保持暂停未动。

## 5. 关联文档

- 归档计划：[041-m7-shared-document-views.md](../plans/archived/041-m7-shared-document-views.md)
- 复审报告：[041-m7-shared-document-views-review.md](../reviews/041-m7-shared-document-views-review.md)
- 路线图：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)
