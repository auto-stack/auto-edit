# 003 · AutoEdit × APE：轻量高性能工作台与“轻量版 VS Code”扩展蓝图

> **日期**：2026-12-04 · **状态**：设计基线（候选方向，待选定优先级后立项）
> **AutoEdit 锚点**：[北极星战略 v2](../strategy/002-north-star-v2.md) · [规范总览 00-overview](../specs/00-overview.md) · [架构总纲 01-architecture](../specs/01-architecture.md) · [Tree-sitter 高亮与大纲设计](001-treesitter-highlight-outline.md)
> **APE 上游指针**：[Design 70 · APE](../../../auto-lang/docs/design/70-auto-plugin-engine.md) · [APE 交付路线图](../../../auto-lang/docs/design/strategy/ape-delivery-roadmap.md) · [APE 宿主规范](../../../auto-lang/docs/specs/ace-migration/ape-host.md) · [PLAN-1227 产品级最后一公里闭环](../../../auto-lang/docs/plans/archive/1227-ape-product-last-mile-e2e.md)
> **兄弟宿主协同**：[AutoScape 扩展与 DevTools 设计](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md)（共享 `ui.editor_tab/v1` 主区原生页签抽象）

---

## 1. 核心定位：本体保持极简高速，APE 按需生长为“轻量版 VS Code”

[北极星战略 v2](../strategy/002-north-star-v2.md) 确立了 AutoEdit 的基本盘：**viewing-first（浏览/比对/审阅优先）、1GB 大文件性能、diff 对打 Beyond Compare、编辑器本体不做重型语言服务与重型 Agent 宿主**。这与 APE 的**按需激活（`on_language` / `on_suffix` / `on_workspace_contains` / `on_command`）**天生契合：

- **零插件/纯文本场景**：不读取、不编译、不实例化任何语言或开发插件，保持毫秒级冷启与大文件内存预算；
- **开发者/审阅场景**：命中工程标记（如 `pac.at`）或文件后缀时，由 APE 按需拉起对应插件组合，使 AutoEdit 瞬间具备轻量 IDE 或专业比对工作台能力，同时不污染本体二进制体积与默认内存占用。

---

## 2. 四大核心插件方向

### 2.1 基于 Auto HIR + Schema 的类 Tree-sitter `parsergen` 语言包体系
- **痛点替代**：VS Code 的 TextMate 正则易回溯卡顿且无结构语义，传统 Tree-sitter 绑死 C ABI、难以跨端热插拔分发。
- **方案**：复用 Auto 语言仓已有 `ace/crates/syntax-grammar` / `syntax-core` / `syntax-runtime`，通过 `parsergen` 从声明式 Grammar Schema 生成紧凑语法表或纯 ABC 增量状态机，打包为单份 `.apepkg`：
  - 一份包同时贡献 `editor.syntax/v1`（高亮）、`editor.outline/v1`（结构大纲）、代码折叠与轻量语法错误提示；
  - 同一份包在桌面端（原生 AV）与浏览器端（`auto-ape-wasm`）完全同构运行，无需重编 AutoEdit。
- **演进要点**：为兼容 AutoEdit 大文件模式，需配合 APE Wave VI 的视口增量高亮（`editor.syntax/v2`）与代码折叠（`editor.folding/v1`）。

### 2.2 基于 LSP + 语法回退的双轨 Outline 与符号导航插件
- **现状复用**：APE 已交付 `language.lsp/v1`（白名单 `ManagedLspProcess`）、`editor.outline/v1` 与 AutoEdit 的 `tree_view.at` / `code_editor_ape_outline`（native `9924`）。
- **双轨无缝降级**：
  - **LSP 活跃时**：消费 `textDocument/documentSymbol` 拉取带嵌套层级与符号类型（Module / Struct / Impl / Fn / Field）的精确大纲树，并联动面包屑、`Ctrl+Shift+O` 快速跳转及 `definition` / `references`；
  - **无 LSP / 冷启中 / 大文件模式**：自动降级到 `parsergen` ABC 语法大纲，保证“打开即有大纲、绝不空白”。

### 2.3 `auto-man` + ACE 编译器自举开发插件包（`auto-lang-dev.apepkg`）
- **定位**：打开普通文本零加载；打开包含 `pac.at` 的工程（`on_workspace_contains: "pac.at"`）时自动激活，将 AutoEdit 变成 **Auto Studio Lite（用 AutoEdit 开发 Auto 自身）**。
- **多贡献闭环**：
  - 语言智能：`.at` 语法高亮 + Outline + `auto-lsp` / ACE `semantics-store` 实时诊断（`editor.diagnostics/v1`）与补全悬停（`language.intelligence/v1`）；
  - 构建/测试/运行：通过受控任务执行原语 `process.task` 驱动白名单 `auto.exe`（`auto check` / `build` / `run` / `test` / `ape dev`），绑定 `Ctrl+Shift+B` / `F5`（`editor.command/v1`）；
  - 开发态 UI：状态栏（`ui.status/v1`）切换目标后端（`AV` / `AC` / `A2R` / `Vue`）与构建状态；侧/底栏（`ui.panel/v1`）挂载 **Problems（点击错误直跳源码行）**、**Build Output** 与 **AutoUI 预览触发器**。

