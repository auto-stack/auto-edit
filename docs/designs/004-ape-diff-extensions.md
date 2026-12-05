# 004 · AutoEdit × APE：Beyond Compare 级 Diff 扩展架构与分期路线

> **日期**：2026-12-05 · **状态**：设计基线（已裁定：两步走 + 首切片 JSON/TOML 语义 Diff & 忽略规则）
> **AutoEdit 锚点**：[北极星战略 v2](../strategy/002-north-star-v2.md) · [003 · APE 轻量工作台扩展蓝图](003-ape-lightweight-ide-extensions.md) · [Diff 视图契约](../specs/modules/diff-view.md) · [上游供料包 2026-12-ape-diff-supply](../upstream/2026-12-ape-diff-supply.md)
> **APE 上游指针**：[APE 宿主规范](../../../auto-lang/docs/specs/ace-migration/ape-host.md) · [APE 交付路线图](../../../auto-lang/docs/design/strategy/ape-delivery-roadmap.md)
> **兄弟宿主协同**：[AutoScape 扩展与 DevTools 设计](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md)（共享 `ui.editor_tab/v1` 主区原生页签抽象）

---

## 1. 现状基线与 4 条实码硬约束

在把 Beyond Compare 级扩展能力接入 `auto-edit` 之前，必须先尊重现行 M3 Compare 全链路实码形成的 4 条硬约束：

1. **高速比对内核已稳、性能门禁很薄**：
   - 文本比对（`diff_files` / `9915`、`diff_files_window` / `9921`、`diff_snapshots` / `9916`）与目录比对（`diff_dirs` / `9917`）全部直通 Rust `auto-text-core/src/diff/`（histogram + patience 锚点分块 + 行内三段字符级 refinement + Rope 子树哈希剪枝）。
   - `100 MB` diff 窗口档实测 `784.8 ms`（≤ 2s 硬门禁已武装），全量形态亦踩线过门。**任何 APE 插件机制都绝不能插在裸大文件快路上。**
2. **现行 Diff 视图是“单槽全幅覆层”，还不是页签**：
   - [app.at](../../specs/auto-edit/src/front/app.at) 中 `diff_open` / `dir_mode` / `diff_buf_open` 以条件替换方式覆盖编辑区（会卸载 `code_editor`），导致 `DiffEditOpen` 必须先藏起 diff 视图才能挂载编辑器，`diff_edit_return` 保存后再弹回视图。
   - [editor_store.at](../../specs/auto-edit/src/front/editor_store.at)（3,395 行）已沉淀 60+ 扁平 `diff_*` / `dir_*` 状态字段，继续往单槽全局状态里硬塞多种插件格式视图会迅速失控。
3. **AutoUI VM 视图有硬约束**：
   - 现行并排/内联文本 Diff 依靠**单 `for` 零 `if` 均一化预变换 + 600 行显示 cap + 根视图快照锚**才在 VM / 原生双轨稳定跑通（详见 [diff-view.md](../specs/modules/diff-view.md)），且 `T15/T16` MCP 自动化矩阵直接依赖这些根视图锚点。
4. **APE 现行 `UiNode` 不适合承载高密度同步文本 Diff**：
   - [auto-ape/src/ui.rs](../../../auto-lang/crates/auto-ape/src/ui.rs) 当前仅提供 10 个基础原语（`column` / `row` / `text` / `button` / `badge` / `input` / `toggle` / `select` / `divider` / `list`），硬上限 `MAX_UI_NODES = 256`、`MAX_UI_BYTES = 32 KiB`。
   - 强行用 `UiNode` 拼接 600 行双栏同步文本 Diff 会立刻撞爆节点预算，并丧失行内三段着重色、滚动同步与 `DiffEditOpen` 编辑回环。

---

## 2. 三层职责分治（底座 × 宿主壳 × APE 插件）

基于上述约束，确立**“内核留速、宿主留壳、插件扩语义与异构视图”**的三层分治架构；**暂不新建独立 `auto-diff` 仓**（前期可用 `auto-edit --diff` 验证独立比对体验，待确认独立产品发行边界后再基于共享底座拆壳）：

