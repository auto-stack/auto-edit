# [PLAN-036] 交付报告（T-11）

- **plan_id**: `PLAN-036`（r1）
- **status**: `delivered` / `archived`
- **delivered_at**: 2026-12-25
- **plan**: [archived/036-m6-daily-editing.md](../plans/archived/036-m6-daily-editing.md)
- **review**: [036-m6-daily-editing-review.md](../reviews/036-m6-daily-editing-review.md)（`review_scope: final`，`outcome: pass`）

## 1. 交付范围

- **启动、会话与草稿**：去除默认演示页，启动优先恢复匹配工作区会话与草稿；无可用页面时仅创建一份干净可编辑的 `untitled.at`；损坏会话保留原件并提示；运行中关闭末页允许零页，`Ctrl+N` 仍创建独立文档。
- **标签命令、拖动与关闭保护**：补全 `Ctrl+Tab`、`Ctrl+Shift+Tab`、`Ctrl+W`、`Ctrl+Shift+S`、`Ctrl+Shift+T`（窗口内 LIFO `reopen_stack`，重开读磁盘、跳过缺失、排除明确放弃的脏稿）、最近文件单项移除/清空与持久化、标签拖动稳定 `key` 重排、标签右键“关闭其他标签”（失败/取消立即中断）。
- **视图、缩进、语言与状态栏**：`CodeEditorConfig` 透传软换行、行号、空白标记、`tab_width`（2/4/8）、`insert_spaces`；偏好存 `%APPDATA%/auto-edit-prefs.json`，损坏/非法值回退，写入失败提示且不阻塞正文保存；按大小写归一后缀选语言并支持每文档手动覆盖与状态栏真实字段显示。
- **剪贴板安全与输入**：剪切必须有可确认的剪贴板写入结果后才删除正文；读取失败不粘贴旧缓存；修复右键实参保留、跨帧事件身份重定位、仅光标变化不伪造 `SrcChanged`、剪切→粘贴行尾保持、`type_text` 换行路由为 `Enter`。
- **大文件与 A2R `rs` 路由修复**：`document_load` 分页门槛改为 `>= 50 MiB` 且大文件首行超 `1 MiB` 走文件背载；非 APE `DiffCompute` 改为 `diff_files_window(..., 0, 600)`；`FifSearch` 加 `may_hit` 预过滤并对齐 `av_backend.rs` `backend_limits()`（`60_000_000`）；`auto-lang` 修复 `semantic_view` 全局索引与 `age_component` `touched_fields` 使 `rs`（A2R）双拓扑桌面路径恢复可用。
- **旧 `desktop_mcp.py` 完整迁移**：移除对已删除演示页的依赖，改为显式夹具，修复 Windows 进程树清理顺序与 Iced 初始 Tick 等待。
- **规范增量（SD-01～SD-05）**：已落入 `docs/specs/00-overview.md`、`docs/specs/modules/{actions-dsl,components,document-safety,editor-store}.md`。

## 2. 三仓合入提交

| 仓库 | 分支 | 复审冻结提交（`reviewed_commit`） | 变基后合入主线提交（`--ff-only`） | `range-diff` |
|---|---|---|---|---|
| `auto-lang` | `master` | `308b98ebfa` | `c468df5149`（`c468df5149a908f40ac63162a7cfb67f635c78c3`） | 1/1 完全等价（`=`） |
| `auto-ui` | `master` | `e117dca23` | `a9fd21a31`（`a9fd21a31e747fc241cbce7baa60935d5d45e713`） | 2–6 完全等价（`=`）；commit 1 干净合并 `master` `recent_package_frames`/`allows_revision_revalidation` 与 036 `ContextMenu`/`resolve_package_event_target` |
| `auto-edit` | `main` | `fca04c8` | `fca04c8`（`fca04c8af94cb1c7a56c80f26be4fa2c3e12b0ed`） | 直接 `--ff-only` 合入（另跟本归档簿记提交） |

## 3. 验证结果与耗时

### 冻结桌面矩阵（`D:/autostack/plan-artifacts/plan-036/zc/frozen/`）

- `m6_daily_editing.py`：`av/merged full` **15/15 PASS**；四组合 `core`（`av/merged`、`av/split`、`rs/merged`、`rs/split`）均 **5/5 PASS**。
- `m6_find_replace.py`：`av/merged full` **11/11 PASS**；四组合 `core` 均 **6/6 PASS**。
- `m5_document_safety.py`：`av/merged full` 18/2/1（`V-01` 继承自 034），定向复跑 `V-06` **PASS** 与 `F-05` **PASS**（85.1s）→ **20/20 可运行项全过**；四组合 `core` 均 **6/6 PASS**。
- `desktop_mcp.py`（隔离副本）：全量未过滤 **138/139 PASS**，定向 `T18`（含 `T17+T18+T8`）**16/16 PASS**。
- `bench.py` selftest：**`BENCH_OK`**。
- `ape_editor_tab_e2e.py`、`ape_auto_lang_dev_e2e.py`：**ALL CHECKS PASSED**。

### Rust nextest 与变基后复验（dev 档）

- 冻结基线：`auto-ui` nextest（`--locked`）123 passed / 1513 skipped（15.443s，14 个 `m6_daily_*` 均 `<= 1.434s`）；`auto-lang` `ace-a2x-core`+`ace-a2x-rust`（`--offline`）212 passed / 11 skipped（5.608s，新增 2 例 `<= 0.153s`）；`ace-core --lib` 186 passed / 1 skipped（1.394s）。
- 变基后 `auto-lang` `c468df5149`：`ace-a2x-core`+`ace-a2x-rust` **212 passed / 11 skipped（6.054s）**；`ace-core --lib` **186 passed / 1 skipped（1.359s）**。
- 变基后 `auto-ui` `a9fd21a31`：nextest 过滤组（含 `plan1445_allows_revision_revalidation_gates_onclick_to_rq_sessions` 0.100s 与 `m6_daily_live_pointer_target_rebinds_after_state_revision_bump` 0.242s）**125 passed / 1521 skipped（10.293s）**；`ui::code_editor::core::m5::tests::m5_v06_large_file_threshold_matrix` **PASS（44.75s）**；dev `auto-ui-tool` 构建通过（1m 32s）。

## 4. 保留边界与后续交接

- **V-12 物理微软拼音候选窗视觉复核**：自动化与 IMM32 探针已过，物理候选窗跟随与高 DPI 视觉确认留在 M6 五日试用人工项。
- **`ape_diff_e2e.py`**：`m=20 JSON diff == 0` 与 035 基线同样失败，非 036 回归。
- **`desktop_mcp.py` `T10.3`**：legacy-VM-only 说明项。
- **`m5_document_safety` `V-01`**：继承自 034，`not yet implemented in harness`。
- **交接 PLAN-037**：[037 性能计划](../plans/037-m6-editing-performance.md) 可基于上述三仓主线提交开始 T-03 校准与正式基线测量；M6 里程碑待 037 验收及五日试用结束后关闭。
