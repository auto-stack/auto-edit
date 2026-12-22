# 003 · AutoEdit × APE：轻量高性能工作台与“轻量版 VS Code”扩展蓝图

> **日期**：2026-12-22（2026-12-04 初版） · **状态**：设计基线（Wave VI 底座 A/B/C/D 已交付；下一阶段按 **APE Wave VII / `auto-parser` Phase 9** 推进）
> **AutoEdit 锚点**：[北极星战略 v2](../strategy/002-north-star-v2.md) · [规范总览 00-overview](../specs/00-overview.md) · [架构总纲 01-architecture](../specs/01-architecture.md) · [Tree-sitter 高亮与大纲设计](001-treesitter-highlight-outline.md)
> **APE 上游指针**：[Design 70 · APE](../../../auto-lang/docs/design/70-auto-plugin-engine.md) · [APE 交付路线图](../../../auto-lang/docs/design/strategy/ape-delivery-roadmap.md) · [APE 宿主规范](../../../auto-lang/docs/specs/ace-migration/ape-host.md) · [auto-parser Design 07（Wave VII / Phase 9）](../../../auto-parser/docs/design/07-ape-editor-cst-and-lightweight-language-intelligence.md) · [PLAN-1227 产品级最后一公里闭环](../../../auto-lang/docs/plans/archive/1227-ape-product-last-mile-e2e.md)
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

### 2.2 基于 ParserGen Tier A 为主轨、LSP 按需选配的双轨 Outline 与符号导航
- **架构裁定（2026-12-22，APE Wave VII）**：外部重型 LSP（`rust-analyzer` / `clangd` / `pyright`）常驻 CPU/内存开销过高，不作为默认主轨。AutoEdit 统一采用 **Tier 0 `editor.parser/v1`（`.apg` 增量 CST） → Tier 1 进程内 Tier A 轻量符号索引（默认主轨） → Tier 2 `language.lsp/v1`（显式按需重轨）** 三层优先级：
  - **默认无外部进程（Tier 0 + Tier 1）**：通过 `.apepkg` 内嵌 `grammar.apg` 与 `symbols.at`（`SYM1`）直接提供真 CST 嵌套大纲、语法错误标红、跨文件声明跳转、引用查找与轻量签名 Hover；
  - **显式开启外部 LSP（Tier 2）**：仅在需要深度静态类型求解/宏展开/外部格式化时按需拉起；冷启、未启、崩溃或撤权时自动无感退回 Tier 0/1，保证“打开即有大纲与导航、绝不空白、绝不拖慢编辑器”。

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

## 5. 执行状态与 Wave VII 实施顺序（2026-12-22 更新）

Wave VI 底座 A/B/C/D 及 `PLAN-030`～`033`（Diff 扩展、`ui.editor_tab/v1` CSV Diff、`auto-lang-dev` 自举包、`syntax/v2 + folding + decoration`）已完成落地。下一阶段正式进入 **APE Wave VII / `auto-parser` Phase 9**（详设见 [auto-parser Design 07](../../../auto-parser/docs/design/07-ape-editor-cst-and-lightweight-language-intelligence.md)），按**先底座、后语言包**顺序推进：

1. **Wave VII-A / Phase 9A**：落地 `editor.parser/v1`，让 AutoEdit（`auto-ui-runtime` CodeEditor）直接运行 `.apepkg` 内嵌 `grammar.apg` 增量 `ParserSession`（真 CST 高亮、折叠、注入、嵌套大纲与语法错误诊断）。
2. **Wave VII-B / Phase 9B**：落地 Layer A 纯 CST `symbols.at`（`SYM1`）与进程内有界 `WorkspaceSymbolIndex`，接入既有 `code_editor_ape_lsp_symbols` / `navigate`（外部 LSP 降级为按需重轨）。
3. **Wave VII-C / Phase 9C**：批量制作并实窗验收 **P0**（Python 3、C99/C11、Shell/Bash）与 **P1**（JS/TS、Lua、Go、Rust 轻量符号版）生产级 `.apepkg` 语言包矩阵，完成与外部 LSP 的内存/延迟对比门禁。
