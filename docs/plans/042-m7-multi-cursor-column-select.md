---
plan_id: PLAN-042
status: executing
feature_name: M7 多光标与矩形选区
author: [Antigravity]
created_at: 2026-12-27
updated_at: 2026-12-27
plan_revision: 1
current_step: 1
total_steps: 10
supersedes_spec_components:
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/document-safety.md
new_spec_components: []
touched_goals:
  - M7 连续代码编辑
  - 候选 042 多光标与矩形选区
affects:
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-042] M7 多光标与矩形选区

## 0. 变更摘要

在 PLAN-041 `SharedDoc` 文档/视图解耦底座上，为单视图引入多光标与矩形（列）选区编辑能力：支持 `Alt+J` 添加下一处匹配、`Ctrl+Shift+L` 选中全部匹配、`Ctrl+Alt+ArrowUp/Down` 上下追加光标、`Ctrl+Alt+Shift+Arrow*` 视觉列矩形选择、`Escape` 分层退出（保留主光标），并将多光标批量修改收口为单事务单步撤销/重做（零 `auto-lang` 源码变更，`Ctrl+D` 既有切页行为不变）。

## 1. 目标

1. 在 `auto-ui` 新增 `core/multi_cursor.rs`：按视图管理主/次选区 `SelectionRange` 与矩形选区状态，统一归一化排序/合并重叠与重复选区。
2. 按视觉显示列（Tab 制表位、CJK/East Asian Wide 与 Emoji 宽 2、组合/零宽字符宽 0、短行钳位至行尾）执行列选择与上下追加光标，不切分 UTF-8 码点或 CRLF。
3. 一次输入、删除、剪切、粘贴或行编辑（`toggle_comment`/`indent`/`outdent`）跨越任意多个选区（含 `>= 257` 处匹配）均作为单一边界区间原子提交，形成**单个撤销/重做步骤**，失败或 `stale_revision` 整批拒绝不写。
4. 多行粘贴在行数等于光标数时按行一一分配，否则整段复用插入所有光标处；剪切先获平台确认 `write_confirmed`。
5. IME 预编辑与 `ImeCommit` 仅作用于主选区并重定位次选区，避免重复提交。
6. 与 PLAN-041 `SharedDoc` 协作：兄弟视图仅同步正文变化并保持自身光标数不变；跨视图单步 `Ctrl+Z` 回退整批多光标修改。
7. 保留 `Ctrl+D` 切页、`Escape` 优先级（模态 > 命令面板 > 跳转 > 查找 > Diff > 多光标）；状态栏显示 `N 光标`；`probe` 暴露 `cursor_count` 与 `selections`。
8. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心矩阵、`av/merged full`（7/7）以及 PLAN-041/040/039/038/M6 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | 新增 `core/multi_cursor.rs`；修改 `core/mod.rs`、`core/search.rs`、`core/structure.rs`、`core/shared_doc.rs`、`core/render.rs`、`draw.rs`、`iced/widget.rs`、`iced/renderer/devtools.rs`、`ui/mcp_server.rs` | 单事务原子批量写入、精确视觉列宽、CRLF/UTF-8 保真、IME 主选区单次提交、`SharedDoc` 仅同步正文 |
| `auto-edit` | `app.at` 增加 9 项 `edit.mc-*` 动作/菜单/`on` 委托（保留 `Ctrl+D`）；`editor_store.at` 增单一参数化 `.McOp(op str)`、`ActEscape` 分层退出与命令面板队列；`status_bar.at` 展示 `N 光标` | `PaletteInvoke` MIR 预算安全（全量走 `NavPendingTick` 队列）；零 `else if` 写 `.tabs[...]` |
| `auto-lang` | 保持 detached 基线 `65a33ebc6a`（零源码变更；若编译不兼容再评估回钉） | 不放宽插件批量限制，内置编辑宿主内直写 |

## 3. 技术栈

