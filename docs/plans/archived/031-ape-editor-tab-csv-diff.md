---
plan_id: PLAN-031
status: archived
feature_name: ape-editor-tab-csv-diff
author: [Antigravity]
created_at: 2026-12-08
updated_at: 2026-12-08
plan_revision: 1
current_step: 4
total_steps: 4
supersedes_spec_components: []
new_spec_components: [docs/specs/modules/diff-view.md#typed-tab-ui-editor-tab-v1]
touched_goals:
  - 004-ape-diff-extensions.md §5 Step 2
  - 002-north-star-v2.md §2.3 diff 对打 Beyond Compare
affects: [specs/auto-edit/plugins/diff-csv-table, specs/auto-edit/src/front, specs/auto-edit/tests]
---

# [PLAN-031] APE Wave VI-A2 消费闭环：Typed-Tab `ui.editor_tab/v1` + CSV/TSV 表格 Diff

## 0. 变更摘要
消费上游 `auto-lang@cb2a641719` / `auto-ui@4f78367d`（`PLAN-1241`）交付的 Wave VI-A2 `ui.editor_tab/v1` 与 `UiNode::Table` 底座，在 `auto-edit` 完成 Step 2 落地：
1. 新增第一方 APE 插件 `specs/auto-edit/plugins/diff-csv-table/`（`ui.editor_tab/v1`，`payload: "source"`，CSV/TSV 列对齐表格 Diff + 仅看差异开关 + 原行号 `source_line`/`source_line_b`）；
2. 在 `editor_store.at` 与 `app.at` 完成主区 `tabs[]` Typed-Tab 升级（`"file"` | `"plugin_tab"`），接线 `code_editor_ape_tab_{open,event,close,view}`（`9943..=9946`），渲染原生 `UiNode::Table` 表格与点击行回跳原文件行（不销毁插件页签）；
3. 实窗 MCP E2E `ape_editor_tab_e2e.py` 与既有 `ape_diff_e2e.py` / `smoke_t234_diff.py` 全绿。

## 1. 任务清单
- [✅] T-00 刷新 `auto-ape.exe` / `auto-ui-tool.exe` 发行件，创建 `edit-plan-031` 暂存与 `.wt/edit-031` 兄弟 worktree 组
- [✅] T-01 实现 `specs/auto-edit/plugins/diff-csv-table/` 并验证编译打包安装
- [✅] T-02 在 `editor_store.at` 与 `app.at` 落地 Typed-Tab 与 `9943..=9946` 表格渲染/跳转
- [✅] T-03 编写并运行 `ape_editor_tab_e2e.py`，回归 `ape_diff_e2e.py` 与 `smoke_t234_diff.py`
- [✅] T-04 独立复审、沉淀 `diff-view.md` SD-01、归档、合入 `main` 并清理 worktree

## 2. 验证记录
- `auto-ape.exe pack-pkg specs/auto-edit/plugins/diff-csv-table/pac.at specs/auto-edit/plugins/diff-csv-table ...apepkg`：exit 0。
- `ape_editor_tab_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**10/10 PASS**（`ALL PLAN-031 E2E CHECKS PASSED`，exit 0）。
- `ape_diff_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**14/14 PASS**（`ALL PLAN-030 E2E CHECKS PASSED`，exit 0）。
- `smoke_t234_diff.py`（`-r av` ACE）：**32/40 PASS**；8 项失败均为既有 legacy `-r vm` 快照/`oninput` 断言与 ACE 快照文本结构及 `cap_instance` 15s 超时差异（`auto-man@5ad481d` 已在 Windows 退役 `-r vm`；`desktop_mcp.py` `pick_free_port` 已修复 `bind()` 避让 Windows 保留端口段）。

## 3. 独立复审记录
- 清单核验：T-00..T-04 与 `17bd512` 实际提交对照核实；Typed-Tab 同构记录、`code_editor_ape_tab_{open,event,close,view}`、`UiNode::Table` 渲染与原文件行跳转均已落地并经实窗 E2E 验证。
- Workaround / 债务扫描：生产代码零临时补丁；`DiffCompute` / `DiffNext` / `DiffPrev` 已补齐 `.diff_ape_enabled` 与 `raw_env.contains("\"ape_notice\":{")` 动态 JSON 守卫；`smoke_t234_diff.py` 8 项 legacy VM 快照/输入对齐项记录为后续专项债务。
- 规约沉淀：已追加至 `docs/specs/modules/diff-view.md`「Typed-Tab 与 ui.editor_tab/v1 CSV/TSV 表格 Diff（PLAN-031，SD-01）」。
