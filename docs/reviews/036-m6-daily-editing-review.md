# [PLAN-036] 独立复审报告（T-10）

- **plan_id**: `PLAN-036`（r1）
- **review_scope**: `final`
- **outcome**: `pass`
- **reviewed_at**: 2026-12-25
- **reviewer**: 同会话冻结后独立只读复核 pass（非实现写入，基于已提交工作树与磁盘日志核验；物理微软拼音候选窗视觉确认受限于无锁屏交互桌面条件，如实列为五日试用人工核对项，不虚报通过）。

## 1. 冻结基线与审查范围

| 仓库 | 工作树 | 分支 | 基线 | `reviewed_commit` | 工作树状态 |
|---|---|---|---|---|---|
| `auto-lang` | `D:/autostack/.wt/edit-036/auto-lang` | `codex/edit-036-auto-lang` | `bd069482c8` | `308b98ebfabb472afe93c780a96143884a91be7d` | clean |
| `auto-ui` | `D:/autostack/.wt/edit-036/auto-ui` | `codex/edit-036-auto-ui` | `865b8c97b` | `e117dca233eb3a90d744ab014e71b29e27bc8ce0` | clean |
| `auto-edit` | `D:/autostack/.wt/edit-036/auto-edit` | `codex/plan-036` | `2233dac` | `fca04c8af94cb1c7a56c80f26be4fa2c3e12b0ed` | clean |

冻结 debug 工具链指纹（`D:/autostack/plan-artifacts/plan-036/zc/frozen/binary_hashes.txt`）：

- `auto.exe`：`0C025E3F54B24837D02B81BCE651349AA0BD95B0CA412266C51D8313A1C31E2E`
- `auto-ui-tool.exe`：`39998FF865D55068D09EC01AE306E373CE391530A92B6FBBD0EF6BB303424F4B`（基于 `auto-ui 9979e16e7` + `auto-lang 308b98ebfa`；`e117dca23` 仅改 `#[cfg(test)]` `m5_v06_large_file_threshold_matrix`）
- `auto-ape.exe`：`8CE4C03FCC8B76E17E66F6262F8A4C3816091500D289A5AE577FA6112ED1DE70`

调试残留与临时绕过扫描（三仓非 `.md`/`.py` diff 中检索 `eprintln!`、`dbg!`、`[a2r-`、`WORKAROUND`、`FIXME`、`HACK`、`TODO(`）：**全部 0 命中**。`auto-lang` 临时探针提交 `e5cc813b87` 已丢弃，仅保留 `308b98ebfa` 干净修复。

## 2. 验收标准与规范增量映射

### AC-01 ～ AC-08

| AC | 结论 | 主要证据（`zc/frozen/` 与工作树） |
|---|---|---|
| AC-01 | pass | `V-01` 四项通过（`baseline_av_merged_20261224-040525.json`），三仓提交与工具链 SHA256 已冻结 |
| AC-02 | pass | `m6_daily_editing_av_merged_full_v2.log` 15/15（含 `V-02`、`V-02-full`、`V-03`） |
| AC-03 | pass | `V-04`、`V-04-keymap`、`V-05` 全过；`m6_find_replace` `full` 11/11 + 四组合 `core` 6/6 |
| AC-04 | pass | `V-06`、`V-06-save-cancel`、`V-07`（LIFO/读磁盘/排除放弃稿/最近文件去重限十清空持久化）全过；`m5_document_safety` 四组合 `core` 6/6 |
| AC-05 | pass | `V-08/09`、`V-09-full`、`V-13` 全过（偏好损坏回退、非法宽度回退、写失败不阻塞正文保存） |
| AC-06 | pass | `V-09`、`V-10`、`V-13` 全过，含恰好 50 MiB 分页保护与 M5 `V-06`（`m5_v06_large_file_threshold_matrix`）通过 |
| AC-07 | pass（附人工边界） | `V-11` 菜单/右键/键盘剪贴板拒写保护通过；`V-12` 自动化（预编辑/取消/提交单次撤销/跨文档隔离 + OS IMM32 探针）通过；物理微软拼音候选窗视觉复核列为五日试用人工项 |
| AC-08 | pass | 四组合 `core`（`m6_daily_editing` 5/5、`m6_find_replace` 6/6、`m5_document_safety` 6/6）、`full` 全绿、`desktop_mcp.py` 138/139 + `T18` 定向 16/16、`bench.py` `BENCH_OK`、`ape_editor_tab_e2e` 与 `ape_auto_lang_dev_e2e` 全过 |

