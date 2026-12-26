---
plan_id: PLAN-038
status: executing
feature_name: M7 命令面板与快速打开
author: [Antigravity]
created_at: 2026-12-26
updated_at: 2026-12-26
plan_revision: 1
current_step: 0
total_steps: 10
supersedes_spec_components:
  - docs/specs/modules/actions-dsl.md
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/back-api.md
new_spec_components: []
touched_goals:
  - M7 连续代码编辑
  - 候选 038 命令面板与快速打开
affects:
  - specs/auto-edit/src/back
  - specs/auto-edit/src/front
  - specs/auto-edit/tests
  - docs/specs
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
---

# [PLAN-038] M7 命令面板与快速打开

## 0. 变更摘要

在不展开文件树的前提下，用 `Ctrl+Shift+P` 搜索并执行编辑器命令，用 `Ctrl+P` 按文件名、相对路径与最近使用快速切换或打开工作区深层文件（>4 级），复用官方 `CommandPalette` 公共组件并保证禁用命令不可触发、旧查询结果不覆盖新列表、未保存脏页不丢失。

## 1. 目标

1. 接入 `Ctrl+Shift+P`（`view.command-palette`）与 `Ctrl+P`（`file.quick-open`），与菜单栏动作共用同一 `store.*` 处理器和权限判定。
2. 复用 `auto-ui/packages/command-palette` 的 `local`（命令）与 `provided`（快速打开）双模式，仅在打开时条件挂载，防止关闭态 50 ms 子定时器常驻空转。
3. 后端新增有界、仅读路径元数据的 `GET /api/quick_open_files`，沿用 `fif_skipped` 目录排除规则，支持 >4 级目录与截断提示。
4. 同名文件显示父目录区分；已打开脏页优先激活且保留未保存编辑；快速改写、取消重开不出现陈旧结果覆盖。
5. 通过 Windows `av`/`rs` × `merged`/`split` 四格核心回归与 M5/M6 回归。

## 2. 架构方案

| 责任仓 | 负责范围 | 核验原则 |
|---|---|---|
| `auto-ui` | 在 `is_global_shortcut_when_captured` 补齐 `"Ctrl+Shift+P"` 并加单测；复用现有 `packages/command-palette` | 键盘焦点在编辑器内也能直达 `Ctrl+P` / `Ctrl+Shift+P` |
| `auto-edit` | 后端 `fsys.at`/`api.at` 新增 `quick_open_files`；前端 `app.at`/`editor_store.at` 接入双模式命令面板、快速打开合并排序与 `Escape` 层级 | 零全文读取、零闭态子定时器、权威权限复核与陈旧结果防护 |
| `auto-lang` | 仅校验既有 `fs.list_dir` / A2R 编译兼容性 | 除非出现实测缺口，否则零源码变更 |

## 3. 技术栈

AutoLang / AutoUI、`packages/command-palette`、`ACE/AV` 与 `ACE/A2R`（merged/split）、Rust nextest、Python E2E 测试（`specs/auto-edit/tests/m7_command_palette.py`）。

## 4. 需求分析与背景调查

- **路线图来源**：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)「候选 038 · 命令面板与快速打开」。
- **起始基线**：`auto-edit main @ 1f17199`、`auto-ui master @ 6b3cde565`、`auto-lang master @ 4e0745ae68`（`auto-down @ c4c9e89`、`auto-parser @ 2ecf7a3`、`auto-web @ f5ea253`）。
- **既有复用**：
  - `auto-ui/packages/command-palette` 已提供 `local` / `provided` 双模式、`queryChanged`/`invokeRequested`/`closeRequested`/`error` JSON 协议与 IME 保护。
  - `editor_store.at` 已具备 `OpenPath`、`ActivateAt`、`recents` 与统一 `ActEscape` 消费链；`fsys.at` 已具备 `fs.list_dir` 与 `fif_skipped` 目录排除规则。
  - `devtools.rs::is_global_shortcut_when_captured` 已有 `"Ctrl+P"`，缺 `"Ctrl+Shift+P"`。
- **隔离工作树**：`D:/autostack/.wt/edit-038/`（`auto-edit codex/plan-038`、`auto-ui codex/edit-038-auto-ui`、`auto-lang codex/edit-038-auto-lang` 及 detached 依赖树）。`PLAN-029` 保持暂停未动。

## 5. 详细设计

