---
plan_id: PLAN-039
plan_revision: 1
review_scope: final
verdict: pass
reviewed_at: 2026-12-26
reviewer: Antigravity (self-review in same conversation session; independent diff and evidence audit)
worktree_group: D:/autostack/.wt/edit-039
---

# [REVIEW] PLAN-039 · M7 当前文件符号与导航历史

## 1. 复审结论

- **结论**：`final pass`（`verdict: pass`）
- **范围与限制**：`review_scope: final`。本复审在同一会话内完成，逐仓审阅了 `git diff`、静态门禁、Rust nextest 与五格桌面 E2E + 五套回归证据，无独立外部审阅者介入。所有实现与测试提交均已冻结；未发现代码或规范阻塞项。
- **待收尾门禁**：仅剩 `T-10` / `AC-10`（`merge` 拥有：两仓 `--ff-only` 合入、交付报告、路线图计数→39、归档、相对链接校验与 `wt-guard.ps1` 清理）。

## 2. 冻结基线（Reviewed Commits）

| 仓库 | 工作树 / 分支 | 基线 commit | `reviewed_commit` | 状态 |
|---|---|---|---|---|
| `auto-ui` | `.wt/edit-039/auto-ui` / `codex/edit-039-auto-ui` | `2896d12f4dc679059522811cb9502ea6c10337dc`（变基合入至 `6fe35ce3e`） | `dc337fd21348bb64b5ad083990f9f645b58670d3`（合入 `a6c0d8753`，`range-diff` 等价） | 干净 |
| `auto-edit` | `.wt/edit-039/auto-edit` / `codex/plan-039` | `28befde1c9b640a08ffdae7134ea26c9c9da` | `3e365e3`（文档提交 `bd6d4e764a847e15b7fc3166082c5a5318f3ad1e`） | 干净 |

依赖兄弟仓保持 detached 基线：`auto-lang @ abffd3a0fc`（零源码改动）、`auto-down @ ec81459`、`auto-parser @ 2ecf7a3`、`auto-web @ f5ea253`。

## 3. 验收标准与证据映射

| ID | 判定 | 可复核证据 |
|---|---|---|
| AC-01 | 通过 | `devtools.rs::is_global_shortcut_when_captured` 新增 `"Ctrl+Shift+O"`（`"Alt+ArrowLeft"` / `"Alt+ArrowRight"` 既有在册）；`m7_symbols_ctrl_shift_o_and_alt_arrows_global_shortcuts`（0.076s）通过；`app.at` 菜单与 `actions {}` 同源绑定 |
| AC-02 | 通过 | `V-01`（双同名 `helper` 经容器 `Alpha`/`Beta` 与行号消歧并准确落点第 2 处 line=8）、`V-04`（自动展开折叠 `fold_hidden=37->0`、滚入视口 `line=70 scroll=52`、`draft_dirty=False`、`edits=0->0`）、`V-07`（Python/Markdown 嵌套符号层级正确）在全部运行组合通过 |
| AC-03 | 通过 | `m7_symbols_unicode_cjk_emoji_and_utf16_coordinate_roundtrip`（1.011s）验证 UTF-16 ↔ Unicode 标量列往返；`V-01` 四格矩阵验证从 `alpha.txt` 中文+emoji `2:4` 跨到未装载 `beta.rs` 再后退/前进精确回到 `(2, 4)` 与 `beta.rs line=8` |
| AC-04 | 通过 | `core/mod.rs:2428` `EditorKey::Enter` 补 `self.bump_after_edit();`；`m7_symbols_enter_key_bumps_revision`（0.954s）与 `m7_symbols_navigate_relocates_after_insert_rejects_deleted_and_unfolds`（0.923s）通过；`V-02` 四格矩阵验证插入 3 行后重定位至 `line=15 relocated=True`，过期/已删除符号 `stale_unrelocatable` 拒绝且 `line=1 back=2 open=True` 不破坏光标与历史 |
| AC-05 | 通过 | `V-03` 四格矩阵验证已关闭 `b_dst.rs` 自动重开到 `line=17`，已删除文件返回 `status=missing` 且停留在 `a_src.rs` 不崩溃 |
| AC-06 | 通过 | `V-05`（取消、`Escape`、非法 `Ctrl+G` 均不入栈；`1->20->40` 后退再新跳 `5` 清空前进分支 `fwd=0`）与 `V-07`（`Ctrl+P` + `Ctrl+Shift+O` 共享历史栈 `back=2`）通过；`PaletteInvokeNav` 符号分支同步调用 `store.NavCommitHistory("jump")` 消除立即后退竞态 |
| AC-07 | 通过 | `m7_symbols_plain_text_returns_none_without_spawning_external_service`（1.002s）与 `V-06`（`source=none count=0 notice='当前文件无符号（可用 Ctrl+G 按行跳转）'` 且 `Ctrl+G` 入栈 `back=1`）通过；无外部 LSP 进程拉起 |
| AC-08 | 通过 | `auto-ui-runtime` nextest **126/126 PASS**（7.671s；全部 6 项 `m7_symbols_*` ≤ 1.011s）；`m7_symbols_navigation.py`：`av/merged core` 5/5、`rs/merged core` 5/5、`av/merged full` 7/7、`av/split core` 5/5、`rs/split core` 5/5（共 27/27）；回归：`m7_command_palette` `av/merged` 5/5、`rs/merged` 5/5、`m6_daily_editing` `av/merged` 5/5、`m6_find_replace` `av/merged` 6/6、`m5_document_safety` `av/merged` 6/6（940.6s）；`check_full_read` → `green`（`violations: []`，唯一白名单 `editor_store.at:2492 (EolConvert)`） |

