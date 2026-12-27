# 文档可靠性契约（modules/document-safety，PLAN-034 / M5）

> 来源：PLAN-034 §5 设计 + `src/front/editor_store.at`、`app.at` 实现 +
> auto-ui `code_editor/core/m5.rs`、auto-lang `widget_host_ops.rs` /
> `auto-text-core/rope.rs`。本册锁定文档身份、装载、受检保存、恢复副本
> 与通知归属的不变量；符号清单以上游代码为准。

## 1. 文档身份与状态

- 唯一身份为 `(doc_id, gen)`，由 store 在新建/打开时分配；`key`（编辑器
  registry 键）只是当前宿主槽位，路径只是可变属性。关闭或替换后 `gen`
  递增，迟到结果按 `(doc_id, gen, request_id)` 匹配后丢弃。
- 生命周期：`未装载 → 装载中 → 就绪 | 装载失败`。失败文档以**只读**呈现
  （`只读(文件缺失)`、`只读(编码错误)`），禁止修改与保存，磁盘不被创建。
- Ctrl+N / 新建始终产生独立、就绪、无路径的空文档（零标签时同样成立）。
- 合法空文档（0 字节）可保存；用户明确删光正文后保存写 0 字节。
- 应用从 52,428,800 字节起进入大文件保护（恰好等于阈值也受保护）。

## 2. 受检宿主操作（`code_editor_*`，auto-ui `m5.rs`）

全部为小 JSON 封包，正文不经 VM 字符串桥。符号前缀
`auto.widget.editor.*.v1`，能力位 `WIDGET_EDITOR_CAPABILITY`。

| callee | 请求字段 | 结果 `status` |
|---|---|---|
| `document_open(key, meta)` | `doc_id, gen, path?, title, ws_dir, draft_id, readonly?` | `ok` / `unknown_key` / `invalid_request` |
| `document_close(key)` | — | bool |
| `document_state(key)` | — | `ok{…}` / `exists:false` |
| `document_load(key, req)` | `request_id, doc_id, gen, path` | `ok{bytes,bom,eol,trailing_newline,revision,paged,stamp…}` / `missing` / `invalid_utf8` / `io_error` / `unknown_key` |
| `disk_stamp(path)` | — | `{exists,is_file,len,mtime_ns,identity,readonly}` |
| `document_save(key, req)` | `request_id, doc_id, gen, path, mode, bom, eol, expected{…}, expected_revision?` | `ok` / `conflict`（`code` 区分 `source_changed`）/ `io_error` / `needs_verify` / `rejected:*` |
| `apply_edits(key, req)` | `doc_id, gen, expected_revision, edits[{start,end,new_text}]` | `ok` / `rejected` |
| `draft(key, req)` | `action = backup｜list｜restore｜discard` | `ok` / `draft_not_found` / `draft_damaged` / `state_dir_unavailable` |

`request_id` 为不透明标识：应用发整数、测试发字符串均可，宿主按同一
备忘寻址（整数 id 曾导致 `needs_verify` 备忘命不中、重试被当作冲突）。

`document_save` 的拒绝码：`stale_document`、`not_ready`、
`stale_version`、`readonly`、`invalid_request`、`not_a_file`。
`apply_edits` 的拒绝码：`not_ready`、`stale_document`、`stale_revision`、
`permission_denied`、`invalid_edits`、`overlapping_edits`、`edit_failed`。
区间一律为 **UTF-8 字节偏移**；拒绝时正文与撤销栈不变。

托管文档（经 `document_open` 登记）在注册表中被钉住，不受未托管
32 项 LRU 淘汰；`document_close` 显式释放正文、历史与分页句柄。
未托管消费者保持原 LRU 与缺键报错语义不变。

## 3. 受检写入（auto-lang `Rope::write_file_checked`）

```
WriteOptions { bom, eol: lf|crlf|cr|mixed, condition, check_source }
WriteCondition = CreateOnly | MustMatch(DiskStamp)
WriteErrorKind = Conflict | SourceChanged | IoError | Rejected
```

