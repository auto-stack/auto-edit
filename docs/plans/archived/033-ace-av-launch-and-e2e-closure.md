---
plan_id: PLAN-033
status: archived
feature_name: ace-av-launch-and-e2e-closure
author: [Antigravity]
created_at: 2026-12-08
updated_at: 2026-12-08
plan_revision: 1
current_step: 4
total_steps: 4
supersedes_spec_components: []
new_spec_components: [docs/designs/005-ace-a2r-rs-route.md]
touched_goals:
  - ACE/AV launch closure for auto-edit (merged & split)
  - ACE/A2R (-r rs) architecture & roadmap design
affects: [docs/designs, docs/plans, specs/auto-edit/pac.at, specs/auto-edit/README.md, specs/auto-edit/tests]
---

# [PLAN-033] ACE/AV 启动与 E2E 全链路收口 + ACE/A2R (`-r rs`) 路线设计

## 0. 变更摘要

1. **上游 ACE/AV 运行时修复（已落地并合入）**：
   - `auto-lang@bd56a33d95` (`fix(ace): guard missing/null Dyn member chains on LHS of ??`)：修复 `resolve_dyn_coalesce_lhs` 在 `??` 左侧为 `Dyn`/`Object` 成员链时提前触发 `ObjectGet` 导致 `TrapKind::DynTypeMismatch` / `TrapKind::ObjectMissing` 的问题，解决 `DiffCompute`（APE 路径 `ape_notice == null` 与原生 `diff_files` 缺失 `active_provider`/`important_adds`/`orig_lo` 等字段）崩溃。
   - `auto-lang@63aa44b808` (`fix(av): reclaim slot_bytes in commit_slot_write when shrinking a slot`)：修复 `commit_slot_write` 在槽位缩小时未扣减 `st.slot_bytes` 的账本泄漏，防止循环重写在 600+ 行 diff 下触发 64 MiB `SlotBytes` 误拒。
   - `auto-lang@d05b883f5a` (`fix(age): compact live_view static command cells to avoid MAX_LIST_ELEMS on large views`)：将 `live_view` 静态指令头（`\u{1f}E\u{1f}...` / `\u{1f}X\u{1f}...` / `\u{1f}P\u{1f}...`）压为单 cell，消除 600 行多列 diff 视图撞破 `MAX_LIST_ELEMS = 65536` 的问题。
   - `auto-ui@bdcabbf3` (`fix(ace): promote plain ${...} strings inside view blocks to f-strings`)：在 `ace_source_prep.rs` 新增 `promote_view_interpolated_strings`，将 `view { ... }` 块中未带 `f` 前缀的 `"…${…}…"` 提升为 `f"…${…}…"`（保留 `on {}` / `model {}` / `actions {}` / 已有 `f"..."` / 转义 `"\${...}"` 原样），修复状态栏 `EOL LF`、`1:1`、Console `edits: 0` 与 Diff 视图字面量 `${...}` 问题。
   - `auto-ui@5598b823` (`fix(ace): dispatch Input/Textarea on_text in MCP devtools and raise desktop SLOT_BYTES to 256 MiB`)：修复 MCP `autoui_type` 在 ACE/AV 帧未触发 `Input`/`Textarea` `on_text` 回调的问题，并将桌面 `SLOT_BYTES` 从 64 MiB 提升至 256 MiB 以容纳单帧多轮 `store.*()` 共享 `Rc` 列表账本。
2. **`auto-edit` 仓库迁移与测试收口**：
   - 更新 [pac.at](../../specs/auto-edit/pac.at) 头部注释与 [README.md](../../specs/auto-edit/README.md) `How to Run`（保留 `pac.at` `render: ["vm","vue"]` 声明不变，因 `auto-man` 禁止在 `pac.at` 中写 `"av"`，`-r av` 仅作为 CLI 运行期覆盖）。
   - 将活跃桌面测试套件中的 `-r vm` 参数化为 `os.environ.get("AUTO_RENDER", "av")`（默认 `"av"`），并将服务就绪超时提升至 `>= 120s`，在 `smoke_t234_diff.py` / `smoke_t345_dirdiff.py` 中兼容 ACE/AV 快照的 `button #` 节点格式。
3. **ACE/A2R 路线设计文档**：
   - 撰写 [005 · ACE/A2R (`-r rs`) 启动路线架构与分期设计](../designs/005-ace-a2r-rs-route.md)，明确 `auto run -r rs`（新版 ACE/A2R）与 `auto run -r rust`（旧版 A2R）的过渡双轨与退役删除策略（对齐 `-r av` vs `-r vm`），并拆解 4 大架构阻塞与 W1–W4 实施路线图。

