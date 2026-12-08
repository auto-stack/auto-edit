---
plan_id: PLAN-032
status: archived
feature_name: ape-auto-lang-dev-pack
author: [Antigravity]
created_at: 2026-12-08
updated_at: 2026-12-08
plan_revision: 1
current_step: 4
total_steps: 4
supersedes_spec_components: []
new_spec_components: [docs/specs/modules/ape-auto-lang-dev.md]
touched_goals:
  - Wave VI Base B process.task/v1
  - Wave VI Base D language.lsp/v1 + on_did_save/on_did_change
affects: [specs/auto-edit/plugins/auto-lang-dev, specs/auto-edit/src/front, specs/auto-edit/tests]
---

# [PLAN-032] APE Wave VI Base B/D 消费闭环：`auto-lang-dev` 自举开发包

## 0. 变更摘要
消费上游交付的 Wave VI Base B（`process.task/v1`：`code_editor_ape_task_{catalog,run,poll,cancel}`）与 Base D（`language.lsp/v1` 深度桥接：`code_editor_ape_lsp_{symbols,navigate,format}` 及 `code_editor_ape_doc_event` 文档保存/变更钩子）：
1. 新增第一方 APE 插件 `specs/auto-edit/plugins/auto-lang-dev/`（`autoedit.auto-lang-dev`，`process.task/v1` + `language.lsp/v1` + `editor.outline/v1` 双轨兜底，`activation_events: ["on_did_save:.at", "on_did_change:auto"]`）；
2. 在 `editor_store.at` 与 `app.at` 落地任务目录/运行/轮询/取消、构建输出与 Problems 跳转抽屉、双轨大纲（LSP 符号优先、syntax_fallback 兜底）、F12 定义跳转、LSP 文档格式化与 `WriteFidelity`/`SrcChanged` 文档事件钩子；
3. 编写并运行实窗 MCP E2E `ape_auto_lang_dev_e2e.py`（真实 stdio `auto-lsp` + `auto` 任务与双轨兜底），并回归 `ape_editor_tab_e2e.py` 与 `ape_diff_e2e.py`。

## 1. 任务清单
- [✅] T-00 创建 `edit-plan-032` 暂存与 `.wt/edit-032` 兄弟 worktree 组
- [✅] T-01 实现 `specs/auto-edit/plugins/auto-lang-dev/` 并验证 `pack-pkg` / `install`
- [✅] T-02 在 `editor_store.at` 与 `app.at` 接线 Base B 任务抽屉与 Base D LSP/文档事件桥接
- [✅] T-03 编写并运行 `ape_auto_lang_dev_e2e.py`，回归 `ape_editor_tab_e2e.py` 与 `ape_diff_e2e.py`
- [✅] T-04 独立复审、沉淀 `ape-auto-lang-dev.md`、归档、合入 `main` 并清理 worktree

## 2. 验证记录
- `auto-ape.exe pack-pkg specs/auto-edit/plugins/auto-lang-dev/pac.at specs/auto-edit/plugins/auto-lang-dev ...apepkg` + `install`：exit 0。
- `ape_auto_lang_dev_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**18/18 PASS**（`ALL PLAN-032 E2E CHECKS PASSED`，exit 0；覆盖 `auto.check` 问题解析与跳转、`auto.run` 取消、`auto-lsp` 符号/F12/格式化、`ActSave`→`did_save` 实落盘与 marker、无 LSP 时 `syntax_fallback` 双轨兜底）。
- `ape_editor_tab_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**10/10 PASS**（exit 0）。
- `ape_diff_e2e.py`（`-r av` ACE 实窗 MCP E2E）：**14/14 PASS**（exit 0）。

## 3. 独立复审记录
- 清单核验：T-00..T-04 与 `7f96732` 实际提交逐项核实；`.ws_dir` 域对齐、`TaskApplyPollJson` 空值守卫、`LspFormat` 逆序应用编辑与 `WriteFidelity`/`SrcChanged` 钩子均已就位并经实窗 E2E 全绿验证。
- Workaround / 债务扫描：零临时补丁；`Window.launch` 补充早退进程检测，消除编译错误时的 120s 盲等。
- 规约沉淀：已写入 `docs/specs/modules/ape-auto-lang-dev.md`。
