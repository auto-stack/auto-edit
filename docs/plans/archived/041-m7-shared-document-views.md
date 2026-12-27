---
plan_id: PLAN-041
status: archived
feature_name: M7 共享文档与独立视图
author: [Antigravity]
created_at: 2026-12-27
updated_at: 2026-12-27
plan_revision: 1
current_step: 10
total_steps: 10
supersedes_spec_components:
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/document-safety.md
new_spec_components: []
touched_goals:
  - M7 连续代码编辑
  - 候选 041 共享文档与独立视图
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-041] M7 共享文档与独立视图

## 0. 变更摘要

将编辑器文档身份（正文、版本号、撤销/重做历史、脏态、保存、草稿与 APE 通知）与视图身份（光标、选区、滚动、折叠、查找范围、输入法预编辑与焦点）解耦，在复用 PLAN-034/035 受检宿主通道（零 `auto-lang` 源码变更，`AV` 与 `A2R` 同源）的前提下，交付共享文档 `SharedDoc` 与最小双视图验证链路，为后续多光标（042）和双栏布局（043）奠定无串扰、不丢稿的生命周期底座。

## 1. 目标

1. 在 `auto-ui` 引入 `SharedDoc` 注册表与 `view_id` 生命周期隔离（`shared_doc.rs`），支持通过 `code_editor_search` 通道完成 `view_bind` / `view_unbind` / `view_state` / `view_deltas`。
2. 两个视图分别停在文件首尾时，一侧提交修改（键盘、结构编辑、查找替换、`edit`、`rewrite`），另一侧同步正文、递增版本并按字节区间重定位光标/选区/折叠/滚动，不串光标、不漏更新、不触发多余 `external_dirty`。
3. 共享文档维护统一撤销/重做栈：单视图阶段的历史在绑定第二视图后仍可跨视图撤销/重做；双视图阶段任意一侧执行 `Ctrl+Z` / `Ctrl+Y` 均同步回退/重做所有视图。
4. 折叠、查找会话、滚动位置、光标/选区与 IME 预编辑按视图独立；`view_deltas` 非破坏式读取，避免一侧读取增量导致另一侧漏更新。
5. 关一侧视图不丢草稿、不加入最近关闭列表、不触发 M5 脏页关闭确认、不重复通知 APE；仅当最后一个视图关闭时才走 M5 保存/关闭保护、草稿清理、`reopen_stack` 与文档释放。
6. 已释放视图的 `view_id` 永久登记于 `RELEASED_VIEW_IDS`，迟到事件与宿主调用返回 `rejected`（`view_released`），绝不影响新绑定视图。
7. APE 文档事件统一归并至规范 `doc_key` 去重，同一文档双视图编辑不产生重复插件通知。
8. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心矩阵、`av/merged full` 以及 M5/M6/038/039/040 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | 新增 `core/shared_doc.rs`；修改 `core/mod.rs`、`core/search.rs`、`core/structure.rs`、`core/m5.rs`、`core/ape.rs` | 单写者、严格锁序（无嵌套 `doc`/`editor` 锁）、CRLF 字节保真、零多余 `external_dirty` |
| `auto-edit` | `app.at` 增加打开/切换焦点/关闭共享视图 3 项动作与双视图条件挂载；`editor_store.at` 维护 `active_pane`/`active_view_key` 与视图/文档路由 | 兼容既有单视图会话；`CloseTab` 关闭共享文档任一侧时升格剩余视图并跳过 M5 退出确认 |
| `auto-lang` | 保持 detached 依赖基线 `abffd3a0fc` | 零源码变更 |

## 3. 技术栈

