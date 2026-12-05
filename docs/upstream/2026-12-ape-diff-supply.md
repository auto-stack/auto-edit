# auto-edit → auto-lang 上游供料包：APE Diff 扩展点与主区插件页签（Wave VI 底座 A，2026-12-05）

> **来源裁定**：2026-12-05 用户裁定采用**两步走**演进方案，并以 **「JSON / TOML 语义 Diff（键序无关 + 原行号编辑回环） + Beyond Compare 次要差异忽略规则（含 `.at` / 通用注释空白）」** 作为首个端到端切片，随后在 Step 2 推进 `tabs[]` 页签化与 `ui.editor_tab/v1` + CSV 表格 Diff。
> **设计锚点**：[003 · APE 轻量工作台扩展蓝图](../designs/003-ape-lightweight-ide-extensions.md) · [004 · Beyond Compare 级 Diff 扩展架构](../designs/004-ape-diff-extensions.md) · [Diff 视图契约](../specs/modules/diff-view.md)
> **APE 上游指针**：[APE 宿主规范](../../../auto-lang/docs/specs/ace-migration/ape-host.md) · [APE 交付路线图](../../../auto-lang/docs/design/strategy/ape-delivery-roadmap.md) · [AutoScape 扩展与 DevTools 设计](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md)
> **上游实勘证据基**：`auto-text-core/src/diff/{mod.rs,envelope.rs}`、`auto-ape/src/{lib.rs,ui.rs,abi.rs,host_sdk.rs,resident.rs}`、`auto-edit` `src/back/{api.at,fsys.at}` 与 `src/front/editor_store.at`。
> **不可破约束**：① 现有 `diff_files`（`9915`）与 `diff_files_window`（`9921`）默认返回体**逐字节不变**（`frozen ③`）；② `100 MB` diff 窗口档 `≤ 2s`（现测 `784.8 ms`）零退化；③ `T15/T16` 下游矩阵零回归。

---

## 1. 供① · `auto-text-core` 扩展构建器与声明式过滤执行器

- **诉求**：在 `crates/auto-text-core/src/diff/` 保留 `diff_files_envelope` 与 `diff_files_envelope_window` 逐字节不变的前提下，新增带可选过滤规则与原行号映射的扩展入口（建议 `diff_lines_with_options` / `diff_files_envelope_ext`）：
  1. **声明式过滤执行器（`FilterRuleSet`）**：在 Rust 侧直接对行切片执行 `resource` 级忽略规则，避免大文件每行回调 AV 虚拟机：
     - `ignore_leading_trailing_ws`（行首尾空白归一化）
     - `ignore_all_ws`（空白折叠）
     - `unimportant_regex`（有界正则匹配，带模式长度/编译检查与步数/DFA 防 ReDoS 保护；匹配行在对比前可选参与对齐或标记为次要）
     - `line_comment_prefixes`（如 `["//", "#"]` 纯注释行判定）
  2. **原行号映射透传（`orig_line_a` / `orig_line_b`）**：支持语义规范化 Provider 传入 `1-based` 原文件行号表（`0` 表示虚拟/合成行），使扩展 envelope 在保留规范化对比结果的同时，把可跳转的原文件行号透传给下游 `DiffEditOpen`。
  3. **重要性字段扩展（仅扩展入口输出）**：
     - 行对象新增可选字段 `"imp": "important" | "unimportant"`（缺省 `"important"`）以及 `"orig_lo": usize` / `"orig_ro": usize`（或在扩展模式下直接填充可回跳行号并保留逻辑序号）；
     - Hunk 对象新增 `"important": bool`（若 hunk 内全部变更行均为 `unimportant`，则 `important = false`，供 `F7`/`Shift+F7` 跳过）。
- **动机**：Beyond Compare 级“忽略次要差异”与“语义比对后跳回原行编辑”必须由 Rust 核心统一产出结构化 envelope，才能零损失复用 `auto-edit` 现有的 600 行均一化视图、三段字符级着重与 `DiffSaveHook`。
- **验收建议**：对同一份修改分别测试“无规则”“仅 `unimportant_regex` 命中”“带 `orig_line_map` 映射”三种输入，验证默认 `9915`/`9921` 路径逐字节零差异，扩展路径 `imp` 与 `hunks[].important` 精确。

---

## 2. 供② · `auto-ape` `diff.filter/v1` 扩展点契约与校验器

