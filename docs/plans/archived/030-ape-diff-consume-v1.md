---
plan_id: PLAN-030
status: archived
feature_name: ape-diff-consume-v1
author: [Antigravity]
created_at: 2026-12-05
updated_at: 2026-12-05
plan_revision: 1
current_step: 5
total_steps: 5
supersedes_spec_components: [docs/specs/modules/diff-view.md, docs/upstream/2026-12-ape-diff-supply.md]
new_spec_components: []
touched_goals:
  - 004-ape-diff-extensions.md §4 Step 1
  - 002-north-star-v2.md §2.3 diff 对打 Beyond Compare
affects: [specs/auto-edit/plugins, specs/auto-edit/src/front, specs/auto-edit/tests]
---

# [PLAN-030] APE Wave VI-A1 消费闭环：JSON/TOML 语义 Diff + 忽略规则

## 0. 变更摘要

消费上游 `auto-lang@0e1041e099` / `auto-ui@d13c1cf5`（`PLAN-1239`）交付的 Wave VI-A1 Diff 扩展底座，在 `auto-edit` 完成 Step 1 端到端闭环：
1. 新增两套第一方 APE Diff 插件包：`specs/auto-edit/plugins/diff-filters/`（`diff.filter/v1`，忽略前导/尾随空白、`//`/`#` 行注释、ISO 时间戳）与 `specs/auto-edit/plugins/diff-json-toml/`（`diff.provider/v1`，`payload: "source"`，键序无关 JSON/TOML 语义规范化并保留 `orig_line_a/b` 原行号映射）；
2. 在 [editor_store.at](../../specs/auto-edit/src/front/editor_store.at) 与 [app.at](../../specs/auto-edit/src/front/app.at) 接线 `code_editor_ape_diff_catalog`（`9927`）与 `code_editor_ape_diff`（`9928`），提供顶栏模式切换（语义 Diff ↔ 原生文本）、忽略次要差异开关（`F7`/`Shift+F7` 跳过次要 hunk）、`orig_lo`/`orig_ro` 原行号跳转与 `DiffSaveHook` 自动重比，以及可见降级提示；
3. 保持非 `AUTO_APE_ROOT` 路径与 `T15/T16`（`smoke_t234_diff.py`）零回归。

## 1. 验收标准

| ID | owner_stage | 完成条件 |
|---|---|---|
| AC-01 | work | `auto-ui-tool.exe`（`--features ape-av`）与 `auto-ape.exe`（`--features av`）构建就绪。 |
| AC-02 | work | `autoedit.diff-filters` 与 `autoedit.diff-json-toml` 打包、安装并可在 `auto-ape` 沙箱加载运行；`diff_provider.at` 支持真实嵌套 JSON 与分节 TOML 键序无关规范化及语法错诊断回退。 |
| AC-03 | work | `EditorStore` 与 `App` 接线 `9927`/`9928`、`DiffToggleProvider` / `DiffToggleHideUnimportant`、`F7`/`Shift+F7` 次要 hunk 跳过、`DiffEditJumpAt` 原行号回跳与 `DiffSaveHook` 重比，降级提示绝不静默。 |
| AC-04 | work | 实窗 E2E `ape_diff_e2e.py` 6 项全绿（目录发现、JSON 语义 diff+切换+回跳保存重比、TOML 语义 diff、`.at` 忽略次要+跳过 hunk、非法 JSON 自动降级、关闭清态）。 |
| AC-05 | work | 既有 `smoke_t234_diff.py` 回归全绿，非 APE 路径零退化。 |
| AC-06 | review/merge | 独立复审通过，沉淀 `PLAN-030` SD-01 至 `diff-view.md` 及 Wave VI-A1 消费回执至 `2026-12-ape-diff-supply.md`，归档计划、合入 `main` 并清理 worktree。 |

## 2. 执行步骤

- [x] T-00 提交设计/供料文档并建立 `.worktree/plan-030` 与 `auto-lang` 目录联接
- [x] T-01 构建上游 `auto-ui-tools --features ape-av` 与 `auto-ape --features av`
- [x] T-02 编写 `diff-filters` 与 `diff-json-toml` 第一方 APE 插件并验证编译打包
- [x] T-03 在 `editor_store.at` 与 `app.at` 接线 `9927`/`9928`、UI 切换与原行号编辑回环
- [x] T-04 编写并运行 `ape_diff_e2e.py` 实窗 E2E 与 `smoke_t234_diff.py` 回归测试
- [x] T-05 独立复审、沉淀规范与消费回执、归档、合入 `main` 与清理 worktree

## 3. 复审与验收结果

- **实窗 E2E**：`specs/auto-edit/tests/ape_diff_e2e.py`（`auto-ui-tool.exe --release --features ape-av`）14/14 PASS。
- **既有回归**：`specs/auto-edit/tests/smoke_t234_diff.py`（`auto-ui-tool.exe --release --features ape-av`，`AUTO_APE_ROOT` 未设）`RESULT: ALL PASS`。
- **规范沉淀**：`docs/specs/modules/diff-view.md`（`PLAN-030 SD-01`）与 `docs/upstream/2026-12-ape-diff-supply.md`（Wave VI-A1 消费回执）。