## 4. Diff 与质量检查

- **调试与临时补丁扫描**：两仓完整 diff（`auto-ui 2896d12f4..dc337fd21`、`auto-edit 28befde1c..3e365e3`）检索 `plan039-diag`、`TODO`、`FIXME`、`HACK`、`dbg!`、`console.log`、`eprintln!`、`println!` 命中 **0**。
- **根因修复完整性**：
  - `auto-ui` 新增 `core/symbols.rs` 独立模块并接入 `core/search.rs`，在 `core/mod.rs` 的 `EditorKey::Enter` 分支补齐缺失的 `bump_after_edit()` 并附单测，在 `devtools.rs` 放行 `"Ctrl+Shift+O"`；临时 `Cargo.lock` 变更已还原。
  - `auto-edit` 将 `CommandPalette` 拆分为互斥条件挂载的 `PaletteInvoke`（命令）与 `PaletteInvokeNav`（文件/符号），彻底消除 `auto-lang` 懒编译合并 33 条命令分支导致的 ~17s 首帧停顿（`V-04` 由 71s+/超时降至 22–35s）；并让符号跳转同步提交 `NavCommitHistory("jump")`，避免用户立即按 `Alt+ArrowLeft` 弹出错误历史项。
- **无无关变更**：未触及 `PLAN-029`（`.wt/edit-029`）及主仓既有未跟踪/脏文件。

## 5. 冻结规范增量（SD-01～SD-02）

| ID | 目标规范文件 | 核验结果 |
|---|---|---|
| SD-01 | `docs/specs/modules/actions-dsl.md` | 与代码一致（`edit.goto-symbol`、`nav.back`、`nav.forward` 与 `"Ctrl+Shift+O"` 全局放行） |
| SD-02 | `docs/specs/modules/editor-store.md` | 与代码一致（`symbols`/`capture_location`/`navigate_to` 协议、显式坐标单位、`PaletteInvoke`/`PaletteInvokeNav` 互斥双挂载、`symbols` 同步入栈与 7 入口统一导航历史栈契约） |

## 6. 关联文档

- 计划：[039-m7-symbols-navigation-history.md](../plans/archived/039-m7-symbols-navigation-history.md)
- 报告：[039-m7-symbols-navigation-history-report.md](../reports/039-m7-symbols-navigation-history-report.md)
- 合入说明：已通过 `git merge --ff-only` 合入 `auto-ui master @ a6c0d8753` 与 `auto-edit main @ 05c85bd`（归档提交见后续提交）。