- **诉求**：在 `crates/auto-ape` 中新增常量 `DIFF_FILTER_POINT: &str = "diff.filter/v1"`，并在 `ExtensionRegistry::autoedit_default()` 登记。
- **允许载荷与边界**：
  - **`resource`（首期主路径，零 AV 开销）**：声明式规则 JSON（`≤ 16 KiB`、`≤ 64` 条规则、单条正则 `≤ 256 B`）：
    ```json
    {
      "schema": "ape.diff-filter/v1",
      "rules": [
        { "id": "ws-trim", "kind": "ignore_leading_trailing_ws" },
        { "id": "line-comment", "kind": "unimportant_regex", "pattern": "^\\s*(//|#).*$" },
        { "id": "iso-ts", "kind": "unimportant_regex", "pattern": "\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2}Z" }
      ]
    }
    ```
    宿主加载即校验：非法 `kind`、超条数、超长度或无效正则一律返回 `Error::Resource` / `Error::Budget`，不推进目录修订号。
  - **`abc` / `source`（可选进阶，严格门控）**：仅允许小文件（如 `≤ 256 KiB`）且受 AV 步数/内存/墙钟预算约束；第三方包继续沿用 `PLAN-1199` 拒绝 `source` 载荷（`Error::Permission`）。
- **激活匹配**：支持 `on_language:<lang>`、`on_suffix:<.ext>`、`on_command:<id>`，未匹配文件零读取、零编译。

---

## 3. 供③ · `auto-ape` `diff.provider/v1` 扩展点契约与执行管线

- **诉求**：在 `crates/auto-ape` 中新增常量 `DIFF_PROVIDER_POINT: &str = "diff.provider/v1"`，并在 `ExtensionRegistry::autoedit_default()` 登记。
- **允许载荷与权限**：
  - 允许 `abc`（须声明 `code.abc` 权限，经 `verify_abc` 与 Ed25519 信任校验）与仅首方 `source`（第三方 `source` 拒绝）。
  - **纯数据变换边界**：默认**不授予** `fs.*` / `net.*` 能力，文件内容由宿主按门禁读取后喂入，防止插件绕过宿主大小门私自读盘。
- **输入契约**：
  ```json
  {
    "path_a": "left.json",
    "path_b": "right.json",
    "text_a": "...",
    "text_b": "...",
    "settings": {}
  }
  ```
  - 默认单侧输入上限 `512 KiB`（可配置上限 `≤ 1 MiB`）；
  - AV 执行预算（建议默认 `500_000` steps、`32` frames、`2 MiB` slot、`150 ms` 墙钟）并透传 `CancelFlag`。
- **输出契约（双模式，`mode` 判别）**：
  1. **`mode: "canonical_lines"`（Step 1 主力，复用宿主文本 Diff 壳）**：
     ```json
     {
       "mode": "canonical_lines",
       "lines_a": ["{\"a\": 1,", "\"b\": 2}"],
       "lines_b": ["{\"a\": 1,", "\"b\": 3}"],
       "orig_line_a": [3, 2],
       "orig_line_b": [1, 2],
       "unimportant_lines_a": [],
       "unimportant_lines_b": [],
       "diagnostics": []
     }
     ```
     - 校验规则（`validate_diff_provider_output`）：`lines_a.len() == orig_line_a.len()`（`b` 侧同），行数上限（如 `≤ 32_768` 行），每行有效 UTF-8 且单行字节受限；越界返回 `Error::Result` / `Error::Budget`。
  2. **`mode: "structured_table"`（Step 2 预留，服务 CSV/TSV 等表格 Diff）**：
     - 输出 `columns[]`、`rows[]`（含行差异状态 `same|added|deleted|modified`、单元格差异掩码、`orig_line_a`/`orig_line_b`）与 `diagnostics[]`。
- **降级契约**：当触发体积超限、`diagnostics` 报错（如输入本身为非法 JSON）、AV trap、超预算或取消时，宿主**自动降级回原生 `auto-text-core` 文本 Diff**，并将结构化降级原因回传给 UI 展示，绝不静默吞错或卡死主线程。

---

## 4. 供④ · `auto-ape` `ui.editor_tab/v1` 与 `UiNode::Table`（Wave VI-A2，AutoEdit × AutoScape 共享）

- **诉求**：在 `crates/auto-ape/src/ui.rs` 中新增 `UI_EDITOR_TAB_POINT: &str = "ui.editor_tab/v1"`，并在 `ExtensionRegistry::autoedit_default()`（及后续 `autoscape_default()`）登记，复用 `CAP_UI_RENDER = "ui.render"` 权限。
- **三层对象模型（与 [AutoScape 扩展设计](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md) 1:1 同构）**：
  1. **`TabDescriptor`（Package 声明）**：`tab_type`、`title`、可选 `icon`、激活条件、`supports_multiple_instances: bool`。
  2. **`Session`**：复用 `ResidentPluginSession` 或无状态 AV 调用，受 fuel/slot/取消门控。
  3. **`EditorTabInstance`（ViewInstance）**：宿主分配唯一 `tab_id` 与单调递增 `request_gen`。支持同一插件同时打开多个独立实例页签；关闭单页立即回收对应状态；导航/热更/关页后按 `request_gen` 丢弃过期回调；单页 faulted 时仅影响该页签（展示错误页或保留上一正常帧）。