1. **基线**：目标条件在发布前复核；分页 Rope 的每个基座文件与预扫
   `DiskStamp` 比对，任一变化 → `SourceChanged`，不出写。
2. **输出**：`bom=true` 仅在字节流开头补一个 U+FEFF；正文中的 U+FEFF
   保留。`eol` 只在用户明确转换时非 `mixed`。
3. **发布**：同目录独占创建临时文件（名含 `.m5-`）→ 分块写 → 同步 →
   复核目标 → 同卷原子替换。尊重 Windows 只读与共享限制。
4. **确认**：成功返回 `{bytes_written, stamp, cleanup_warning?}`。
   替换后回执丢失返回 `needs_verify`（`receipt_lost`），同一
   `request_id` 重试时比对记下的 stamp，一致则按成功收据。
5. 清理只针对本操作的临时文件；清理失败带 `temp_path` +
   `cleanup_failed=true`，不伪报成功。

故障注入钩子 `AUTO_EDIT_M5_FAULT` =
`temp_create_fail|write_half_fail|sync_fail|replace_fail|cleanup_fail`
（auto-ui `m5.rs` 另有 `receipt_lost`、`receipt_lost_once`），仅测试使用。

系统边界：原子替换本身不提供跨进程版本比较，`MustMatch` 与替换之间
存在窗口，应用层冲突对话框是最终防线。

### 3.1 全文命令护栏（PLAN-035 / M6 更新，SD-04）

- **VM 请求预算 vs 文档保护阈值 vs 版本校验**：三者职责分离——①`MAX_CALL_BYTES`（1 MiB）仅约束单次宿主调用封包大小，不约束宿主内正文长度；②52,428,800 字节 / `big` / 分页文档护栏保护内存与分页一致性，对该类文档禁用替换并提示（`protected_large` / `unsupported_paged`），保留只读查找；③`expected_revision` 与 `(doc_id, gen)` 在提交前复核，拒绝陈旧或失配请求而不产生部分写入。
- **豁免移除**：PLAN-035 将 `ReplaceAllRequest` 迁至宿主 `code_editor_search`（零 VM 全文读，实测 1 MiB±1、2 MiB 及 2 MiB 4096 处 1.81 s 单步撤销通过），并从 `tools/bench/bench.py` 的 `ALLOWED_HANDLERS` 移除 `"ReplaceAllRequest"`（仅保留 `{"EolConvert"}`）。旧 M5 V-04a 断言已迁移为 >1 MiB 宿主替换+保存+单步撤销字节全等；`readonly`、`not_ready`、`big`/`protected_large`、`unsupported_paged` 与 `output_limit_exceeded` 拒绝分支继续保留。

## 4. 字节保真

- 装载时记录 `bom`、`eol`（lf/crlf/cr/mixed）、`trailing_newline`。
- 未改动文件保存逐字节一致；改动不触碰 BOM 与行尾策略。
- 非法 UTF-8 拦截装载（只读），拦截保存。
- 应用层不得再捕获多字符 BOM 序列；仅识别一个 U+FEFF。

## 5. 恢复副本（草稿）

- 位置：`AUTO_EDIT_STATE_DIR` 或 `%LOCALAPPDATA%/auto-edit-state`；
  `ws_<hash>/index.json`、`index.prev.json`、`docs/<doc_hash>/vN.dat`。
- 触发：编辑后 2 个根 Tick（根 Tick 800 ms，即最长约 1.6 s）合并备份；
  切页与退出前处理待写记录。
- 写序：内容 `.dat` 先持久化 → 原子更新 `index.json`；上一份索引留作
  `index.prev.json`。
- 恢复：按 `(ws_dir, draft_id, version)` 取最近一份已确认副本；重启后
  恢复为**脏文档**。磁盘已变则保留分歧、提示用户，不自动覆盖。
- 损坏：索引不可解析时报告"草稿索引损坏"，回退 `index.prev.json`；
  无可用回退则明确告警，不伪报成功。