### 5.1 全局快捷键与条件挂载
- `devtools.rs::is_global_shortcut_when_captured` 新增 `"Ctrl+Shift+P"`。
- `app.at` `actions {}` 新增 `view.command-palette`（`Ctrl+Shift+P` → `.PaletteOpenCommands`）与 `file.quick-open`（`Ctrl+P` → `.PaletteOpenFiles`），并在菜单栏“查看”/“文件”提供同源入口。
- 单个 `CommandPalette` 实例由 `if .store.palette_open` 条件包裹，关闭时不挂载。
- `ActEscape` 优先级：模态确认/FileDialog > `palette_open` > `goto_open` > `find_open` > `diff_open`。

### 5.2 命令面板（`filterMode: "local"`）
- 动态构造当前命令目录（文件/编辑/查找与导航/视图/差异），含中英文 `keywords`、快捷键提示与实时 `disabled` 状态（`tab_count > 0`、`!editor_locked`、`!big`、`reopen_count > 0`、`diff_open` 等）。
- `PaletteInvoke` 校验 `palette_open`、`instanceToken`、`session`、`querySeq`、`query` 与 `baseRevision`，并在执行前重算命令可用性：不可用时返回 `status: "rejected"` 且不触发任何处理器；可用时返回 `accepted`、关闭面板并调用与菜单一致的 `store.*` 处理器。

### 5.3 快速打开（`filterMode: "provided"`）
- 后端 `GET /api/quick_open_files?path=..&query=..&limit=..` 调用 `fsys.quick_open_files_json`：零 `try` 块（A2R 兼容），上限 `limit` 默认 `60`/最大 `200`，扫描上限 `scan_cap = 5000`；复用 `fs.list_dir` + `fif_skipped` + `fs.is_dir` 跳过，严禁读文件内容；按 ASCII 小写分桶排序（`0` 文件名全等 / `1` 前缀 / `2` 子串 / `3` 相对路径子串 / `4` 多词匹配），返回 `{files:[{path,rel,name,dir,rank}], count, scanned, truncated}`。
- 前端合并三组并按规范化路径去重：`open`（已打开标签，脏页带 `● ` 前缀、`id="tab:<idx>"`）、`recent`（MRU 最近文件、`id="path:<abs>"`）、`workspace`（后端枚举结果、`id="path:<abs>"`）。同名文件在 `shortcut` 槽显示相对目录并在 `label` 追加 ` — <dir>`。
- 陈旧结果防护：仅当 `.palette_open && req.session == .palette_session && req.querySeq == .palette_query_seq` 时发布结果与递增 `palette_revision`。`truncated == true` 时在默认 `slot {}` 提示截断与扫描数。
- 选中 `tab:<idx>` 走 `ActivateAt(idx)`，选中 `path:<abs>` 走 `OpenPath(abs)`（已开脏页自动激活且保留编辑）。

### 规范增量

