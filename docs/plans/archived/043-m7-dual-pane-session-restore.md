---
plan_id: PLAN-043
status: archived
feature_name: M7 双栏编辑与会话恢复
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
  - 候选 043 双栏编辑与会话恢复
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-043] M7 双栏编辑与会话恢复

## 0. 变更摘要

基于 PLAN-041 `SharedDoc` 文档/视图解耦与 PLAN-042 多光标内核，在 `auto-edit` 根视图落地左右双栏编辑组、按组标签条、键盘切焦/移页/调宽/合并、以及向后兼容的 `auto-edit-session.json` 双栏布局与每栏光标会话恢复。保存、另存、查找、导航、关闭其他标签与退出均按活动视图与真实文档处理，共享文档绝不重复询问或重复保存。`auto-lang` 保持零源码变更；`auto-ui` 仅补充 `Ctrl+Alt+ArrowLeft` / `Ctrl+Alt+ArrowRight` 全局放行。

## 1. 目标

1. 支持左右两组并排编辑：同一文件可在右栏以 `SharedDoc` 副视图打开，不同文件可分别在左右栏独占打开。
2. 支持键盘切焦点（`Ctrl+1` 左栏、`Ctrl+2` 右栏、`F6` 切换）、移动标签（`Ctrl+Alt+ArrowRight` / `Ctrl+Alt+ArrowLeft`）、调整栏宽（`w-3/10`..`w-7/10`，步进 10%）、合并与关闭右栏。
3. 严格保持 `.tabs` 为单一真实打开文档表（每 `(doc_id, gen)` 一项），`.tab` 始终指向活动栏当前文档索引，`.active_view_key` 始终指向活动栏当前视图键。
4. 两栏各自独立的查找/折叠/多光标状态不串扰；同一共享文档仅同步正文并保留单步跨视图撤销/重做。
5. 关闭一栏/关闭单页/取消退出/保存失败均不丢失未保存编辑且不重复询问共享文档；兼容 PLAN-041 V-04 副视图升格与 V-05 过期 `view_id` 丢弃。
6. `SessionSave` / `LoadWorkspace` 向后兼容持久化并恢复双栏开关、比例、焦点栏、左右组文档及每栏光标位置（缺失文件优雅回退单栏，不覆盖草稿恢复内容）。
7. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心矩阵、`av/merged full`（7/7）以及 PLAN-042/041/040/039/038/M6 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | `devtools.rs` 增补 `"Ctrl+Alt+ArrowLeft"` / `"Ctrl+Alt+ArrowRight"` 至 `is_global_shortcut_when_captured` + 单测 `test_plan043_split_pane_global_shortcuts` | 仅 1 文件外科改动；既有 `Ctrl+1`/`Ctrl+2`/`Ctrl+\`/`F6`/`SharedDoc`/`w-N/10` 全部复用 |
| `auto-edit` | 根视图双栏布局（不用 `DockLayout` 包裹编辑器，规避 Plan 449 快照不可见与动态标签限制）；`editor_store.at` 维护单一 `.tabs` + `left_docs`/`right_docs`/`right_views` + `SplitOp(op)` + 会话 `split` 对象 | 兼容 PLAN-041 `shared_view_*` 与 `right_cb_token`；`PaletteInvoke` 全量走 `NavPendingTick` 队列 |
| `auto-lang` | 保持 detached 基线 `65a33ebc6a`（零源码变更） | 不改运行时 |

### DockLayout 评估结论

`auto-ui/packages/dock-layout` 面向编译期静态工作台面板（`slot (name: "panel-*")`），不支持动态每栏文档标签条与 `SharedDoc` 视图绑定，且将其包裹在编辑器外会违背 Plan 449 根视图 MCP 快照定位约束。因此本期采用原生根视图双栏容器 + `style_iced_adapter.rs` 既有 `w-N/10`（`IcedSize::FillPortion(n)`）。

## 3. 技术栈

AutoLang / AutoUI、`SharedDoc`（`view_bind`/`view_unbind`/`view_focus`）、`MultiCursorState`、`w-N/10` `FillPortion`、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E（`specs/auto-edit/tests/m7_dual_pane_session.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../../strategy/004-m5-m9-roadmap.md)「候选 043 · 双栏编辑与会话恢复」。
- **起始基线**：`auto-edit main @ d476c88`、`auto-ui master @ f0a4daad8`、`auto-lang @ 65a33ebc6a`（`auto-down @ ec81459`、`auto-parser @ 1f0973b`、`auto-web @ f5ea253`）。
- **前置依赖**：PLAN-036（关闭流程）、PLAN-039（导航）、PLAN-041（`SharedDoc`）、PLAN-042（多光标）。
- **隔离工作树**：`D:/autostack/.wt/edit-043/`（`auto-edit codex/plan-043`、`auto-ui codex/edit-043-auto-ui` 及 4 个 detached 兄弟树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 全局快捷键补全（`auto-ui`）
- `crates/auto-ui-runtime/src/ui/iced/renderer/devtools.rs`：向 `is_global_shortcut_when_captured` 增加 `"Ctrl+Alt+ArrowLeft"`、`"Ctrl+Alt+ArrowRight"`；新增单测 `test_plan043_split_pane_global_shortcuts`。