| 层级 | 归属 | 保留与演进内容 | 关键边界 |
|---|---|---|---|
| **高速比对内核** | `auto-text-core`（Rust） | 保留文本 histogram+patience、Rope 快照 diff、目录遍历与同步；新增 ① **`diff.filter/v1` 声明式规则原生执行器**（空白/注释/有界正则）；② 带 `imp`（`important` / `unimportant`）与 `orig_line_map` 透传的扩展 envelope | 原有 `9915`/`9921` 默认输出逐字节不变（`frozen ③`）；声明式规则下沉 Rust，确保大文件也能零 AV 步耗开启忽略规则。 |
| **宿主 Diff 渲染壳** | `auto-edit` | 保留并排/内联 600 行均一渲染、hunk 导航（`F7`/`Shift+F7`）、编辑跳转（`DiffEditOpen`）与保存自动重比（`DiffSaveHook`）；按**两步走**先接线顶栏再演进为 typed `tabs[]` | 文本与结构化文本类 Diff（JSON/TOML/YAML 等）统一复用宿主 Diff 壳，不让每个插件重造一遍双栏文本渲染器。 |
| **APE 插件层** | `auto-ape` + `.apepkg` | ① `diff.filter/v1`（重要性与忽略规则包）；② `diff.provider/v1`（格式语义规范化与结构化比对器）；③ `ui.editor_tab/v1`（完全异构的主区视图页签，如表格/Hex/图片/SQLite） | 普通纯文本打开零加载；仅在命中后缀或显式选择时按需激活。 |

> **边界裁定**：**3-Way Merge（三路合并）** 强耦合 `diff3` 算法与编辑器写路径，归属内核与编辑壳演进路线，不作为 APE 首切片；**目录同步向导**继续沿用 `auto-text-core/src/diff/dirs.rs` 框架演进。

---

## 3. 首切片选型与为何先做 JSON/TOML 而非 Auto `.at` 源码语义 Diff

### 3.1 候选切片对比与最终选型

| 候选切片 | 覆盖的 APE 扩展点 | 对现行底座侵入度 | 编辑回环闭环度 | 顺位 |
|---|---|---|---|---|
| **① JSON / TOML 语义 Diff + 忽略规则** | `diff.provider/v1` + `diff.filter/v1` | **低**（直接挂接现有双栏/内联壳） | **完整**（通过 `orig_line_a/b` 反查原始行号，跳回原文件精准编辑并保存重比） | **★ 首切片（Step 1）** |
| **② CSV / TSV 表格 Diff** | `diff.provider/v1` + `ui.editor_tab/v1` + `UiNode::Table` | 中（依赖 `tabs[]` 页签化与表格原语） | 需定义单元格→源行回跳协议 | **第二切片（Step 2）** |
| **③ 3-Way Merge 冲突解决** | 主要为内核与多栏编辑壳 | 高 | 强耦合写路径 | **归回内核路线** |

### 3.2 为什么先做 JSON/TOML，而不是直接做 Auto `.at` 源码语义 Diff？

1. **复杂度与确定性差异**：
   - JSON / TOML（以及后续 `.atom` 配置）的语义等价本质是**键序无关 + 空白/格式无关的树形规范化**。用纯 Auto 编写为 `.abc` 载荷仅需数百行，且完全落在 AV 步数与内存槽预算内。
   - `.at` 编程语言源码语义 Diff 涉及词法/语法容错、AST/CST 节点对齐、块移动与作用域匹配，手写 `.abc` 不仅极易撞上 AV 步数墙，还会与 `ace` 语法演进脱节。
2. **工具链依赖顺序**：
   - `.at` 源码级语义 Diff 应等待 Wave VI 的 `parsergen` / `ace` CST 能力暴露给 APE 后自然合流（详见 [003 · §2.1](003-ape-lightweight-ide-extensions.md)）。
3. **`.at` 文件在首切片即可直接受益**：
   - 通过首切片同步交付的 **`diff.filter/v1`（Auto / 通用代码次要差异规则包）**，`.at` 源码比对在 Step 1 就能立即获得 Beyond Compare 式**忽略 `//` 注释、前导/尾随空白、时间戳**的一键过滤与 `F7` 跳过能力。
   - 真实测试夹具直接取自本仓现役资产：`budgets.json`、`Cargo.toml`、`plugin.atom` 与 `.at` 源码文件。

