---
plan_id: PLAN-040
plan_revision: 1
feature_name: M7 行编辑与代码结构操作
status: delivered
delivered_at: 2026-12-27
auto_ui_commit: 4ef403946
auto_edit_commit: d4ba287
auto_lang_pinned: abffd3a0fc
---

# [REPORT] PLAN-040 · M7 行编辑与代码结构操作交付报告

## 1. 交付摘要

在两仓（`auto-ui`、`auto-edit`，`auto-lang` 保持 detached `abffd3a0fc` 零变更）完成 9 项键盘可达的行编辑与代码结构命令交付：

- **行编辑**：行注释切换（`Ctrl+/`）、增加/减少缩进（`Ctrl+]` / `Ctrl+[`）、上移/下移行（`Alt+ArrowUp` / `Alt+ArrowDown`）、向下复制行（`Alt+Shift+ArrowDown`）。
- **结构导航与折叠**：语法感知括号匹配跳转（`Ctrl+Shift+\`，纯文本明确回退 `mode: "text"`，零脏态并接入 PLAN-039 导航历史栈）、按光标最内层区域折叠/展开（`Ctrl+Shift+[` / `Ctrl+Shift+]`，保留旧 `ActFold` 第 2 行回退兼容），以及查找命中隐藏块时刷新 `fold_hidden`。
- **关键机制与修复**：
  - `structure.rs` 对 `toggle_comment`/`indent`/`outdent` 采用单事务逐行原地前缀编辑，实测 CRLF 文件单步 `Ctrl+Z` 逐字节无损还原；选区末端在 `col == 0` 时不多改一行，EOF 无换行保真。
  - `devtools.rs` 补齐标点 `Shift+` 归一与 9 组全局快捷键放行；`core/mod.rs` 冒泡 `Alt+Arrow*` 不抢移光标；`ace_actions.rs`（`4ef403946`）修复 quoted 字符串 `\\`/`\"` 反转义，解决 `Ctrl+Shift+\` 与 `component_shortcut_key` 失配。
  - `editor_store.at` 将 9 项新命令经 `.nav_queued_action = "struct:<op>"` 入队由 `NavPendingTick` 消费，避免 `PaletteInvoke` MIR 膨胀；`.StructOp` 内将 `} else if st == "rejected"` 拆为独立 `if`，规避 `ace_source_prep.rs::parse_block_form` 整块吞没。

## 2. 提交映射

| 仓库 | 分支 | Base | 合入 HEAD | 说明 |
|---|---|---|---|---|
| `auto-ui` | `master` | `a6c0d8753` | `4ef403946` (`35dbb5e15` + `4ef403946`) | `line_edit`/`bracket_match`/`fold_at_cursor` + 快捷键归一与 `ace_actions.rs` 反转义 |
| `auto-edit` | `main` | `6cfd89c` | `d4ba287`（含实现 `68c14f9`、规范 `1354b86`、复审 `d4ba287`）+ 归档提交 | 9 项动作/菜单/命令面板接线、E2E 与文档 |
| `auto-lang` | detached | `abffd3a0fc` | `abffd3a0fc` | 零变更 |

## 3. 验证结果与计时

### Rust 单测（`auto-ui-runtime`）
- `cargo nextest`（初轮 6 项新增结构/快捷键单测）：`132/132` PASS（`9.712s`），新测耗时 `0.106s`–`1.185s`（均 `<= 10.0s`）。
- `cargo nextest --lib --features ace-bridge,ape-av`（补测 `m7_actions_parse_unescapes_backslash_shortcut`）：`58/58` PASS（`3.014s`），新测 `0.097s`。

### 桌面 E2E 矩阵（`specs/auto-edit/tests/m7_line_editing_structure.py`）
| 渲染 | 拓扑 | 套件 | 结果 |
|---|---|---|---|
| `av` | `merged` | `core` | **5/5 PASS**（V-01 28.4s / V-02 25.4s / V-03 22.2s / V-04 27.2s / V-05 39.7s） |
| `rs` | `merged` | `core` | **5/5 PASS**（V-01 211.8s 含 A2R 编译 / V-02 26.7s / V-03 24.6s / V-04 25.0s / V-05 39.2s） |
| `av` | `merged` | `full` | **7/7 PASS**（V-01 21.4s / V-02 20.1s / V-03 21.1s / V-04 20.8s / V-05 36.0s / V-06 21.4s / V-07 36.0s） |
| `av` | `split` | `core` | **5/5 PASS**（V-01 21.1s / V-02 31.3s / V-03 32.6s / V-04 19.5s / V-05 36.7s） |
| `rs` | `split` | `core` | **5/5 PASS**（V-01 30.1s / V-02 32.8s / V-03 33.6s / V-04 34.9s / V-05 61.7s） |

### 回归与静态检查
- `m7_symbols_navigation.py` `av/merged core`：**5/5 PASS**
- `m7_symbols_navigation.py` `rs/merged core`：**5/5 PASS**
- `m7_command_palette.py` `av/merged core`：**5/5 PASS**
- `m6_daily_editing.py` `av/merged core`：**5/5 PASS**
- `m6_find_replace.py` `av/merged core`：**6/6 PASS**
- `m5_document_safety.py` `av/merged core`：**6/6 PASS**（`1117.7s`）
- `tools.bench.bench.check_full_read(Path('specs/auto-edit'))`：`green`（`violations: []`，`allowed: ["editor_store.at:2530 (EolConvert)"]`）。

## 4. 保留边界与后续

- 仅对具备可靠规则的语言启用行注释（`//`：`auto`/`rust`/`javascript`/`typescript`；`#`：`python`/`ape:.py`/`toml`/`ape:.toml`）；纯文本、JSON、Markdown、大文件、只读/锁定与零标签明确禁用并由宿主返回 `comment_unsupported`。
- 分页/大文件（`>= 52,428,800` B）保持既有保护边界，不支持 `line_edit`。
- 本期未推进远程推送（仅本地 `--ff-only` 合入）；`PLAN-029` 保持暂停未动。下一步候选：`041 共享文档与独立视图`。

## 5. 关联文档

- 归档计划：[040-m7-line-editing-code-structure.md](../plans/archived/040-m7-line-editing-code-structure.md)
- 复审报告：[040-m7-line-editing-code-structure-review.md](../reviews/040-m7-line-editing-code-structure-review.md)
- 路线图：[004-m5-m9-roadmap.md](../strategy/004-m5-m9-roadmap.md)