### 2.4 Beyond Compare 级文件/目录比对插件家族
- **定位**：AutoEdit M3（`PLAN-011 / 012 / 015 / 016 / 017`）已交付文本与目录基础 Diff 内核；Beyond Compare 的核心竞争力（按格式定制比对、重要性过滤、三路合并策略）以 APE 插件扩展而非全部塞进内核：
  - **格式专用比对器（`diff.provider/v1`）**：JSON / TOML / YAML / Atom 键序无关语义 Diff；CSV / TSV 列对齐与数值容差表格 Diff；Hex / SQLite 表数据 / 图片差异高亮 Diff；
  - **重要性与忽略规则（`diff.filter/v1`）**：按语言或正则将注释、空白、时间戳、版本号标为次要差异并支持一键忽略/过滤；
  - **三路合并与目录同步**：冲突块采纳（Left / Right / Both）与可编程目录同步过滤规则。
- **深入设计与上游供料**：[004 · Beyond Compare 级 Diff 扩展架构与分期路线](004-ape-diff-extensions.md) · [上游供料包 2026-12-ape-diff-supply](../upstream/2026-12-ape-diff-supply.md)（已选定为选项 B 首个落地球：两步走 + JSON/TOML 语义 Diff & 忽略规则）。

---

## 3. 另外四类高契合度 VS Code 常见插件

结合 AutoEdit“viewing-first / 大文件 / AI 时代工具工作台”定位，优先吸纳四类低耦合高价值插件：

1. **轻量 Git / SCM 与行内 Blame 插件**：侧栏 `ui.panel/v1` 展示工作区变更树，点击文件直接复用 AutoEdit 自家 Diff 视图审阅；支持 Hunk 级 Stage/Revert 与行尾 Blame 虚拟标注。
2. **大文件日志与结构化数据工作台（LogLens / JSON / CSV / SQLite）**：结合 1GB 大文件基础，提供日志级别着色/过滤/正则聚合、JSON Path 树形检视与表格/数据库检视，放大原生编辑器相对 Electron IDE 的性能优势。
3. **AutoDown / Markdown / Mermaid / Math 实时分屏预览插件**：复用 AutoUI + AutoDown 原生渲染链路在主区开只读预览页签，零浏览器开销。
4. **AI Patch 审阅与行级批注插件**：保持“AutoEdit 不是重型 Agent 宿主”的战略边界，专注接收外部 Agent（如 `auto-musk`）提交的 patch 批次，提供行级批注与逐 Hunk 接受/拒绝闭环。

---

## 4. 依赖的 4 项 APE 底座增量拼图（映射到 APE Wave VI）

在 APE 现有 10 类扩展点之上，支撑上述场景只需增量补齐 4 块可跨宿主复用的能力：

| 拼图 | 新增扩展点 / 原语 | 跨宿主复用价值 |
|---|---|---|
| **1. 主内容区插件页签与 Diff 扩展点** | `ui.editor_tab/v1`、`diff.provider/v1`、`diff.filter/v1` | 与 [AutoScape 工具页签](../../../auto-scape/docs/design/autoscape/extensions-and-devtools.md) 完全同构共享，支撑表格 Diff、Hex、AutoDown 预览、Git 历史页签。 |
| **2. 受控任务执行原语** | `process.task`（能力门控 + 白名单 + SHA-256 + `Stdio::piped` 流式输出 + 强杀回收） | 泛化 `language.lsp/v1`，同时服务 `auto-man` 构建/测试、`git` CLI 与外部 formatter/linter。 |
| **3. 编辑器装饰、折叠与视口增量高亮** | `editor.syntax/v2`（视口切片/增量）、`editor.folding/v1`、`editor.decoration/v1` | 支撑大文件局部着色、代码折叠、行内 Blame/Inlay Hints 与 Gutter 图标。 |
| **4. LSP 深度符号桥接与文档事件钩子** | `documentSymbol` / `definition` / `references` / `formatting` 桥接 + `on_did_save` / `on_did_change` | 让双轨 Outline、跳转与保存时自动格式化/增量诊断完整闭环。 |

---

## 5. 推荐切入顺序（供下一步选型立项）

| 候选切入点 | 验证目标 | 依赖前置 | 产出直观度 |
|---|---|---|---|
| **选项 A · `auto-lang-dev` 自举开发包**（方向 1+2+3 最小闭环） | `process.task` + `editor.diagnostics/v1` + `.at` 高亮/大纲 + `auto check/run` 跳行，在 AutoEdit 内直接开发 Auto 工程 | 需先补轻量 `process.task` 与 Problems 面板联动 | 极高（自举闭环，直接用于日常开发） |
| **选项 B · Beyond Compare 级结构化/规则 Diff 插件**（方向 4） | `ui.editor_tab/v1` + `diff.provider/v1` + `diff.filter/v1`（JSON/TOML 语义 Diff + 忽略规则） | 需主区插件页签与 Diff 扩展点 | 极高（直接放大 AutoEdit M3 Diff 差异化优势） |
| **选项 C · `parsergen` 通用语言包体系**（方向 1） | Auto HIR + Schema 生成纯 ABC 语法/大纲包，验证桌面与浏览器同构与视口增量高亮 | 依赖 `ace` `syntax-grammar` 对接与 `editor.syntax/v2` | 高（长期语言生态底座） |
