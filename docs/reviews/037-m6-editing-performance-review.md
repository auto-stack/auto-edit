---
plan_id: PLAN-037
plan_revision: 1
review_scope: final
verdict: pass
reviewed_at: 2026-12-26
reviewer: Antigravity (independent execution-session review gate; single-agent session limit noted)
worktrees:
  auto-ui: D:/autostack/.wt/edit-037/auto-ui (codex/edit-037-auto-ui)
  auto-edit: D:/autostack/.wt/edit-037/auto-edit (codex/plan-037)
  auto-lang: D:/autostack/.wt/edit-037/auto-lang (codex/edit-037-auto-lang, no source changes)
reviewed_commits:
  auto-ui: 6b3cde565 (base a9fd21a31)
  auto-edit: c5805d7 (impl base a4987fa; doc delta commit 4335063)
  auto-lang: c468df5149 (unchanged)
---

# [REVIEW] PLAN-037 M6 编辑性能与响应性（Final Review）

## 1. 结论

**Final `pass`**（Plan 状态 → `reviewed`，交 T-11 merge / report / archive / cleanup）。

所有工作阶段验收项（AC-01～AC-08）与文档增量（SD-01～SD-04）均已在提交代码上逐项核验；源码审计无调试残留、临时 hack 或未授权越界修改；`auto-ui`、`auto-edit` 主线均为干净的 `--ff-only` 祖先。

## 2. 提交与基线核对

- **auto-ui** (`codex/edit-037-auto-ui`): `a9fd21a31..6b3cde565`
  - `1dab235a7`: 门控 `[M6-PERF]` 观测通道、`m6_inject_delay_ms`、`frame_bench` 计数器。
  - `6b3cde565`: 局部行切片增量（`try_capture_localized_pre_edit` / `buffer_line_slice` / `commit_localized_edit`）、`m6_note_slice_copied_bytes` 与全文读取计数分离、APE 文档事件按需惰性读取（`needs_tier_a_text` / `read_lazy_text`）、非寄宿 `scroll_viewport`（`m6_scroll_state`）及单元测试。
- **auto-edit** (`codex/plan-037`): `a4987fa..4335063`
  - `e5f847f`: `tools/bench/m6_responsiveness.py`、`test_m6_responsiveness.py` 与确定性语料生成。
  - `b6d9bab`: `calibrate` / `baseline` / `compare` 实机运行器。
  - `c5805d7`: `DraftTick` 持续输入防饥饿（7 处 `if !.draft_dirty_any` 守卫 + `DraftFlushAll` 未清脏页 2 拍重试）、`LoadWorkspace` 单次缓存 `bench_frame_enabled`、`tools/bench/test_v11_continuous_draft.py`。
  - `4335063`: SD-01～SD-04 规范增量、`tools/bench/README.md`、`execution_done` 计划状态。
- **auto-lang** (`codex/edit-037-auto-lang`): `c468df5149`（零源码变更）。

## 3. 验收与证据映射