- 清理：仅清除已成功保存的对应版本或用户明确放弃（`discard`）的版本，
  并移除无引用的文档目录。
- 旧 `auto-edit-session.json` 保持可读；未保存正文不写入该会话 JSON。

## 6. 通知归属

`DiffSaveHook` 与 APE `did_save` 只在受检保存成功后、按**实际保存的
文档**与已保存版本发送一次。取消、失败、冲突不发送；无关页不重比；
活动页内容不得被当作另一页的保存结果。

## 7. 退出保护

单页关闭与退出共用保存/放弃/取消流程。失败、冲突、取消、保存期间又有
修改均阻止对应关闭并聚焦该文档；已成功的文档不回滚、不重复通知。
无路径稿拒绝写入或未确认路径时不得退出。

## 8. 输入与格式化

IME 预编辑不改正文；提交替换选区形成一次可撤销修改，切页不把文字提交
到其他文档。`LspFormat` 以 LSP 字节区间经 `apply_edits` 批量应用，
单步撤销，拒绝超界、重叠、拆分多字节字符及陈旧回复；分页文档不启动
全文格式化。

### 9. 剪贴板确认、批量关闭与重复装载（PLAN-036 / M6，SD-04）

- **写入确认**：剪切必须先取得平台剪贴板的写入确认
  （`clipboard_set_confirmed`），再按原文档版本与选区删除。入队代理写入或更新
  进程内缓存都不算确认：未确认时保留正文与选区并提示“剪贴板写入未确认，已
  保留原文”。读取失败不回落旧缓存，不粘贴。
- **无操作不置脏**：成功复制不改正文、版本、撤销历史，不发变更事件。无选区
  剪切、空剪贴板、取消或写入失败不污染正文、选区、历史、草稿与通知；实际改
  变正文的剪切/粘贴是一次可撤销修改，对应版本一次变更通知。
- **批量关闭可中断**：“关闭其他标签”逐页走单页关闭流程，在第一个未解决的
  脏页停下（保存/放弃/取消）。取消或保存失败立即终止队列并聚焦问题页，其后
  的页保持打开；已成功关闭的页不重复保存，失败或取消的关闭不进入重开记录。
- **重复装载**：同一文档代次的第二次装载请求到达时，若版本已因用户输入推进，
  宿主拒绝重装并保留正文（见 editor-store.md SD-01）。
- **大文件装载**：`code_editor_document_load` 对不小于 50 MiB 的文件（与
  “大文件”定义一致，含等号）以及“大于 16 MiB 且首行超过 1 MiB”的文件走
  文件背载分页路径。此前恰好 50 MiB 的文件走内存装载，50 MB 单行正文在
  处理器内无法在墙钟预算内排完，装载被回滚后逐拍重试，应用失去响应。
- **偏好写入**：`SavePrefs` 以写入结果的布尔值判定成败；失败时提示“偏好
  写入失败，正文保存不受影响”，本次切换仍在内存中生效。

### 10. 持续输入下的草稿推进（PLAN-037 / M6，SD-04）

- **防饥饿**：`editor_store.at` 所有 7 处 `.draft_tick = 2` 置位点改为仅在
  `!.draft_dirty_any` 时启动两拍倒计时（避免持续输入不断重置计数而无限推迟
  `DraftFlushAll()`）；`DraftFlushAll()` 结束后若仍有未清脏页，自动以 2 拍
  重试。
- **验证（V-11）**：`tools/bench/test_v11_continuous_draft.py` 在单页持续输入
  7.5 s（20 次编辑，间隔 0.35 s，期间不切页、不保存）下观测到 `draft_tick`
  两次完成 `2 → 1 → 0` 并依次写出 `v1.dat`（51 B）与 `v2.dat`（58 B）及
  `index.json`/`index.prev.json`；原文件未改动，强杀重启后恢复全部已确认编辑
  （`draft: restored`，`recovered_len=63`）。分页副本恢复单测
  `m5_v11_paged_draft_backup_restore` 同步通过（2.59 s）。