- **新增受检表格原语 `UiNode::Table`**：
  - 现有 10 类 `UiNode`（上限 256 节点 / 32 KiB）无法承载 CSV/Hex/SQLite 等高密度视图。建议新增：
    ```rust
    UiNode::Table {
        id: String,
        columns: Vec<TableColumn>,   // id, title, width_hint?
        rows: Vec<TableRow>,         // row_id, cells: Vec<TableCell { text, tone? }>, source_line?
        total_rows: usize,
        offset: usize,
        row_action: Option<String>,
    }
    ```
  - **独立安全预算**：列数 `≤ 32`、单次视口切片行数 `≤ 200`、单元格文本 `≤ 512 B`、继续复用 `contains_unsafe_markup` 拒绝 `<script`/`javascript:`，并要求 `offset + rows.len() <= total_rows`。

---

## 5. 供⑤ · VM / `auto-ui-runtime` 原生桥接端点与脚手架

沿用 `code_editor_ape_*` 与 `669`/`687` 端点家族惯例（标量 JSON 字符串返回，错误走 `err` 字段值不 raise，同时兼容 merged / split HTTP / a2r）：

1. **Step 1（随 Wave VI-A1）**：
   - `code_editor_ape_diff_catalog() -> String`：返回当前宿主已授权且激活的 `diff.provider/v1` 与 `diff.filter/v1` 列表（含 `id`、`title`、`suffixes`、`point`）。
   - `code_editor_ape_diff(path_a, path_b, ctx, provider_id, filter_id, hide_unimportant) -> String`：串联 APE `diff.provider/v1`（若指定/命中且在预算内）→ `auto-text-core` 扩展构建器（带 `diff.filter/v1` 规则）→ 返回扩展 envelope + `ape_notice`（含是否降级及原因）。
2. **Step 2（随 Wave VI-A2）**：
   - `code_editor_ape_tab_open(plugin_id, tab_type, init_json) -> String`
   - `code_editor_ape_tab_event(tab_id, action, payload_json) -> String`
   - `code_editor_ape_tab_close(tab_id) -> String`
   - `code_editor_ape_tab_view(tab_id) -> String`
3. **开发者脚手架（可选跟随 `auto-man` `auto ape init`）**：新增 `diff-filter` / `diff-provider` / `editor-tab` 模板，便于社区与自举开发快速打包 `.apepkg`。

---

## 6. 优先级、验收形态与消费回执

- **推荐交付分波**：
  1. **Wave VI-A1（优先）**：供① + 供② + 供③ + 供⑤（Step 1 两端点）→ 解锁 `auto-edit` `PLAN-030`（JSON/TOML 语义 Diff + 忽略规则首切片）。
  2. **Wave VI-A2（次之）**：供④ + 供⑤（Step 2 四端点）→ 同步解锁 `auto-edit` `PLAN-031`（typed tabs + CSV 表格 Diff）与 `auto-scape` 原生工具页签。
- **上游验收门禁建议**：
  - `auto-text-core`：默认 `9915`/`9921` 输出逐字节不变；过滤规则与 `orig_line_map` 黄金用例全绿；正则 ReDoS 边界单测通过。
  - `auto-ape`：新增扩展点准入/越权/超预算/取消/坏输出负控测试全绿；`UiNode::Table` 深度与字节边界校验通过。
- **下游消费回执（待上游交付后登记）**：
  - **Wave VI-A1 已核销（2026-12-05，`auto-lang@0e1041e099` / `auto-ui@d13c1cf5` `PLAN-1239` → `auto-edit` `PLAN-030`）**：
    - 供①（`auto-text-core` `FilterRuleSet`、`diff_files_envelope_ext` / `diff_lines_envelope_ext`）、供②（`diff.filter/v1`）、供③（`diff.provider/v1` + `av.text-entry.str/1`）与供⑤ Step 1（`9927` `code_editor_ape_diff_catalog`、`9928` `code_editor_ape_diff`）已在 `auto-edit` `PLAN-030` 完成实窗端到端消费；
    - 实窗 E2E `specs/auto-edit/tests/ape_diff_e2e.py` 14/14 PASS（目录发现、JSON 键序无关规范化+切换+原行号回跳保存自动重比、TOML 分节/注释规范化、`.at` 次要差异隐藏与 `F7` 跳过、非法 JSON `provider_diagnostic` 自动降级、关闭清态）；
    - 既有回归 `specs/auto-edit/tests/smoke_t234_diff.py` ALL PASS（`9915`/`9921` 与非 APE 路径零退化）；
    - 注意：宿主构建需启用 `auto-ui-tools --features ape-av` 与 `auto-ape --features av`，方可执行 `diff.provider/v1` 的 `abc`/`source` 沙箱。
  - Wave VI-A2（供④ `ui.editor_tab/v1` + `UiNode::Table` 及供⑤ Step 2 四端点）待后续立项交付后在 `auto-edit` `PLAN-031` 核销。