---

## 4. Step 1 详细设计（首切片：`diff.filter/v1` + `diff.provider/v1` 接现行 Diff 壳）

Step 1 **不改动** `T15/T16` 矩阵依赖的 `diff_open` 单槽视图结构和根视图锚点，以最小侵入方式打通 Beyond Compare 级扩展链路：

### 4.1 `diff.provider/v1`：`canonical_lines` 规范化投影链路

1. **输入与激活**：命中文件后缀（如 `.json` / `.toml`）或在 Diff 顶栏模式选择器中选中对应 Provider 时，宿主检查体积门禁（默认单侧 `≤ 512 KiB`，可配上限 `≤ 1 MiB`）。
2. **沙箱执行**：APE 在无 `fs.*` / `net.*` 权限的受控 AV 沙箱中调用插件入口，传入 `{ path_a, path_b, text_a, text_b, settings }`。
3. **投影回接内核**：
   - 插件输出 `mode: "canonical_lines"`：`lines_a`、`lines_b`（按规范键序与稳定格式重排后的文本行）、`orig_line_a`、`orig_line_b`（1-based 原文件行号，`0` 表示虚拟/合成行）、可选 `unimportant_lines_a/b` 与 `diagnostics`。
   - 宿主将 `lines_a` / `lines_b` 交给 **Rust `auto-text-core`** 执行 histogram + `refine_inline` + envelope 构建，行号列优先渲染 `orig_line_a/b`。
   - **自动继承全部宿主能力**：双栏/内联切换、600 行渲染 cap、三段字符级着重、hunk 导航、`DiffEditOpen`（按 `orig_line` 精准跳回原文件行）与 `DiffSaveHook`（保存后自动重走 Provider 重比）。

### 4.2 `diff.filter/v1`：次要差异标注与一键隐藏

1. **规则加载**：支持 `resource`（声明式 JSON 规则集，由 `auto-text-core` 在 Rust 侧直接执行）与可选 `abc`（小文件行分类）。
2. **重要性标注**：扩展 envelope 在每行携带 `imp: "important" | "unimportant"`（缺省 `"important"`），在每个 hunk 携带 `important: bool`。
3. **纯前端零重比开关**：
   - Diff 顶栏新增“忽略次要差异”开关（`diff_hide_unimportant`）。
   - 关闭时：次要差异以弱化样式（如淡蓝灰）显示，保留上下文完整性。
   - 开启时：纯前端重算渲染投影隐藏 `imp == "unimportant"` 的纯次要行/块（与 `diff_vmode` 同款零后端重比），且 `DiffNext` / `DiffPrev`（`F7` / `Shift+F7`）跳过 `important == false` 的 hunk。

### 4.3 `EditorStore` 与 Diff 顶栏最小增量

- `EditorStore` 新增状态字段：
  - `diff_provider_id str = "auto"`（`"auto"` / `"native"` / 插件贡献 ID）
  - `diff_filter_id str = ""`（当前激活的忽略规则集 ID）
  - `diff_hide_unimportant bool = false`
  - `diff_ape_notice str = ""`（降级/规则跳过/解析诊断提示，amber 显示，绝不静默）
- 顶栏增量控件：模式选择按钮/下拉（文本 ↔ 语义 Provider）、“忽略次要”切换钮、以及 `diff_ape_notice` 非空时的单行提示标签。

### 4.4 大文件预算与故障降级门禁（绝不静默）

| 通道 | 输入上限 | 执行预算 | 超限 / 异常行为 |
|---|---|---|---|
| **原生 `auto-text-core`** | 100 MB+（窗口档 `784.8 ms`） | Rust 原生 | 始终可用，作为最终兜底 |
| **`diff.filter/v1`（`resource`）** | ≤ 50 MB（对齐大文件模式阈值） | Rust 正则引擎（带 DFA/步数上限防 ReDoS） | 超 50 MB 或规则编译失败 → 跳过次要标注，`diff_ape_notice` 显示原因 |
| **`diff.provider/v1`（`abc`）** | 单侧 ≤ 512 KiB（可配至 1 MiB） | AV steps/frames/slot/wall-clock + `CancelFlag` | 超体积 / 语法解析失败（如非法 JSON）/ AV trap / 超预算 → **自动回退原生文本 Diff**，并在 `diff_ape_notice` 展示明确原因 |