AutoLang / AutoUI、`code_editor_search`（`auto.widget.editor.search.v1`）、`code_editor_document_*`、`SharedDoc` / `Weak<CodeEditorCore>`、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E（`specs/auto-edit/tests/m7_shared_document_views.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../../strategy/004-m5-m9-roadmap.md)「候选 041 · 共享文档与独立视图」。
- **起始基线**：`auto-edit main @ 3d815b7`、`auto-ui master @ 4ef403946`、`auto-lang master @ abffd3a0fc`（`auto-down @ ec81459`、`auto-parser @ 1f0973b`、`auto-web @ f5ea253`）。
- **既有问题**：`CODE_EDITORS` 与 `DOC_META` 均按单一 `key` 绑定正文、历史与交互状态；`document_close(key)` 直接移除 `DOC_META` 与 `CODE_EDITORS[key]`；`code_editor_delta` 为破坏式读取。
- **隔离工作树**：`D:/autostack/.wt/edit-041/`（`auto-edit codex/plan-041`、`auto-ui codex/edit-041-auto-ui` 及 4 个 detached 兄弟依赖树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 `SharedDoc` 与宿主生命周期（`auto-ui`）
- **`core/shared_doc.rs`**：维护 `SHARED_DOCS`、`VIEW_TO_DOC`、`RELEASED_VIEW_IDS` 与 `NEXT_VIEW_ID`。单视图阶段保持 `shared_mode = false` 沿用既有 `ViEditor` 撤销/IME 语义，同时镜像记录 `HistoryEntry`；绑定第二视图时切换 `shared_mode = true`，启用跨视图统一撤销/重做与非破坏式 `changelog`。
- **重定位与 CRLF 保真**：`apply_byte_span_to_sibling` 捕获兄弟视图光标/选区/折叠/滚动，按 `remap_byte_offset` 重定位并更新 `cosmic_text::Buffer` 与 `Rope`（保留 `\r\n` 行尾），不置 `external_dirty`、不回流通知。
- **宿主协议扩展（`code_editor_search`）**：新增 `view_bind`、`view_unbind`、`view_state`、`view_deltas`；统一拦截已释放或 `view_id` 不匹配的调用（`status: "rejected", code: "view_released"`）。
- **`m5.rs` 与 `ape.rs` 归并**：`document_open` 自动挂接主 `SharedDoc`；`document_close` 在仍有存活视图时保留 `DOC_META` 与后备文件，仅最后视图关闭时彻底释放；`document_load`/`save`/`state`/`apply_edits`/`draft` 经 `resolve_doc_key` 与 `resolve_doc_core` 路由；`ape_doc_event_json` 使用规范 `doc_key` 去重通知。

### 5.2 双视图焦点路由与关闭升格（`auto-edit`）
- **`app.at`**：新增 `view.open-shared-view`（`Ctrl+\`）、`view.focus-shared-view`（`F6`）、`view.close-shared-view` 三项动作与菜单项；无共享视图时单视图渲染树不变；开启时以并排 `row` 挂载主/副 `code_editor` 并向副视图传入独立 `key: .store.shared_view_key` 与 `oninput`/`oncursor` 携带 `view_id`。
- **`editor_store.at`**：维护 `active_pane` / `active_view_key`；视图级命令（撤销/重做/剪切/复制/粘贴/全选/折叠/`StructOp`/查找/跳转/符号）路由至 `.active_view_key`，文档级命令（保存/草稿/APE 通知）归属文档。`.SharedSrcChanged(vid)` 与 `.SharedCursorMoved(vid)` 丢弃过期 `vid`。关闭主标签且副视图存活时将副视图升格为主键、解绑旧视图、保留脏态/草稿并跳过 M5 确认与 `reopen_stack`。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与快捷键 | 新增 `view.open-shared-view`（`Ctrl+\`）、`view.focus-shared-view`（`F6`）、`view.close-shared-view` 三项动作与命令面板队列入口 | AC-01 |
| SD-02 | `docs/specs/modules/editor-store.md` 状态与宿主协议 | 记录 `SharedDoc`、`view_bind`/`view_unbind`/`view_state`/`view_deltas`、视图/文档路由与统一跨视图撤销历史 | AC-02～AC-07 |
| SD-03 | `docs/specs/modules/document-safety.md` 文档关闭与释放 | 记录「仅最后视图关闭才触发 M5 保存/确认/草稿清理/reopen_stack/文档释放」、副视图升格与 `view_released` 迟到事件拒收 | AC-05、AC-06 |

## 6. 测试设计

`specs/auto-edit/tests/m7_shared_document_views.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | `Ctrl+\` 打开共享视图，首尾定位后左侧插入并跨视图 `Ctrl+Z` / `Ctrl+Y` | 右侧正文同步、光标按字节偏移正确重定位；跨视图撤销/重做同步回退两视图 | AC-01、AC-02、AC-03 |
| V-02 | 先在单视图编辑再打开共享视图，在副视图按 `Ctrl+Z` | 绑定前单视图历史完整可撤销且同步回主视图 | AC-03 |
| V-03 | 两视图分别折叠不同块并独立执行 `Ctrl+F` | 折叠与查找状态按视图隔离互不串扰；`view_deltas` 非破坏读取 | AC-04 |
| V-04 | 脏文档下关闭一侧视图 | 不弹 M5 确认、不丢脏态与草稿、不入 `reopen_stack`；关闭最后一侧才触发 M5 保护 | AC-05 |
| V-05 | 关闭副视图后向旧 `view_id` 伪造 `view_state`/`view_deltas`/`view_unbind` | 宿主返回 `rejected`（`view_released`），新绑定视图不受影响 | AC-06 |
| V-06 | 共享视图下通过 `F6` 切换焦点并经命令面板执行开/关/焦点命令 | 命令与菜单同源，副视图修改仅标记一次脏态并按规范 `doc_key` 通知 APE | AC-01、AC-07 |
| V-07 | CRLF 文件双视图同步编辑与跨视图撤销重做 | 字节级 `\r\n` 完全保真，无丢 `\r` 或多余脏态 | AC-02、AC-03 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 打开/切换焦点/关闭共享视图动作、快捷键与双视图挂载生效 | `m7_shared_document_views.py` V-01/V-06（`av/merged full` 7/7） | 通过 |
| AC-02 | work | 首尾编辑双向同步、光标/选区/折叠/滚动正确重定位、CRLF 保真 | `auto-ui @ c1de06bdd` `m7_shared_doc_head_tail_edit_relocates_sibling_and_cross_view_undo_redo` (`1.228s`) + V-01 (`line=6 col=2`) / V-07 (`41.18s`) | 通过 |
| AC-03 | work | 共享撤销/重做栈涵盖绑定前单视图历史与双视图跨侧撤销重做 | `m7_shared_doc_prior_single_view_edits_undoable_after_second_view_binds` (`1.437s`) + V-01/V-02/V-07 | 通过 |
| AC-04 | work | 折叠、查找、滚动、预编辑独立且 `view_deltas` 非破坏式读取 | `m7_shared_doc_independent_folds_search_scroll_and_non_stealing_deltas` (`1.244s`) + V-03 (`fold_hidden=2`, not `4`) | 通过 |
| AC-05 | work | 关一侧不丢草稿/不入 `reopen_stack`/不弹 M5 确认；关最后侧才走 M5 保护 | `m7_shared_doc_view_lifecycle_last_view_close_and_released_view_rejection` (`1.107s`) + V-04 | 通过 |
| AC-06 | work | 已释放视图迟到事件与宿主调用拒绝（`view_released`），不影响新视图 | `m7_shared_doc_view_lifecycle_last_view_close_and_released_view_rejection` (`1.107s`) + V-05 | 通过 |
| AC-07 | work | APE 文档事件按规范 `doc_key` 去重不重复通知 | `m7_shared_doc_ape_canonical_doc_key_deduplicates_notifications` (`1.075s`) + V-06 (`edits: 1 vs 0`) | 通过 |
| AC-08 | work | `av`/`rs` × `merged`/`split` 四格通过、`av/merged full` 全过、M5/M6/038/039/040 无回归、`check_full_read` green | nextest `63/63` (`3.604s`)；矩阵 `av/merged full` 7/7 (`6m46s`)、`av/merged core` 5/5、`rs/merged core` 5/5、`av/split core` 5/5、`rs/split core` 5/5；回归 040 `av` 5/5 & `rs` 5/5、039 `av` 5/5、038 `av` 5/5、M6 daily `av` 5/5、M6 find `av` 6/6；M5 `core` 5/6（`V-09a` 夹具 `pick=False`，全部功能子断言 `load/edit/save/disk/cancel=True` 与 `V-09b/c/d/e` 通过，非本期回归）；`check_full_read` green | 通过 |
| AC-09 | review | 独立复核 AC-01～AC-08、SD-01～SD-03 与两仓 diff（零调试残留） | [041-m7-shared-document-views-review.md](../../reviews/041-m7-shared-document-views-review.md) | 通过 |
| AC-10 | merge | 合入主线、报告、路线图计数→41、归档、链接与守卫清理 | `auto-ui @ c1de06bdd`、`auto-edit @ b7162e6` + [041-m7-shared-document-views-report.md](../../reports/041-m7-shared-document-views-report.md) | 通过 |

## 8. 执行步骤

- [x] T-01 · work · 建 `edit-041` 六仓工作树与立项文档 `041-m7-shared-document-views.md`
- [x] T-02 · work · `auto-ui` · 新增 `core/shared_doc.rs` 并接入 `core/mod.rs`、`search.rs`、`structure.rs`、`m5.rs`、`ape.rs` + 5 项单测（`8042b5ffc` + `c1de06bdd`）
- [x] T-03 · work · `auto-ui` · nextest 验证（`63/63`，`3.604s`）与离线构建 `auto-ui-tool.exe`
- [x] T-04 · work · `auto-edit` · `app.at` 增加 3 项共享视图动作、菜单项与双视图条件挂载（`845ae84`）
- [x] T-05 · work · `auto-edit` · `editor_store.at` 实现视图/文档路由、`CloseTab` 升格、迟到事件拒收与命令面板队列接线（`845ae84`）
- [x] T-06 · work · `auto-edit` · 编写并运行 `m7_shared_document_views.py`（`av/merged full` 7/7 + 4 格 `core` 5/5×4）
- [x] T-07 · work · 回归 · `check_full_read` green、PLAN-040 `av/rs` 5/5×2、PLAN-039 `av` 5/5、PLAN-038 `av` 5/5、M6 daily `av` 5/5、M6 find `av` 6/6、M5 `core` 5/6（`V-09a` 夹具 `pick=False`，全部功能子断言及 `V-09b..e` 通过，已记录非回归备注）
- [x] T-08 · work · 更新规范增量 SD-01～SD-03 与计划实测证据
- [x] T-09 · review · 独立复审与文档核验，产 `docs/reviews/041-m7-shared-document-views-review.md`
- [x] T-10 · merge · `--ff-only` 合入、报告、路线图更新（归档计数→41）、归档与 `wt-guard` 清理

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-27 | new | PLAN-041 r1 | pass | work | 依据路线图候选 041 与用户“继续下一步”指令立项；`D:` 可用 200.29 GB，已建立 `edit-041` 六仓隔离工作树后进入执行。 |
| 2026-12-27 | review | PLAN-041 r1 | pass | merge | `review_scope: final` 绑定 `auto-ui @ c1de06bdd`、`auto-edit` impl `845ae84` / docs `4ca2211`、`auto-lang @ abffd3a0fc`；零调试/TODO/新增 `mark_external_dirty` 残留，AC-01～AC-09 与 SD-01～SD-03 全核通过（含 M5 `V-09a` 夹具 `pick=False` 非回归备注），见 [041-m7-shared-document-views-review.md](../../reviews/041-m7-shared-document-views-review.md)。 |
| 2026-12-27 | merge | PLAN-041 r1 | pass | archived | `--ff-only` 合入 `auto-ui master @ c1de06bdd`、`auto-edit main @ b7162e6`（无推送）；归档计数更新至 41，见 [041-m7-shared-document-views-report.md](../../reports/041-m7-shared-document-views-report.md)。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-edit` · T-06 | 验证双 `code_editor` 并排挂载在 `av`/`rs` × `merged`/`split` 四组合下的焦点切换（`F6`）、滚轮与 `CloseTab` 升格表现。 |
