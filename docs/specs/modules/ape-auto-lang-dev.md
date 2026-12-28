# APE Wave VI Base B/D：`auto-lang-dev` 自举开发包（modules/ape-auto-lang-dev）

> 来源：PLAN-032 交付（`specs/auto-edit/plugins/auto-lang-dev/` + `editor_store.at` / `app.at` 接线）+
> `ape_auto_lang_dev_e2e.py`（18/18 PASS）+ `ape_editor_tab_e2e.py`（10/10 PASS）+ `ape_diff_e2e.py`（14/14 PASS）。

## 外部服务的启用边界（PLAN-039）

打开、编辑、保存和本地符号请求均不为用户打开外部服务。默认优先使用工作区符号索引，缺少 SYM1 时按包能力回退到 APG 大纲或语法提供者。符号树保留父子层级。目标限制在当前文档或其工作区，UI 跳转使用从响应位置转换出的行和列。

需要外部能力时，先安装并授权受信任的 language.lsp/v1 包及其服务器。在「语言服务」面板按「启用 LSP」，首次受支持的请求才启动进程。状态按工作区和语言隔离，并校验提供者代次。关闭、撤权或服务故障会回收进程，新会话默认关闭。格式化需要服务器能力并校验文档修订和只读状态。无可用外部服务时仍可使用本地符号与语法高亮。

下文为历史开发包接口。含 process.task 的完整开发包需由受信任的 APE 管理工具安装。语言包市场只接收限定的语言资源与语言服务，不向语法包授予执行能力。

## 1. 第一方插件 `autoedit.auto-lang-dev`

位于 `specs/auto-edit/plugins/auto-lang-dev/`（`ape.plugin/v2`，`host: "autoedit"`）：
- `permissions`: `["process.task", "process.lsp"]`
- `activation_events`: `["on_did_save:.at", "on_did_change:auto"]`
- `contributes`:
  - `process.task/v1`（`tasks.json`）：`auto.check`（`problem_matcher: "auto"`）、`auto.build`、`auto.run`、`auto.test`
  - `language.lsp/v1`（`lsp.json`）：`auto-lsp`（stdio JSON-RPC LSP 会话）
  - `editor.outline/v1`（`outline.json`）：当 `auto-lsp` 不可用时为 `.at` 提供 `syntax_fallback` 大纲规则（`fn`/`type`/`spec`/`widget`/`store`）

## 2. `EditorStore` 与 `App` 接线契约

- **受控外部任务（Base B）**：
  - `TaskCatalogRefresh` / `TaskRun` / `TaskPoll` / `TaskTick` / `TaskCancel` / `TaskApplyPollJson` 消费 `code_editor_ape_task_{catalog,run,poll,cancel}`，默认工作区回退 `.ws_dir`。
  - ACE 动态 JSON 守卫：`TaskApplyPollJson` 先检查 `!raw.contains("\"exit_code\":null") && raw.contains("\"exit_code\":")` 再读 `.exit_code`；`TaskProblem` 不无条件读取可选 `col` 字段。
  - `app.at` 在 `.store.task_panel_open` 为真时渲染底部任务输出与可点击问题列表抽屉；`TaskProblemJump` 解析相对/绝对路径并复用 `OpenPath` + `diff_edit_pend` 光标落点协议跳转到目标文件与行号。
- **LSP 深度桥接与文档事件（Base D）**：
  - 双轨大纲：`LspRefreshSymbols` 调用 `code_editor_ape_lsp_symbols`，记录 `lsp_outline_source`（`"lsp"` | `"syntax_fallback"` | `"none"`）与 `lsp_symbol_count`。
  - 跳转与格式化：`LspNavigate` 调用 `code_editor_ape_lsp_navigate`（支持同文件光标跳转与跨文件 `OpenPath` 跳转）；`LspFormat` 调用 `code_editor_ape_lsp_format` 逆序应用 `TextEdit` 并标脏。
  - 文档事件钩子：`WriteFidelity` 两保存臂成功后自动触发 `ApeDocDidSave`，`SrcChanged` 自动触发 `ApeDocDidChange`，经 `code_editor_ape_doc_event` 分发到 `on_did_save`/`on_did_change` 订阅插件与活跃 LSP 会话。

## M5 字节区间格式化与事件归属修订（PLAN-034，SD-05）

- `LspFormat` 改为通过 `code_editor_apply_edits` 提交 UTF-8 字节偏移批量编辑（绑定 `revision` 与 `source: "lsp_format"`），单步撤销，拒绝超界/重叠/拆分多字节字符/过期回复；分页大文件（`big`）与只读文档禁止全文格式化。
- `LspFormat` 应用成功后自动更新脏态、触发 `DraftTick` 备份调度、标记 `DiffBufLiveMark(.tab)` 并派发 `store.ApeDocDidChange()`（使插件与 LSP 同步最新修订；后续同修订的重复 `did_change` 会按 `stale_skipped` 跳过）。
- 保存成功通知改为 `ApeDocDidSaveFor(i)`，严格绑定实际保存的文档 `i`；取消、失败、冲突不派发。

## M6 文档事件按需惰性取全文（PLAN-037，SD-03）

- `run_ape_doc_event_with_store`（`auto-ui` `code_editor/core/{ape_parser,ape}.rs`）
  新增 `needs_tier_a_text()` 与至多求值一次的 `read_lazy_text()`：`DidClose`、
  被防抖吞并或无订阅者的文档事件不读取全文（`ape_text_reads_total == 0`）。
- 仅在 Tier A 或活跃 LSP 实际消费时按对应版本读取一次只读快照；既有权限
  边界、`did_save` 归属与关闭顺序保持不变。单测
  `m6_perf_ape_doc_event_skips_full_text_when_debounced_or_unsubscribed`
  覆盖防抖/未订阅零读取路径。