### 5.2 双栏文档组与单一真实表（`auto-edit`）
- `.tabs` 保持单一真实文档列表；新增 `split_open`、`split_ratio`（30..=70，步进 10）、`split_left_style` / `split_right_style`（`"w-N/10 h-full"`）、`left_docs`、`right_docs`、`left_active_doc`、`right_active_doc`、`right_views`（共享副视图记录 `{doc_id, gen, view_key, view_id, doc_key, cline, ccol}`）、`left_tab_items`、`right_tab_items`、`left_active_key/lang/readonly`、`right_cb_token`、`split_last_{op,status,code}`。
- **焦点不变量**：`.tab` 恒为当前焦点栏活动文档在 `.tabs` 的索引；`.active_key = .tabs[.tab].key`；`.active_view_key` 为左栏 `left_active_key` 或右栏 `shared_view_key`。
- **PLAN-041 兼容**：`right_cb_token` 在右栏活动文档共享时取 `rv.view_id`（`> 0`），独占时取 `-doc_id`（`< 0`）；`SharedSrcChanged(tok)` / `SharedCursorMoved(tok)` 仅接受 `tok == .right_cb_token`，确保旧 `view_id` 回调持续被丢弃。左栏关闭共享文档且右栏仅含该文档时，保持 PLAN-041 V-04 副视图升格语义。
- **`SplitOp(op)`**：支持 `focus_left`、`focus_right`、`move_right`、`move_left`、`widen_left`、`widen_right`、`reset_ratio`、`merge`、`open_in_right`、`close_right`；命令面板通过 `.nav_queued_action = "split:<op>"` 入队由 `NavPendingTick` 消费。
- **关闭与退出**：关闭共享文档的任一视图仅解绑/移除该侧且不弹 M5 确认；关闭独占脏文档（含 `ActCloseSharedView` 关闭含独占脏页的右栏）走标准 M5 确认链，取消或保存失败保留面板与文档可继续编辑；`CloseOthersTabs` 在双栏下限定于活动栏组内。

### 5.3 会话持久化与恢复
- `SessionSave` 在 `auto-edit-session.json` 增写向后兼容 `split: {open, ratio, active_pane, left, left_active, right, right_active}`（写入前同步左右栏活动光标 `(cline, ccol)`）。
- `LoadWorkspace` 在 `RestoreDrafts()` 后恢复 `split`（过滤不存在文件，跳过覆盖草稿恢复为 `ready` 的文档），为共享活动右栏视图调用 `view_bind`，并按栏恢复光标与焦点；若任一栏为空则优雅退回单栏。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与快捷键 | 新增 `view.focus-left-pane`（`Ctrl+1`）、`view.focus-right-pane`（`Ctrl+2`）、`view.move-tab-right`（`Ctrl+Alt+ArrowRight`）、`view.move-tab-left`（`Ctrl+Alt+ArrowLeft`）、`view.split-widen-left/right`、`view.split-reset-ratio`、`view.merge-panes` 及 `"split:<op>"` 队列派发 | AC-01、AC-02 |
| SD-02 | `docs/specs/modules/editor-store.md` 视图与会话契约 | 记录单一 `.tabs` + 左右组模型、焦点不变量、`right_cb_token` 兼容、`SplitOp(op)` 与 `auto-edit-session.json` `split` 字段持久化/恢复 | AC-01～AC-06 |
| SD-03 | `docs/specs/modules/document-safety.md` 视图关闭与退出 | 记录双栏下共享文档零重复确认/保存、独占脏文档关闭/取消退出保护、以及草稿恢复优先于文件重装 | AC-04、AC-05 |