| AC | 核验结果 | 关键证据与计时 |
|---|---|---|
| AC-01 | pass | `prepare` 记录三仓 commit、SHA-256、`build_profile=debug`、`refresh_hz=60`、`dpi=1.0`；`compare` 拒绝缺失/不匹配校准（V-01 单测通过）。 |
| AC-02 | pass | `selftest` **9/9 OK (0.189s)**；`av/merged` 与 `rs/merged` 实机 `gate_off=0`，+25 ms 注入检出 `commit_delta=+25.19ms` / `+25.03ms`（`draw_delta=0.92ms / 0.31ms`）；`m6_perf_gate_off_zero_events_and_zero_counters` **0.131s**。 |
| AC-03 | pass（含范围注记） | 实测 `ready_s`、`input_to_commit_ms`、`commit_to_draw_ms`（明确标注 `draw_end` 代理）、`peak_private_mb`、50 MiB±1/51/100 MiB（均 `saved=True`, `delta=+1`, `tail_match=True`；50 MiB 阈值处峰值内存 `825.80→395.15 MiB`）以及非寄宿 V-06 `scroll_viewport`（`0→560` 行、`0→11200 px`、`distinct_viewports=50`）。 |
| AC-04 | pass（含离群注记） | 修复前冻结 `baseline-frozen/reference/limits.json`（5 对 A/A）；A/A 第 2 对冷态离群值 `1337ms` 原样保留，离线 `verify` 复算 5 对通过（`VERIFY_OK`）。 |
| AC-05 | pass | `paired-v2`（1 MiB，5 对 AB/BA）：`copied_bytes_per_key` `2,097,177→175 B`（11,984×↓）、`full_text_reads_per_key` `2.0→0.0`；10 MiB 扩展（1 对）：`20,971,545→175 B`（119,837×↓）、`input_to_commit_ms.median` `1,265.39→954.91ms`。`m6_perf_localized_keystroke_avoids_full_text_copy_and_matches_replay` **1.403s**。 |
| AC-06 | pass | `m6_perf_ape_doc_event_skips_full_text_when_debounced_or_unsubscribed` **1.193s**；实测 `ape_text_reads_total=0`；权限、`did_save` 与关闭顺序不变。 |
| AC-07 | pass | `test_v11_continuous_draft.py` **PASS**（持续 7.5s / 20 次编辑，两次 `2→1→0` 落盘 `v1.dat` 51 B 与 `v2.dat` 58 B，`disk_unchanged=True`，强杀恢复 63 B）；`m5_v11_paged_draft_backup_restore` **PASS (2.59s)**。 |
| AC-08 | pass | `paired-v2` `input_to_draw_ms.p95` 5/5 对改善（中位差 `-32.62ms`；`peak_private_mb` 5/5 降低约 20 MiB）；`auto-ui` nextest **127/127 (10.567s)**；15 套桌面回归全过（`m6_daily_editing` 15/15 + 4×5/5，`m6_find_replace` 11/11 + 4×6/6，`m5_document_safety` 20/20 [1 skip: V-01 未实现] + 4×6/6）；`check_full_read` **green**。 |

## 4. 代码与规范增量审计

- 静态扫描 `TODO|FIXME|HACK|XXX|dbg!|eprintln!|println!`：`auto-edit` `specs/` **0 命中**；`auto-ui` 仅 **1 命中**，核实为 `frame_bench.rs` 中受 `if bench_enabled()` 门控的 `[M6-PERF]` JSONL 输出。
- 全部 4 个新建/新增 `m6_perf_*` 单测均 `<= 1.403s`（远低于 10s 纪律上限）。
- SD-01～SD-04（`perf-measurement.md`、`editor-store.md`、`ape-auto-lang-dev.md`、`document-safety.md`）及 `tools/bench/README.md` 均与交付实现一致，未重写 M4 历史口径，未写 `specs.json`。

## 5. 保留的诚实限制与后续线索

- 所有数据为 Windows 11 debug 构建采集，`draw_end` 明确作为绘制结束代理而非合成器呈现。
- 冻结 A/A 第 2 对冷态离群值 `1337ms` 拉高噪声门限（`max(|a-b|)=1017.8ms`），故报告如实保留 `significant_improvement: false`，并列报 5/5 一致改善与 11,984× 复制字节下降。
- 默认寄宿模式 `editor-scroll-{key}` 未作为 `vnode_N` `Scrollable` 暴露给 `autoui_action scroll`，真实 OS 滚轮与合成器呈现验证留待 M7。
- 观察到约 ~4 Hz 空闲重绘循环及 10 MiB 内存文档约 955ms 剩余整形提交耗时，列为 M7 后续优化线索。
- `bench.py check` 因新标签体系 `v0.6-M3.5-18-*` 低于旧构建距离门 `1588` 返回 exit 3，属工具链版本号格式差异，不影响测量结果。
- 物理微软拼音 IME 候选窗人工验收与 M6 五个工作日日常试用仍待人工完成。

## 6. 复审后待办

- **T-11 (`merge`)**：`auto-ui` `master` 与 `auto-edit` `main` `--ff-only` 合入；撰写交付报告、更新 `docs/strategy/004-m5-m9-roadmap.md`（归档计数 → 37）、归档本计划、核验相对链接、`wt-guard.ps1` 守卫清理工作树与 scratch。不推送远端，不动 `edit-029`。