### 11. 共享视图关闭保护、升格与已释放视图拒收（PLAN-041 / M7，SD-03）

- **仅最后视图触发完整关闭**：`m5::document_close` 通过 `shared_doc::unbind_or_close_for_m5` 判断存活视图数；只要仍有其他视图绑定同一 `SharedDoc`，仅解绑当前视图并保持 `DOC_META`、后备文件与草稿存活。仅最后一个视图关闭时才执行 M5 脏页关闭确认、草稿清理、`reopen_stack` 入栈与文档释放。
- **主标签关闭升格**：`CloseTab(i)` 关闭共享文档的主标签且副视图存活时，解绑旧主键、将 `.shared_view_key` 升格为 `.tabs[i].key`、置 `.tabs[i].src = ""`、收起双视图分栏并同步焦点与光标；完整保留脏态、草稿待写状态与 `draft_id`，跳过 M5 退出确认与 `reopen_stack`。
- **已释放视图永久拒收**：每个视图解绑或关闭时其 `view_id` 永久登记于 `RELEASED_VIEW_IDS` 并标记 `core.mark_released()`。此后到达该视图的 UI 输入、`SharedSrcChanged(vid)` / `SharedCursorMoved(vid)` 过期回调及宿主 `view_*` 调用统一忽略或返回 `rejected`（`code: "view_released"`），绝不影响后续新绑定视图。

### 12. 多光标整批校验、剪切确认与 IME 安全（PLAN-042 / M7，SD-03）

- **整批前置校验与拒绝**：`apply_multi_edits` 在发生任何写入前校验全部选区非空、非重叠、位于 UTF-8 字符边界、文档非只读（`readonly`）、非分页（`unsupported_paged`）且低于大文件保护阈值（`protected_large`）。`mc_*` 请求携带 `expected_revision` 失配时返回 `rejected`（`code: "stale_revision"`），任意一项失败整批拒绝且正文/版本/撤销栈零变动。
- **剪切写入确认**：多光标剪切 `cut_multi` 必须先获平台剪贴板 `clipboard.write_confirmed(&joined)` 确认，随后再以单事务原子删除全部选区；未确认时保留全部正文与选区。
- **IME 主选区单次提交**：`ImeCommit` 与预编辑仅作用于主选区，完成后调用 `remap_secondary_after_edit` 重定位次选区，避免组合提交文字重复写入所有光标。

### 13. 双栏关闭保护、组内“关闭其他”与会话回退（PLAN-043 / M7，SD-03）

- **共享视图单侧关闭与 PLAN-041 V-04 兼容**：在 `CloseTab(i)` 中，当共享文档同时存在于左右栏时，仅 `.active_pane == 1 && .right_docs.len() > 1` 走“仅从右栏解绑移除该共享视图（不弹 M5 确认、不影响左栏）”；其余情况（含左栏关闭或 PLAN-041 V-04 单共享文档双视图下按 `Ctrl+W`）仍保留副视图升格为主标签（解绑旧主键、将 `rv_key` 升格为 `.tabs[i].key`、收起分栏且不触发 M5 确认）。
- **关闭右栏独占脏文档保护**：`ActCloseSharedView` 仅将右栏独占脏文档入 `close_queue` 触发标准 M5 确认（共享文档静默解绑不重复询问、独占干净文档直接关闭）；点击「取消」或保存失败保留右栏面板与文档可继续编辑（V-04 实测在 `av`/`rs` 下均可继续输入并递增版本）。
- **组内“关闭其他”**：`CloseOthersTabs` 在 `.split_open == true` 时限定于活动栏组（共享文档仅从当前栏解绑移除而不弹确认、不影响另一栏）。
- **会话恢复与草稿优先**：`LoadWorkspace` 恢复 `split` 时剔除磁盘已缺失路径，任一栏为空则安全回退单栏且不崩溃（V-07）；恢复流程跳过已由 `RestoreDrafts()` 标为 `ready` 的草稿文档，不覆盖未保存恢复内容。
