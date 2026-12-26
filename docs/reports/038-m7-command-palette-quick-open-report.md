# [REPORT] PLAN-038 · M7 命令面板与快速打开

- **交付日期**：2026-12-26
- **计划状态**：`archived`（10/10 项完成，[PLAN-038](../plans/archived/038-m7-command-palette-quick-open.md)）
- **复审结论**：`final pass`（[复审报告](../reviews/038-m7-command-palette-quick-open-review.md)）

## 1. 三仓合入基线（`--ff-only`）

| 仓库 | 默认分支 | 合入前基线 | 合入后 HEAD | 主要变更 |
|---|---|---|---|---|
| `auto-lang` | `master` | `4e0745ae68` | `f6a74c21a8aef711584506ebec3a2e55421049d7` | 修复 `expand_store_call_markers` / `expand_event_store_call_markers` 同级 handler 互调覆盖 outbound 队列 + 单测 |
| `auto-ui` | `master` | `6b3cde565` | `2896d12f4dc679059522811cb9502ea6c10337dc` | `devtools.rs` 放行 `"Ctrl+Shift+P"` 及模态/作用域 `.key_*` 键路由；`ace_node_desktop.rs` 透传 `apply_mcp_fixture` 输入参数并同步 `step_package_lane` 在途根转发帧修订号；`Cargo.lock` 同步 `sha2 0.10.9` |
| `auto-edit` | `main` | `1f17199` | `fe76f253320a408eae77a48fd868f22e9aa2263e`（实现 `ea59873`） | 后端第 17 端点 `GET /api/quick_open_files`（零 `try`、仅元数据、有界）；前端条件挂载官方 `CommandPalette`（36 条命令 `local` 权威校验 + 快速打开 `provided` 三组去重合并、同名消歧、陈旧防护与截断提示）；`m7_command_palette.py` 与 SD-01～SD-03 |

## 2. 验证结果汇总

| 类别 | 命令 / 套件 | 结果 | 耗时 / 关键指标 |
|---|---|---|---|
| 静态门禁 | `tools.bench.bench.check_full_read(Path('specs/auto-edit'))` | `green` | `allowed: ["editor_store.at:2461 (EolConvert)"]`, `violations: []` |
| `auto-lang` 单测 | `ace-av --lib` nextest | **8/8 PASS** | 0.257s（含 `plan038_sibling_handler_call_preserves_prior_outbound_event`） |
| `auto-ui` 单测 | `auto-ui-runtime --lib` nextest（过滤组） | **120/120 PASS** | 9.137s（`m7_palette_*` 均 ≤0.22s） |
| M7 `av/merged core` | `m7_command_palette.py --render av --topology merged --suite core` | **5/5 PASS** | V-01/V-02/V-03/V-05/V-07 |
| M7 `rs/merged core` | `m7_command_palette.py --render rs --topology merged --suite core` | **5/5 PASS** | V-01/V-02/V-03/V-05/V-07（冷 A2R 构建首例 292s，后续 21–47s） |
| M7 `av/merged full` | `m7_command_palette.py --render av --topology merged --suite full` | **8/8 PASS** | V-01～V-07 + V-08 复跑（`open_rows=1, rec_rows=1, open_idx=[14]<rec_idx=[25]`） |
| M7 `av/split core` | `m7_command_palette.py --render av --topology split --suite core` | **5/5 PASS** | V-01/V-05/V-07 + V-02/V-03 复跑（放宽 split 等待窗口） |
| M7 `rs/split core` | `m7_command_palette.py --render rs --topology split --suite core` | **5/5 PASS** | V-01/V-02/V-03/V-05/V-07 |
| M6 回归 | `m6_daily_editing.py --render av/rs --topology merged --suite core` | **5/5 + 5/5 PASS** | 无回归 |
| M6 回归 | `m6_find_replace.py --render av --topology merged --suite core` | **6/6 PASS** | 无回归 |
| M5 回归 | `m5_document_safety.py --render av --topology merged --suite core` | **6/6 PASS** | 1031.7s，无回归 |

## 3. 规范增量（SD-01～SD-03）

- **SD-01**（[actions-dsl.md](../specs/modules/actions-dsl.md)）：`view.command-palette`（`Ctrl+Shift+P`）、`file.quick-open`（`Ctrl+P`）、`"Ctrl+Shift+P"` 全局放行、`Escape` 优先级与 MCP 模态键路由。
- **SD-02**（[editor-store.md](../specs/modules/editor-store.md)）：`CommandPalette` 条件挂载、`local` 权威权限复核、`provided` 三组去重合并、同名消歧、陈旧结果防护、截断提示及 `auto-lang`/`auto-ui` 运行期配合。
- **SD-03**（[back-api.md](../specs/modules/back-api.md)）：第 17 端点 `GET /api/quick_open_files`（零 `try`、`limit` 60/200、`scan_cap=5000`、仅元数据、`fif_skipped` 排除、ASCII 分桶 0..4）。

## 4. 已知保留项与后续

- `PLAN-029` 保持暂停未动（`.wt/edit-029`）。
- 下一步为 M7 候选 `039`（当前文件符号与导航历史），待用户确认后启动。