AutoLang / AutoUI、`code_editor_search`（`auto.widget.editor.search.v1`）、`EditorDrawList.extra_carets`、`SharedDoc`、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E（`specs/auto-edit/tests/m7_multi_cursor.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)「候选 042 · 多光标与矩形选区」。
- **起始基线**：`auto-edit main @ 9771743`、`auto-ui master @ c1de06bdd`、`auto-lang @ 65a33ebc6a`（`auto-down @ ec81459`、`auto-parser @ 1f0973b`、`auto-web @ f5ea253`）。
- **前置依赖**：PLAN-035（匹配）、PLAN-040（行编辑）、PLAN-041（`SharedDoc` 视图隔离与 `FontSystem` 透传）。
- **隔离工作树**：`D:/autostack/.wt/edit-042/`（`auto-edit codex/plan-042`、`auto-ui codex/edit-042-auto-ui` 及 4 个 detached 兄弟依赖树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 多光标与视觉列矩形选区内核（`auto-ui`）
- **`core/multi_cursor.rs`**：维护按视图独立的 `MultiCursorState`（`secondary`、`column_anchor`、`column_head`、`history_meta` 上限 256）。`normalize_selections` 负责钳位至 UTF-8 字符边界、按 `(start, end)` 排序、合并重叠/重复/相邻光标并保留主选区语义。
- **视觉列计算**：`char_display_width` + `line_byte_to_vcol` / `vcol_to_line_byte` 处理 Tab 制表位（`tab_width`）、东亚宽字符/CJK/Emoji（宽 2）、组合/ZWJ/变体选择符（宽 0）以及短行钳位至行尾。
- **单事务原子批量写入（`apply_multi_edits`）**：先对全部选区执行边界/无重叠/非只读/非分页校验（任一失败整批不写）；再计算外包区间 `[first_start, last_end)` 一次拼装 `spliced`，通过单一 `start_change()..finish_change()`、单一 Rope `replace_bytes`、单次版本递增及单次 `notify_shared_edit(..., fs)` 提交；Rope 保留精确 `\r\n`。
- **宿主操作（`code_editor_search`）**：新增 `mc_add_next`、`mc_select_all`（上限 10,000，支持 `>= 257`）、`mc_add_above`、`mc_add_below`、`mc_col_up`/`down`/`left`/`right`、`mc_column_select`、`mc_exit`、`mc_state`。分页/大文件文档拒绝并返回 `unsupported_paged`；`expected_revision` 不匹配拒绝并返回 `stale_revision`。
- **渲染与探针**：`EditorDrawList` 新增 `extra_carets: Vec<CaretDraw>`；`render.rs` 绘制次选区高亮与次光标；`iced/widget.rs` 绘制 `list.extra_carets`；`mcp_server.rs` `probe` 返回 `cursor_count` 与前 32 项 `selections`。

### 5.2 应用层动作、分层退出与状态栏（`auto-edit`）
- **`app.at`**：保留 `view.switch-tab`（`Ctrl+D`）不变；新增 `edit.mc-add-next`（`Alt+J`）、`edit.mc-select-all`（`Ctrl+Shift+L`）、`edit.mc-add-above`（`Ctrl+Alt+ArrowUp`）、`edit.mc-add-below`（`Ctrl+Alt+ArrowDown`）、`edit.mc-col-up`/`down`/`left`/`right`（`Ctrl+Alt+Shift+Arrow*`）、`edit.mc-exit`（`enabled_if: ".store.cursor_count > 1"`）。
- **`editor_store.at`**：新增 `cursor_count`、`mc_last_{op,status,code}` 与单一参数化 `.McOp(op str)`；命令面板条目通过 `.nav_queued_action = "mc:<op>"` 入队由 `NavPendingTick` 消费；`ActEscape` 在 `modal > palette > goto > find > diff` 之后且 `.cursor_count > 1` 时退出多光标。
- **`status_bar.at`**：当 `.store.cursor_count > 1` 时显示 `"${.store.cursor_count} 光标"`。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与快捷键 | 新增 9 项 `edit.mc-*` 动作、全局放行（保留 `Ctrl+D` 切页）、`Escape` 退出层叠优先级与 `NavPendingTick` `"mc:<op>"` 队列派发 | AC-01、AC-06 |
| SD-02 | `docs/specs/modules/editor-store.md` 视图状态与编辑契约 | 记录 `MultiCursorState`、`mc_*` 宿主动作、视觉列矩形选区规则、多行粘贴分发/复制规则、原子单步撤销与 `SharedDoc` 仅同步正文语义 | AC-02～AC-05、AC-07 |
| SD-03 | `docs/specs/modules/document-safety.md` 批量写与 IME 安全 | 记录多光标整批校验/拒绝（`stale_revision` / `unsupported_paged`）、剪切确认与 IME 仅作用于主选区不重复提交 | AC-03、AC-04、AC-05 |

## 6. 测试设计

`specs/auto-edit/tests/m7_multi_cursor.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | `Alt+J` 追加匹配 + `Ctrl+Shift+L` 选中全部 **257** 处 → 输入/退格/粘贴 → `Ctrl+Z` / `Ctrl+Y` | 257 处同时更新，单步 `Ctrl+Z` 全部回退、单步 `Ctrl+Y` 全部重做 | AC-01、AC-03 |
| V-02 | 含中文、emoji、`Tab` 与短行的文本执行 `Ctrl+Alt+Shift+ArrowDown/Right` 列选择并输入前缀 | 视觉列对齐、短行钳位至行尾、零拆分 UTF-8 字节 | AC-02 |
| V-03 | `Ctrl+Alt+ArrowDown/Up` 添加光标，多行粘贴（行数==光标数 vs !=光标数），`Ctrl+C`/`Ctrl+X` | 等行按行分发、不等行整段复用；剪切/复制往返一致 | AC-04 |
| V-04 | 双标签下按 `Ctrl+D`；查找栏开启且处于多光标时连按两次 `Escape` | `Ctrl+D` 仍切页；首次 `Escape` 关查找保留多光标，第二次退出多光标保留主光标 | AC-06 |
| V-05 | `Ctrl+\` 打开共享视图后在主视图 5 光标编辑并从副视图按 `Ctrl+Z` | 副视图仅同步正文（保持 `cursor_count == 1`），跨视图单步撤销回退全部 5 处 | AC-07 |
| V-06 | 3 个非连续光标执行 `Ctrl+/` 行注释；经命令面板执行「选中全部匹配」「退出多光标」 | 3 行一次切换注释；命令面板与快捷键同源 | AC-01、AC-03 |
| V-07 | CRLF 文件多光标输入/删除并单步撤销/重做 | `\r\n` 字节级完全保真 | AC-03 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | 9 项 `edit.mc-*` 动作、快捷键、状态栏 `N 光标` 与命令面板入口生效 | `m7_multi_cursor.py` V-01/V-06 | 待执行 |
| AC-02 | work | 中文/emoji/Tab/短行列选择与上下加光标视觉列精确对齐、零拆分 UTF-8 | `m7_mc_column_select_*` + V-02 | 待执行 |
| AC-03 | work | 257 处批量修改/删除/粘贴/行编辑形成单个撤销步骤，CRLF 保真 | `m7_mc_257_*` + V-01/V-06/V-07 | 待执行 |
| AC-04 | work | 多行粘贴分配/复用正确、剪切须确认、重叠归一化、过期整批拒绝 | `m7_mc_overlap_*` / `m7_mc_multiline_*` + V-03 | 待执行 |
| AC-05 | work | IME 预编辑与提交仅作用于主选区不重复写入次光标 | `m7_mc_ime_*` | 待执行 |
| AC-06 | work | `Ctrl+D` 切页无回归；`Escape` 逐层退出（查找先于多光标）保留主光标 | V-04 | 待执行 |
| AC-07 | work | 与 `SharedDoc` 协作时副视图仅同步正文不串光标，跨视图单步撤销一致 | `m7_mc_shared_doc_*` + V-05 | 待执行 |
| AC-08 | work | `av`/`rs` × `merged`/`split` 四格通过、`av/merged full` 7/7、回归全绿、`check_full_read` green | nextest + 矩阵与回归汇总 | 待执行 |
| AC-09 | review | 独立复核 AC-01～AC-08、SD-01～SD-03 与两仓 diff（零调试残留） | `docs/reviews/042-*.md` | 待复审 |
| AC-10 | merge | 合入主线、报告、路线图计数→42、归档、链接与守卫清理 | 合入提交与清理回执 | 待合入 |

## 8. 执行步骤

- [x] T-01 · work · 建 `edit-042` 六仓工作树与立项文档 `042-m7-multi-cursor-column-select.md`
- [ ] T-02 · work · `auto-ui` · 新增 `core/multi_cursor.rs` 并接入 `mod.rs`/`search.rs`/`structure.rs`/`shared_doc.rs`/`render.rs`/`draw.rs`/`widget.rs`/`devtools.rs`/`mcp_server.rs` + 6 项单测
- [ ] T-03 · work · `auto-ui` · nextest 验证（含 6 项 `m7_mc_*`）与离线构建 `auto-ui-tool.exe`
- [ ] T-04 · work · `auto-edit` · `app.at` 增加 9 项动作/菜单/委托，`status_bar.at` 增 `N 光标`
- [ ] T-05 · work · `auto-edit` · `editor_store.at` 增加 `.McOp(op str)`、`ActEscape` 分层退出与命令面板队列
- [ ] T-06 · work · `auto-edit` · 编写并运行 `m7_multi_cursor.py`（`av/merged full` 7/7 + 四格 `core` 5/5×4）
- [ ] T-07 · work · 回归 · `check_full_read`、PLAN-041 `av/rs`、PLAN-040 `av`、PLAN-039 `av`、PLAN-038 `av`、M6 daily/find `av`
- [ ] T-08 · work · 更新规范增量 SD-01～SD-03 与计划实测证据
- [ ] T-09 · review · 独立复审与文档核验，产 `docs/reviews/042-m7-multi-cursor-column-select-review.md`
- [ ] T-10 · merge · `--ff-only` 合入、报告、路线图更新（归档计数→42）、归档与 `wt-guard` 清理

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-27 | new | PLAN-042 r1 | pass | work | 依据路线图候选 042 与用户“继续”指令立项；`D:` 可用 179.52 GB，已建立 `edit-042` 六仓隔离工作树（`auto-lang @ 65a33ebc6a`）后进入执行。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-ui` · T-03 | 验证 `auto-ui` 针对 detached `auto-lang @ 65a33ebc6a` 离线编译通过；若存在无关上游不兼容则评估回钉至 `abffd3a0fc`。 |