---

## 5. Step 2 详细设计（宿主多页签化 + `ui.editor_tab/v1` + CSV 表格 Diff）

在 Step 1 验证完 Diff 语义扩展点后，Step 2 解决现行“单槽覆层”结构债，并与 AutoScape 打通 `ui.editor_tab/v1`：

1. **主区 `tabs[]` Typed-Tab 升级**：
   - 将 `EditorStore.tabs[]` 从单一文件 tab 扩展为带 `kind` 的页签模型：`kind ∈ { "file", "diff", "dir_diff", "plugin_tab" }`。
   - **直接收益**：支持同时打开多个文件/目录 Diff 页签；点击“编辑 A/B 侧”时只需切到对应 `file` tab 编辑保存，**不再销毁或隐藏 Diff 页签**；保留顶层快捷入口以兼容 `T15/T16` 矩阵回归。
2. **对齐 AutoScape 三层对象模型**：
   - 严格沿用 [AutoScape 扩展设计 §2](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md#L22-L32) 的 **Package / Session / ViewInstance** 分离：
     - `Package`：声明 `tab_type`、图标、权限（`ui.render`）与插件级持久设置；
     - `Session`：复用 `ResidentPluginSession` 或无状态 AV 调用，受 fuel/内存/取消门控；
     - `ViewInstance`：宿主分配 `tab_id` 与单调递增 `request_gen`，同插件可开多个独立页签，关页即回收，过期代次结果丢弃，单页故障不影响其他页签与编辑器主缓冲。
3. **`UiNode::Table` 与第二切片（CSV/TSV 表格 Diff）**：
   - 为 `ui.editor_tab/v1` 在 `UiNode` 中增补**视口窗口化表格原语 `UiNode::Table`**（固定列头 + 窗口化行切片 + 单元格级差异着色 + 行/单元格点击回传 `row_idx`）。
   - 支撑 **CSV / TSV 表格 Diff**（列对齐、数值容差、主键对齐、点击行回跳原 CSV 文件行）以及后续 Hex、SQLite 表检视、AutoDown 原生预览与 AutoScape DevTools。
4. **长期演进位**：
   - `.atom` 键序无关语义 Diff；
   - 基于 Wave VI `parsergen` / CST 的 `.at` 源码语义 Diff；
   - `auto-edit --diff <left> <right>` 独立启动参数，验证轻量比对工具形态。

---

## 6. 分期实施路线（上下游计划拆分）

| 阶段 | 所属仓 | 计划范围 | 关键交付与退出条件 |
|---|---|---|---|
| **Wave VI-A1** | `auto-lang` | APE Diff 扩展点底座（供①②③ + 供⑤ Step 1） | `auto-text-core` 扩展 envelope + 声明式过滤执行器；`auto-ape` 登记 `diff.filter/v1` 与 `diff.provider/v1`；VM/runtime 桥接端点可用 |
| **PLAN-030** | `auto-edit` | Step 1 消费 + 首切片插件包 | `EditorStore` / 顶栏接线；交付 `json-toml-semantic-diff.apepkg` 与 `common-diff-filters.apepkg`（含 `.at` 忽略规则）；`T15/T16` 与 100 MB diff 零回归 |
| **Wave VI-A2** | `auto-lang` / `auto-ui` | 主区插件页签底座（供④ + 供⑤ Step 2） | `auto-ape` 登记 `ui.editor_tab/v1` 与 `UiNode::Table`；AutoUI 表格原语与多页签实例桥接落地 |
| **PLAN-031** | `auto-edit` | Step 2 Typed-Tab 化 + CSV 表格 Diff | `tabs[]` typed-tab 升级、`diff_open` 解耦、接入 `ui.editor_tab/v1` 与 CSV/TSV 表格 Diff 第二切片 |