## 1. 验收标准

| ID | 完成条件 | 状态 |
|---|---|---|
| AC-01 | `auto-ui-tool.exe`（`--features ape-av` release & debug）与 `auto.exe`（`auto-man`）重编就绪，包含 `auto-lang@{bd56a33d95,63aa44b808,d05b883f5a}` 与 `auto-ui@{bdcabbf3,5598b823}`。 | done |
| AC-02 | `auto run -r av`（merged 默认）与 `auto run -r av --no-merge`（split）均可无报错启动 `auto-edit`，`autoui_snapshot` 正常渲染 `EOL LF`、`1:1`、`edits: 0` 且零原始 `${`。 | done |
| AC-03 | `ape_diff_e2e.py`（Wave VI-A1 全 6 项）与 `ape_editor_tab_e2e.py`（Wave VI-A2）在 `-r av` 下全绿通过。 | done |
| AC-04 | `smoke_t234_diff.py` 在 `-r av` 下 `RESULT: ALL PASS`，且 `scripts/regen_vue.py --build` 生成 4 个 Vue 组件零回归。 | done |
| AC-05 | `docs/designs/005-ace-a2r-rs-route.md` 完成并覆盖 `-r rs` vs `-r rust` 契约、4 大阻塞分析与 4 期路线图。 | done |
| AC-06 | 独立复审通过，记录最终实测结果并归档至 `docs/plans/archived/033-ace-av-launch-and-e2e-closure.md`，合入 `main` 并清理 worktree。 | done |

## 2. 执行步骤

- [x] T-01 上游修复 `auto-lang@{bd56a33d95,63aa44b808,d05b883f5a}` 与 `auto-ui@{bdcabbf3,5598b823}` 合入主干
- [x] T-02 重编 `auto-ui-tool.exe`（release/debug `--features ape-av`）并验证 `auto run -r av`（merged / `--no-merge`）
- [x] T-03 在 `.worktree/plan-033` 迁移 `specs/auto-edit` 文档/测试至 `-r av` 并撰写 `docs/designs/005-ace-a2r-rs-route.md`
- [x] T-04 运行 `ape_diff_e2e.py`、`ape_editor_tab_e2e.py`、`smoke_t234_diff.py` 与 `regen_vue.py --build` 验收
- [x] T-05 独立复审、记录实测结果、归档计划、合入 `main` 并清理 worktree

## 3. 复审与验收结果

- **上游单测与一致性测试**：
  - `auto-lang@d05b883f5a`：`ace-core` 155/155 PASS，`ace-av-core` 115/115 PASS，`ace-av` conformance (`plan981_age_package_av` + `plan1216_w5f` + `dyn_coalesce` + `slot_bytes_reclaimed` + `compact_live_view_framing`) 77/77 PASS。
  - `auto-ui@5598b823`：`promote_view_interpolated_strings` 1/1 PASS，`extract_handler_from_view_dispatches_on_text_for_input_and_textarea` 1/1 PASS。
- **AV 启动双拓扑实测**（`auto.exe` @ `5ad481d` + `auto-ui-tool.exe` release `--features ape-av`）：
  - `merged`：38.8s 就绪，`EOL LF=True`、`1:1=True`、`raw_interp=0`。
  - `--no-merge`（`split`）：42.4s 就绪，`EOL LF=True`、`1:1=True`、`raw_interp=0`。
- **实窗 E2E 全套通过**：
  - `specs/auto-edit/tests/ape_diff_e2e.py`：14/14 PASS（`ALL PLAN-030 E2E CHECKS PASSED`）。
  - `specs/auto-edit/tests/ape_editor_tab_e2e.py`：10/10 PASS（`ALL PLAN-031 E2E CHECKS PASSED`）。
  - `specs/auto-edit/tests/smoke_t234_diff.py`：`RESULT: ALL PASS`（含 `main()` 27/27、`P15④` 700 行截断+内联双注记、`P17④` jumpB + ReplaceAll + 工具栏保存 + 自动重比）。
- **Vue 回归检查**：`python specs/auto-edit/scripts/regen_vue.py --build` 顺利生成全部 4 个 `.vue` 前端组件（`ConsolePanel.vue` / `EditorCtxMenu.vue` / `StatusBar.vue` / `App.vue`），仅在既有 `fsys.at` `diff_files` 后端 API 装配处停止（与本计划无关）。
