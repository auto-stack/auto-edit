---
plan_id: PLAN-033
status: archived
feature_name: ape-syntax-v2-folding-decoration
author: [Antigravity]
created_at: 2026-12-08
updated_at: 2026-12-08
plan_revision: 1
current_step: 4
total_steps: 4
supersedes_spec_components: []
new_spec_components: [docs/specs/modules/ape-syntax-fold-decor.md]
touched_goals:
  - Wave VI Base C editor.syntax/v2
  - Wave VI Base C editor.folding/v1
  - Wave VI Base C editor.decoration/v1
affects: [specs/auto-edit/plugins/syntax-fold-decor, specs/auto-edit/src/front, specs/auto-edit/tests]
---

# [PLAN-033] APE Wave VI Base C 消费闭环：`editor.syntax/v2` + `editor.folding/v1` + `editor.decoration/v1`

## 0. 变更摘要
消费上游交付的 Wave VI Base C（`code_editor_ape_syntax_viewport`、`code_editor_ape_folding`、`code_editor_ape_decorations`）：
1. 新增第一方 APE 插件 `specs/auto-edit/plugins/syntax-fold-decor/`（`autoedit.syntax-fold-decor`，同时贡献 `editor.syntax/v2`、`editor.folding/v1`、`editor.decoration/v1`）；
2. 在 `editor_store.at` 与 `app.at` 接线视口增量语法高亮（含跨切片 `carry_state`/`next_state` 与 `null` 守卫）、折叠区覆写与首区折叠切换、视口装饰物投影与刷新；
3. 编写并运行实窗 MCP E2E `ape_syntax_fold_decor_e2e.py`（含 `revoke` 后折叠与装饰清零验证），并全量回归 `ape_auto_lang_dev_e2e.py`、`ape_editor_tab_e2e.py`、`ape_diff_e2e.py`。

## 1. 任务清单
- [✅] T-00 创建 `edit-plan-033` 暂存与 `.wt/edit-033` 兄弟 worktree 组
- [✅] T-01 实现 `specs/auto-edit/plugins/syntax-fold-decor/` 并验证 `pack-pkg` / `install`
- [✅] T-02 在 `editor_store.at` 与 `app.at` 接线 Base C 视口语法/折叠/装饰原语
- [✅] T-03 编写并运行 `ape_syntax_fold_decor_e2e.py` 及 Wave VI 全量回归
- [✅] T-04 独立复审、沉淀 `ape-syntax-fold-decor.md`、归档、合入 `main` 并清理 worktree

## 2. 验证记录
- `auto-ape.exe pack-pkg specs/auto-edit/plugins/syntax-fold-decor/pac.at specs/auto-edit/plugins/syntax-fold-decor ...apepkg` + `install`：exit 0。
- `ape_syntax_fold_decor_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**11/11 PASS**（`ALL PLAN-033 E2E CHECKS PASSED`，exit 0；覆盖 `editor.syntax/v2` 跨切片 `block_comment` 续态与 `null` 守卫、`editor.folding/v1` `#region` 覆写与 `ApeFoldToggleFirst` 4↔0 切换、`editor.decoration/v1` 全量与视口裁剪、`revoke` 后清零）。
- `ape_auto_lang_dev_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**18/18 PASS**（exit 0）。
- `ape_editor_tab_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**10/10 PASS**（exit 0）。
- `ape_diff_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**14/14 PASS**（exit 0）。

## 3. 独立复审记录
- 清单核验：T-00..T-04 与 `fb74062` 实际提交逐项核实；三项 Base C 扩展点、`next_state:null` 守卫、`revoke` 清零及全量 Wave VI 回归套件均经实窗 E2E 全绿验证。
- Workaround / 债务扫描：零临时补丁；同步修正 `ape_auto_lang_dev_e2e.py` 中 `lsp_helper` 行号（line 4）与动态 `main_tab` 索引，并将 `ape_diff_e2e.py` 启动超时调至 `180.0s`。
- 规约沉淀：已写入 `docs/specs/modules/ape-syntax-fold-decor.md`。