### SD-01 ～ SD-05 规范增量

已逐文件核对 `auto-edit` `2233dac..fca04c8 -- docs/specs/`（5 文件，+106 行，无 `specs.json` 写入）：

- **SD-01**（`docs/specs/modules/editor-store.md`，+41 行）：恢复优先、单空稿、稳定重排、关闭其他、`reopen_stack` 与最近文件管理、偏好校验、语言选择。与实现一致。
- **SD-02**（`docs/specs/modules/actions-dsl.md`，+20 行）：新增动作/快捷键、右键实参保留、跨帧事件身份重定位与测试通道。与实现一致。
- **SD-03**（`docs/specs/modules/components.md`，+15 行）：`CodeEditorConfig` 透传、配置变化保留历史/选区、变更通知语义。与实现一致。
- **SD-04**（`docs/specs/modules/document-safety.md`，+21 行）：大文件 `>= 50 MiB` 与超长首行分页门槛、重复装载保护、剪切写入确认、偏好写失败非阻塞。与实现一致。
- **SD-05**（`docs/specs/00-overview.md`，+9 行）：记录 M6 日常编辑交付范围、排除项、验收入口与 V-12/五日试用边界。与实现一致。

## 3. 测试纪律与耗时核对（`test-discipline.md`）

- **`auto-ui` nextest（`--locked`，dev 档）**：123 passed, 1513 skipped（15.443s）。14 个新增 `m6_daily_*` 单测全部 `<= 1.434s`（最大 `m6_daily_language_switch_keeps_undo_and_selection` = `1.434s`）。
- **`auto-lang` nextest（`--offline`，dev 档）**：
  - `ace-a2x-core` + `ace-a2x-rust`：212 passed, 11 skipped（5.608s），新增 2 例 `<= 0.153s`。
  - `ace-core --lib`：186 passed, 1 skipped（1.394s），`age_component` 相关 `<= 0.217s`。
- **`auto-edit` `m5_document_safety` `av/merged full`**：18/2/1（`V-01` 继承自 034），定向复跑 `V-06`（PASS）与 `F-05`（PASS，85.1s）后 20/20 可运行项全过；四组合 `core` 均 6/6。
- **`m6_daily_editing`**：`av/merged full` 15/15，四组合 `core` 均 5/5。
- **`m6_find_replace`**：`av/merged full` 11/11，四组合 `core` 均 6/6。
- **`desktop_mcp.py`（隔离副本）**：全量 138/139，定向 `T18`（含 `T17+T18+T8`）16/16。

## 4. 保留边界与 T-11 待完成收口项

### 保留边界（不构成退回）

1. **V-12 物理微软拼音候选窗视觉复核**：自动化 + IMM32 探针已过，物理候选窗跟随与高 DPI 视觉确认列入 M6 五日试用人工项。
2. **`ape_diff_e2e.py`**：`m=20 JSON diff == 0` 在 035 基线同样失败（`zc/ape_diff_base.log`），非 036 回归。
3. **`desktop_mcp.py` `T10.3`**：legacy-VM-only 说明项。
4. **`m5_document_safety` `V-01`**：继承自 034，`not yet implemented in harness`。

### T-11 合入前收口门

1. `auto-lang`：`git rebase --onto master bd069482c8 codex/edit-036-auto-lang`（`merge-tree` 已确认 0 冲突），复跑受影响 Rust nextest 组并 `--ff-only` 合入 `master`。
2. `auto-ui`：`git rebase --onto master 865b8c97b codex/edit-036-auto-ui`（仅 `ace_node_desktop.rs` 需合并 `master` 的 `recent_package_frames`/`allows_revision_revalidation` 与 036 的 `identity`/右键/测试桥），复跑 nextest 过滤组、`m5_v06_large_file_threshold_matrix` 与 dev 构建后 `--ff-only` 合入 `master`。
3. `auto-edit`：`--ff-only` 合入 `main`，发布交付报告、更新 `docs/strategy/004-m5-m9-roadmap.md` 与 `docs/plans/037-m6-editing-performance.md` 交接引用，归档计划至 `docs/plans/archived/036-m6-daily-editing.md` 并校验全部相对链接。
4. 执行 `wt-guard.ps1` 检查后清理 6 个工作树、3 条已合入分支与 `plan-artifacts/plan-036` 暂存目录。
