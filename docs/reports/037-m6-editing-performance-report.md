---
plan_id: PLAN-037
plan_revision: 1
delivered_at: 2026-12-26
status: archived
commits:
  auto-ui: 6b3cde565 (base a9fd21a31, master)
  auto-edit: 7e6ffbb (impl c5805d7, doc 4335063, review 7e6ffbb, base a4987fa, main)
  auto-lang: c468df5149 (unchanged, master)
---

# [REPORT] PLAN-037 M6 编辑性能与响应性交付报告

## 1. 交付摘要

PLAN-037 完成了 M6 编辑性能与响应性的可重放测量通道、校准反例、关键瓶颈修复与全量回归，已按 `--ff-only` 合入主线并归档：

- **可重放测量驱动**：新增 `tools/bench/m6_responsiveness.py`、`test_m6_responsiveness.py`（`selftest` 9/9）与 `test_v11_continuous_draft.py`；支持 `prepare`/`calibrate`/`baseline`/`compare`/`verify`/`selftest` 与确定性 14 份合成语料。
- **门控观测（`auto-ui`）**：新增受 `AUTO_FRAME_BENCH=1` 门控的 `[M6-PERF]` JSONL 通道（`input_recv`/`edit_commit`/`draw_end`/`scroll_viewport`）、V-03 延迟注入、`m6_note_slice_copied_bytes`（区分局部行切片复制与全文读取）与非寄宿 `m6_scroll_state()`。
- **三项关键修复**：
  1. **T-05 草稿防饥饿（`editor_store.at`）**：7 处 `.draft_tick = 2` 改由 `if !.draft_dirty_any` 守卫，`DraftFlushAll` 未清脏页时以 2 拍重试，消除持续输入无限推迟备份的风险。
  2. **T-06 局部行切片增量（`auto-ui core/mod.rs`）**：非分页、非 Vi、非撤销/重做且选区 `<= 256` 行时仅复制光标/选区周围行切片计算 delta，安全失败自动回退全文对比。
  3. **T-07 APE 惰性读全文（`auto-ui core/{ape_parser,ape}.rs`）**：新增 `needs_tier_a_text()` 与至多一次求值的 `read_lazy_text()`，`DidClose`/防抖/无订阅事件零全文读取。
  4. **T-08 开关缓存（`editor_store.at`）**：`bench_frame_enabled` 在 `LoadWorkspace` 初始化读取一次，消除逐键 `env_str` 查询。

## 2. 核心实测结果（Windows 11，debug 构建，60 Hz，DPI 1.0）

| 指标 | 基线（冻结 `a9fd21a31` / `a4987fa`） | 候选（`6b3cde565` / `c5805d7`） | 变化 / 备注 |
|---|---|---|---|
| `av/merged` 校准（+25ms 注入） | `gate_off=0` | `commit_delta=+25.19ms`、`draw_delta=0.92ms` | `CALIBRATE_OK` |
| `rs/merged` 校准（+25ms 注入） | `gate_off=0` | `commit_delta=+25.03ms`、`draw_delta=0.31ms` | `CALIBRATE_OK` |
| 1 MiB 逐键复制字节（5 对 AB/BA） | `2,097,177.0 B` | `175.0 B` | **11,984×↓**（5/5 对） |
| 1 MiB 逐键全文读取次数 | `2.0` | `0.0` | **清零**（5/5 对） |
| 1 MiB `input_to_draw_ms.p95`（5 对 AB/BA） | `213.57–256.14 ms` | `180.95–221.28 ms` | **5/5 对改善**，中位差 **`-32.62 ms`** |
| 1 MiB 峰值私有内存（5 对 AB/BA） | `371.10–383.53 MiB` | `348.71–363.18 MiB` | **5/5 对降低**（约 `-20 MiB`） |
| 10 MiB 逐键复制字节（1 对） | `20,971,545.0 B` | `175.0 B` | **119,837×↓** |
| 10 MiB `input_to_commit_ms.median` | `1,265.39 ms` | `954.91 ms` | `-310.48 ms`（-24.5%） |
| 10 MiB `input_to_draw_ms.p95` | `1,428.20 ms` | `1,182.55 ms` | `-245.65 ms`（-17.2%） |
| 50 MiB−1（内存）峰值内存 / 保存 | — | `825.80 MiB` / `7.02s` | `delta=+1`, `tail_match=True` |
| 50 MiB 整（分页）峰值内存 / 保存 | — | `395.15 MiB` / `6.05s` | **-430.65 MiB**, `delta=+1`, `tail_match=True` |
| 51 MiB / 100 MiB（分页） | — | `368.17 / 394.95 MiB` | `delta=+1`, `tail_match=True` |
| V-11 持续输入草稿推进 | 持续键入重置 `draft_tick` | 两次 `2→1→0` 落盘 `v1.dat`/`v2.dat` | 强杀恢复 63 B，`disk_unchanged=True` |
| V-06 非寄宿 `op=wheel` 滚动 | `hosted_offset` 恒 0 | `0→560` 行 / `0→11200 px` | `distinct_viewports=50` |

## 3. 验证与回归

- `auto-ui` nextest（过滤组 127 项）：**127 passed, 1523 skipped (10.567s)**；`m6_perf_*` 四项 `0.131s / 1.129s / 1.193s / 1.403s`。
- `m5_v11_paged_draft_backup_restore --ignored --exact`：**PASS (2.59s)**。
- `tools/bench/m6_responsiveness.py verify`（`paired-v2`）：**VERIFY_OK**；`selftest`：**9/9 OK (0.189s)**；`check_full_read`：**green**。
- 15 套桌面回归全过（**114 passed, 0 failed, 1 pre-existing skip**）：
  - `m6_daily_editing`: `av/merged full` **15/15**，4×`core` **5/5**
  - `m6_find_replace`: `av/merged full` **11/11**，4×`core` **6/6**
  - `m5_document_safety`: `av/merged full` **20/20**（1 skip: V-01 未实现），4×`core` **6/6**

## 4. 关联文档与后续范围

- 归档计划：[037-m6-editing-performance.md](../plans/archived/037-m6-editing-performance.md)
- 复审报告：[037-m6-editing-performance-review.md](../reviews/037-m6-editing-performance-review.md)
- 规范增量：`docs/specs/modules/{perf-measurement,editor-store,ape-auto-lang-dev,document-safety}.md`、`tools/bench/README.md`
- 诚实范围注记与 M7 线索：debug 构建采集；`draw_end` 为绘制结束代理（非合成器呈现）；冻结 A/A 第 2 对含冷态离群值 `1337ms`（`significant_improvement` 如实为 `false`）；默认寄宿 `editor-scroll-{key}` 未暴露给 `autoui_action scroll`；观察到 ~4 Hz 空闲重绘循环与 10 MiB 约 955ms 剩余整形提交耗时；物理微软拼音 IME 与 M6 五个工作日日常试用待人工完成。