## 6. 测试设计

`specs/auto-edit/tests/m7_dual_pane_session.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | 左栏开 A → `Ctrl+\` 右栏开 A → 右栏打开 B 并切回 A | 同文档共享同步且单步跨视图撤销，切 B 后左 A 右 B 独立并存 | AC-01、AC-03 |
| V-02 | 双栏下 `Ctrl+1`/`Ctrl+2`/`F6` 切焦、`Ctrl+Alt+ArrowLeft/Right` 移页 | 活动栏与 `.active_view_key` 精确对齐，移页后组归属与空栏自动合并正确 | AC-02 |
| V-03 | 双栏下在左/右栏独立执行折叠、查找与多光标 | 两栏折叠/查找/多光标互不串扰 | AC-03 |
| V-04 | 共享脏文档与独占脏文档关闭、取消关闭/取消退出后继续编辑 | 共享文档单侧关闭不弹确认；独占脏页取消后保留并可继续编辑；退出不重复询问/保存共享文档 | AC-04 |
| V-05 | 调整栏宽后保存并重启，恢复双栏布局、比例、焦点、每栏光标与磁盘内容 | `split_open`/`split_ratio`/`active_pane`/左右文档集/光标与文件内容全部精确恢复 | AC-05、AC-06 |
| V-06 | 命令面板执行分栏命令与 `CloseOthers` 限定当前栏组 | 命令面板同源执行；`CloseOthers` 仅处理活动栏组 | AC-02、AC-04 |
| V-07 | 会话中引用已删除文件时启动恢复 | 缺失文件安全剔除，任一栏为空时优雅退回单栏不崩溃 | AC-06 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 原生根视图双栏挂载、右栏标签条、同文档共享与异文档并排工作正常 | `m7_dual_pane_session.py` V-01（`av/merged full` 7/7） | 通过 |
| AC-02 | work | `Ctrl+1`/`Ctrl+2`/`F6` 切焦、`Ctrl+Alt+Arrow*` 移页、调宽、合并与命令面板入口生效 | `auto-ui` `test_plan043_split_pane_global_shortcuts` + V-02/V-06 | 通过 |
| AC-03 | work | 两栏查找、折叠、多光标互不串扰，同文档跨视图单步撤销一致 | V-01/V-03（四格全过） | 通过 |
| AC-04 | work | 共享文档不重复询问/保存，独占脏文档关闭/取消退出后仍可继续编辑 | V-04/V-06 + `m7_shared_document_views` `av`/`rs` 5/5×2 | 通过 |
| AC-05 | work | 栏宽调整与重启会话恢复（布局/比例/焦点/光标/草稿与磁盘内容）精确一致 | V-05（`w-6/10 | w-4/10`、`left (3,2)`、`right (2,3)`） | 通过 |
| AC-06 | work | 缺失文件或旧版无 `split` 字段会话优雅回退，不覆盖草稿恢复内容 | V-05/V-07 | 通过 |
| AC-07 | work | `av`/`rs` × `merged`/`split` 四格通过、`av/merged full` 7/7、全部回归与 `check_full_read` 全绿 | nextest `22/22` (`5.818s`) + `m7_dual_pane` `27/27` + 8 回归 `41/41` + `check_full_read` `green` | 通过 |
| AC-08 | review | 独立复核 AC-01～AC-07、SD-01～SD-03 与两仓 diff（零调试残留） | [043-m7-dual-pane-session-restore-review.md](../../reviews/043-m7-dual-pane-session-restore-review.md)（final `pass`） | 通过 |
| AC-09 | merge | 合入主线、报告、路线图计数→43、归档、链接与守卫清理 | `auto-ui 4f4f61818`、`auto-edit 0a31d52` + [报告](../../reports/043-m7-dual-pane-session-restore-report.md) | 通过 |

## 8. 执行步骤

- [x] T-01 · work · 建 `edit-043` 六仓工作树与立项文档 `043-m7-dual-pane-session-restore.md`（`2b6a4c8`）
- [x] T-02 · work · `auto-ui` · `devtools.rs` 增补 `"Ctrl+Alt+ArrowLeft"` / `"Ctrl+Alt+ArrowRight"` 全局放行 + 单测（`b3f49d8cc`）
- [x] T-03 · work · `auto-ui` · nextest 验证 `devtools | m7_mc_ | shared_doc` `22/22`（`5.818s`）与离线构建 `auto-ui-tool.exe`
- [x] T-04 · work · `auto-edit` · `editor_store.at` 实现双栏文档组、`SplitOp`、关闭/退出保护与会话持久化恢复（`0462c63`）
- [x] T-05 · work · `auto-edit` · `app.at` 增加双栏动作/菜单/根视图布局/右栏标签条与 `status_bar.at` 栏位指示（`0462c63`）
- [x] T-06 · work · `auto-edit` · 编写并运行 `m7_dual_pane_session.py`（`av/merged full` 7/7 `523.0s` + 四格 `core` 5/5×4：`av/merged 315.2s`、`rs/merged 327.0s`、`av/split 296.1s`、`rs/split 321.0s`）
- [x] T-07 · work · 回归 · `check_full_read` `green`、PLAN-041 `av` 5/5（`192.4s`）/`rs` 5/5（`488.2s`）、PLAN-042 `av` 5/5（`187.1s`）、PLAN-040 `av` 5/5（`297.2s`）、PLAN-039 `av` 5/5（`386.9s`）、PLAN-038 `av` 5/5（`401.9s`）、M6 daily `av` 5/5（`405.3s`）、M6 find `av` 6/6（`484.0s`）
- [x] T-08 · work · 更新规范增量 SD-01～SD-03 与计划实测证据
- [x] T-09 · review · 独立复审与文档核验，产 `docs/reviews/043-m7-dual-pane-session-restore-review.md`（final `pass`）
- [x] T-10 · merge · `--ff-only` 合入（`auto-ui 4f4f61818`、`auto-edit 0a31d52`）、报告、路线图更新（归档计数→43）、归档与 `wt-guard` 清理

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-27 | new | PLAN-043 r1 | pass | work | 依据路线图候选 043 与用户“推进”指令立项；`D:` 可用 118.39 GB，已建立 `edit-043` 六仓隔离工作树（`auto-lang @ 65a33ebc6a`）并确认不采用 `DockLayout` 包裹编辑器后进入执行。 |
| 2026-12-27 | work | PLAN-043 r1 | execution_done | review | 完成 `auto-ui @ b3f49d8cc`（nextest 22/22、`5.818s`）与 `auto-edit @ 0462c63`（修复 `[]int`/`??` 静态类型、`rleft/rright` use-after-move、`SplitOp` 与 `PaletteDispatchCommand` MIR 预算、`CloseTab` PLAN-041 V-04 兼容守卫与 `SyncActiveViewKey` 单栏键同步）；`m7_dual_pane_session.py` `av/merged full` 7/7 + 四格 `core` 5/5×4 + 8 项回归 41/41 + `check_full_read` `green`，SD-01～SD-03 已落盘。 |
| 2026-12-27 | review | PLAN-043 r1 | final `pass` | merge | `auto-ui` 变基至 `93586737f`（`b3f49d8cc = 4f4f61818` via `range-diff`，nextest `22/22` in `3.917s`）；两仓 diff、AC-01～AC-07 与 SD-01～SD-03 复核通过（零调试残留），详见[复审报告](../../reviews/043-m7-dual-pane-session-restore-review.md)。 |
| 2026-12-27 | merge | PLAN-043 r1 | archived | done | 两仓 `--ff-only` 合入（`auto-ui master @ 4f4f61818`、`auto-edit main @ 0a31d52`，`auto-lang` `65a33ebc6a` 零变更，不推送）；交付报告见 [043-m7-dual-pane-session-restore-report.md](../../reports/043-m7-dual-pane-session-restore-report.md)，路线图归档计数更新至 43，下一候选 `044`。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-edit` · T-06 | 已解除：V-05 在 `av`/`rs` × `merged`/`split` 全部实测确认 `style: "${.store.split_left_style}"`（`w-6/10 h-full | w-4/10 h-full`）动态调宽生效。 |