| ID | 目标文件与原契约 | 本期交付变化 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` 动作与 `Escape` 层级 | 新增 `view.command-palette`（`Ctrl+Shift+P`）、`file.quick-open`（`Ctrl+P`）、全局放行 `"Ctrl+Shift+P"` 与 `palette_open` `Escape` 优先级 | AC-01、AC-07 |
| SD-02 | `docs/specs/modules/editor-store.md` 面板与状态契约 | 记录 `CommandPalette` 条件挂载、`local` 权威校验、`provided` 三组去重合并、同名消歧、陈旧结果防护与截断提示 | AC-02～AC-07 |
| SD-03 | `docs/specs/modules/back-api.md` 后端端点契约 | 新增 `GET /api/quick_open_files`（有界、仅元数据、`fif_skipped`、分桶排序、`truncated`） | AC-03、AC-05、AC-06 |

## 6. 测试设计

`specs/auto-edit/tests/m7_command_palette.py`（支持 `--render {av,rs} --topology {merged,split} --suite {core,full}`）：

| ID | 输入与入口 | 期望结果 | 验收 |
|---|---|---|---|
| V-01 | `Ctrl+Shift+P` 搜索中英文关键字并 `Down`/`Up`/`Enter` | 与菜单动作结果一致，面板关闭并恢复编辑器输入 | AC-01、AC-02 |
| V-02 | 零标签状态打开面板并尝试触发禁用命令 | 禁用命令不可触发，直发伪造请求被拒且不改状态 | AC-02 |
| V-03 | >4 级深层目录放置两份同名 `shared.txt`，其中一份已打开并修改 | `Ctrl+P` 列出两份并显示各自目录；选脏页激活不丢编辑，选另一份正常打开 | AC-03、AC-04 |
| V-04 | 快速改写查询、取消并重开查询其他词 | 旧会话/旧序号结果不覆盖新列表，调用使用最新 revision | AC-04 |
| V-05 | 排除目录（`.git`/`node_modules`/`target`/`build`/`dist`/`__pycache__`）与非法 UTF-8 文件 | 排除目录不出现，非法 UTF-8 不报错（仅读元数据） | AC-05 |
| V-06 | 目录含 >70 个匹配 `bulk_` 文件 | 返回 `<= 60` 条、`palette_truncated == true` 且显示截断提示；缩小查询可精确命中 | AC-06 |
| V-07 | 打开查找栏后打开面板并两次按 `Escape` | 首次仅关面板保留查找栏，二次关查找栏；闭态无常驻子定时器 | AC-07 |
| V-08 | 打开并关闭文件进入最近列表，空查询打开 `Ctrl+P` | 已开标签与最近文件按 MRU 去重展示 | AC-03 |

## 7. 验收标准

| ID | owner_stage | 完成条件 | 必要证据 | 状态 |
|---|---|---|---|---|
| AC-01 | work | `Ctrl+Shift+P` 与 `Ctrl+P` 在编辑器聚焦时可达，菜单同源 | V-01 + `auto-ui` 单测 | 待执行 |
| AC-02 | work | 命令面板中英文检索、执行与禁用命令拒绝正确 | V-01、V-02 | 待执行 |
| AC-03 | work | 快速打开合并已开、最近与 >4 级工作区路径，脏页不丢编辑 | V-03、V-08 | 待执行 |
| AC-04 | work | 同名文件消歧，快速改写/取消/重开无陈旧结果覆盖 | V-03、V-04 | 待执行 |
| AC-05 | work | 沿用目录排除规则，仅读元数据不崩非法 UTF-8 | V-05 | 待执行 |
| AC-06 | work | 结果有界并明确提示截断，缩小查询可定位 | V-06 | 待执行 |
| AC-07 | work | `Escape` 分层消费正确，关闭时不挂载（零空转定时器） | V-07 | 待执行 |
| AC-08 | work | `av`/`rs` × `merged`/`split` 四格通过且 M5/M6 无回归、`check_full_read` green | 回归汇总与 nextest | 待执行 |
| AC-09 | review | 独立复核 AC-01～AC-08、SD-01～SD-03 与代码 diff（无调试残留） | `docs/reviews/038-*.md` | 待复审 |
| AC-10 | merge | 合入主线、报告、路线图计数→38、归档、链接与守卫清理 | 合入提交与清理回执 | 待合入 |

## 8. 执行步骤

- [ ] T-01 · work · `auto-ui` · `devtools.rs` 放行 `"Ctrl+Shift+P"` + 单测 + 构建 `auto-ui-tool.exe`（AC-01）
- [ ] T-02 · work · `auto-edit` · `fsys.at`/`api.at` 新增 `quick_open_files` 端点（AC-03、AC-05、AC-06）
- [ ] T-03 · work · `auto-edit` · `app.at` 接入 `command_palette` 条件挂载、动作声明与菜单项（AC-01、AC-07）
- [ ] T-04 · work · `auto-edit` · `editor_store.at` 实现命令面板 `local` 与权威调用校验（AC-02）
- [ ] T-05 · work · `auto-edit` · `editor_store.at` 实现快速打开 `provided` 合并、消歧、陈旧防护、截断与 `ActEscape`（AC-03～AC-07）
- [ ] T-06 · work · 联调 · `av` / `rs` 双轨早期冒烟（确认 `command-palette` A2R 编译与运行）
- [ ] T-07 · work · `auto-edit` · 编写并运行 `m7_command_palette.py`（`av/merged full` + 4 格 `core`）（AC-01～AC-08）
- [ ] T-08 · work · 回归 · `check_full_read`、M5/M6 `core` 与 `auto-ui` nextest（AC-08）
- [ ] T-09 · review · 独立复审与文档核验，产 `docs/reviews/038-m7-command-palette-quick-open-review.md`（AC-09）
- [ ] T-10 · merge · `--ff-only` 合入、报告、路线图更新、归档与 `wt-guard` 清理（AC-10）

## 9. 复审记录

| 日期 | stage | 计划 | outcome | next | 说明 |
|---|---|---|---|---|---|
| 2026-12-26 | new | PLAN-038 r1 | pass | work | 依据路线图候选 038 与用户指令立项；`D:` 已释放至 101.93 GB 可用，建立 `edit-038` 六仓工作树后进入执行。 |

## 10. 待澄清事项

| 责任 | 调查与解除条件 |
|---|---|
| `auto-edit` · T-06 | 实测 `packages/command-palette` 在 `auto run -r rs`（A2R）下的编译与运行时兼容性；若有缺口立即记录精确诊断并退回规划。 |
| `auto-edit` / `auto-ui` · T-07 | 验证关闭 `CommandPalette` 后键盘焦点是否自动回到 `code_editor`。 |
