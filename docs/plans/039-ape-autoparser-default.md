---
plan_id: PLAN-039
status: executing
feature_name: AutoEdit 默认使用 APE 与 AutoParser，按需启用外部 LSP
author: [Codex]
created_at: 2026-12-28
updated_at: 2026-12-28
plan_revision: 2
current_step: 7
total_steps: 12
supersedes_spec_components:
  - docs/specs/modules/editor-store.md
  - docs/specs/modules/ape-syntax-fold-decor.md
  - docs/specs/modules/ape-auto-lang-dev.md
  - docs/specs/modules/actions-dsl.md
new_spec_components:
  - docs/specs/modules/ape-language-packs.md
touched_goals:
  - M7 连续代码编辑
  - M8 轻量工程工作台
affects:
  - specs/auto-edit
  - tools/portable
  - tools/bench
  - docs/specs
  - docs/designs/003-ape-lightweight-ide-extensions.md
  - docs/strategy/004-m5-m9-roadmap.md
  - ../auto-ui/crates/auto-ui-runtime
  - ../auto-parser
  - ../auto-lang/crates/auto-ape
  - ../auto-lang/crates/auto-text-core
  - ../auto-pacs/scripts
---

# [PLAN-039] AutoEdit 默认使用 APE 与 AutoParser，按需启用外部 LSP

## 0. 变更摘要

用户解压发行包，断网、未配置插件目录、未安装语言服务器，打开支持的源码就能看到 AutoParser 着色。编辑、滚动、折叠和跳转使用当前文档版本。只有用户为当前工作区和语言启用外部服务后，编辑器才可以启动 LSP。最终验收从发行包启动真实 AutoEdit 窗口，核对实际显示、跳转结果和子进程。

**2026-12-28 · Windows 交接。** 当前为 `executing`，已完成 T-01～T-07，继续 T-08～T-10。§8.1 是取代码和复验的入口，§6 是本轮用户确认的计时口径。共享计划与路线图在 AutoEdit 的 `main`，实现和验证报告在三个工作分支。全部工作验收通过后再独立复审及合入。

## 1. 目标

| 交付项 | 用户可观察的结果 | 任务 |
|---|---|---|
| 语言发现 | 自动识别所有随包语言，手选、另存、恢复、安装新语言后同步更新 | T-01～T-04 |
| 高亮绘制 | 首屏和编辑后的可见字形使用 APG 增量语法树计算的颜色，按包能力提供折叠、诊断和嵌入语言 | T-05 |
| 语言智能 | 本地大纲、定义、引用、悬停按能力可用，外部 LSP 可启用、停用和故障回退 | T-06、T-07 |
| 语言包发行 | 两端安装包离线可用，市场可增装、更新、回滚和卸载，升级保留选择 | T-02、T-03、T-08 |
| 实窗验证 | 逐语言、逐产物提供可复查的画面、来源、进程及编辑结果 | T-09～T-12 |

## 2. 架构方案

| 层 | 输入和输出 | 责任 |
|---|---|---|
| AutoParser | `grammar.at`、查询规则及可选 `symbols.at` → `grammar.apg`、`parser_manifest.json`、可选 `symbols.sym1` → `.apepkg` | 编译、校验、产出能力清单 |
| APE | 发行基线和已批准的用户包 → 宿主隔离的有效目录 | 验签、选择贡献、版本切换、权限和撤销 |
| AutoUI CodeEditor | 文档快照和视口 → `editor.parser/v1` 增量 CST → 实际绘制、诊断、折叠和符号 | 管理会话、缓存和失效，选择本地或已启用的外部服务 |
| AutoEdit | 路径、手选语言、工作区、编辑动作 → 宿主请求 → 可见状态与用户操作 | 复用同一解析结果和版本，展示能力、来源与降级原因 |

语法层用声明式 Schema 和增量 CST。Tier A 从 CST 提取轻量符号。编译器的 `dialect.at → ACE HIR` 保持独立，普通编辑无需启动编译器。既有 Tree-sitter、Syntect 和 APE 静态包保留为兼容路径，正常命中的 APG 文档只用一种主高亮来源。

## 3. 技术栈

AutoLang、AutoUI 原生 Iced CodeEditor、ACE/AV 与 A2R（`av` / `rs`，`merged` / `split`）、Rust `auto-parser-core` / `auto-ape`、Python Desktop MCP、原生窗口截图和 OS 进程观测、AutoPacs 本地候选制品。覆盖 Windows x86_64 和 Linux aarch64。Vue 不作为桌面实窗验收替身。

## 4. 需求分析与背景调查

- 用户要求在 AutoEdit 立项，将 §1 四项改造落地，默认 APE + AutoParser、外部 LSP 按需、实窗端到端验证。实施范围为 AutoEdit 及上述功能必要的上游改动和本地候选包验证，不含正式发版、生产市场发布、改变其他宿主默认行为或重写编译器。
- 依据 [设计 003 §2.1、§2.2、§5](../designs/003-ape-lightweight-ide-extensions.md)、[路线图 M7/M8](../strategy/004-m5-m9-roadmap.md)、[AutoParser 设计 07 §2～4](../../../auto-parser/docs/design/07-ape-editor-cst-and-lightweight-language-intelligence.md)、[APE 宿主规范](../../../auto-lang/docs/specs/ace-migration/ape-host.md) 和 [038 交付报告](../reports/038-m7-command-palette-quick-open-report.md)。路线图中 039～044 是讨论编号，本案给“当前文件符号与导航历史”提供符号来源，完整前进后退历史仍独立。029 保持暂停。
- 调查快照为 `auto-edit main@28befde`、`auto-ui master@6381012d`、`auto-parser main@d167ed8`、`auto-lang master@ce14f1e7b9`，本地发行参照 `auto-pacs@05344ff` 的 AutoEdit v0.5.1 / `ed7b478`。实施时核对 037/038 所记依赖与实际可构建组合，特别检查 037 文档事件惰性读取。现场 AutoUI 检出为另一开发分支，不能用其二进制代签主线。
- [EditorStore](../../specs/auto-edit/src/front/editor_store.at) 的 `SyncByteMeta` 用硬编码后缀和 `AUTO_APE_ROOT` 决定四种 APE 路由，手选语言早于大文件判断。JSON/Python 的旧 `plugin.at` 为 `treesitter_query`。手选菜单、[app.at](../../specs/auto-edit/src/front/app.at) 的 `code_editor`、`RefreshOutline` 与会话恢复均须一起核对。[已交付契约](../specs/modules/editor-store.md)见“本地语言高亮包”“大文件模式”。
- AutoUI 的 `crates/auto-ui-runtime/src/ui/code_editor/core/` 下，`render.rs → ape_frame → current_ape_route` 仍选 `editor.syntax/v1`，`ape.rs::run_ape_syntax_viewport_with_core` 才优先使用 APG。AutoEdit 的 [视口刷新契约](../specs/modules/ape-syntax-fold-decor.md) 只统计 token。`LspRefreshSymbols` 读取来源后再读旧大纲，可能丢失新结果。`ensure_editor_lsp_session` 会尝试启动已获权的服务，首装授予的包权限不能表示用户已启用 LSP。
- 上游[已验证 20 个包](../../../auto-parser/docs/plans/archived/026-wave8-language-pack-expansion-and-injection-matrix.md)，其中 13 个提供 `symbols.at`。AutoLang 需另接共享语法源。旧 [LSP 实窗脚本](../../specs/auto-edit/tests/ape_auto_lang_dev_e2e.py) 使用替身，旧 [远端目录脚本](../../specs/auto-edit/tests/ape_remote_catalog.py) 走单资源目录。Linux v0.5.1 ZIP 的文件表仅列程序和发行清单。
- 计划工作树为 `<autostack>/.wt/edit-039/auto-edit`（`codex/plan-039`），依赖仓同级，改动仓分支 `codex/edit-039-<repo>`，只读依赖固定提交。共享 Plan 留在主检出。执行前登记实际路径、提交和工具来源，保留其他工作树现场。临时证据用 `<autostack>/plan-artifacts/edit-039/<run>/` 下独立新目录。

## 5. 详细设计

### 5.1 语言清单与识别

以锁定的包清单作验收分母，不能根据成功加载的包反推支持范围。基线覆盖下表全部语言。扩展包用同一机制发现，无需改前端分支。

| 包或配置 | 必测文件 | 能力要求 |
|---|---|---|
| python、c、cpp、shell、typescript、lua、go、rust、java | `.py .pyi .c .h .cpp .cc .cxx .hpp .hh .hxx .sh .bash .js .jsx .ts .tsx .lua .go .rs .java` | APG + SYM1，JS/TS 共用语法包，保留各自显示名与 LSP 语言 ID |
| dockerfile、markdown、pymini、tsmini | `Dockerfile`、`Dockerfile.prod`、`.dockerfile .md .markdown .pym .tsm` | APG + SYM1，Markdown 含围栏注入 |
| autodown、html、css、json、sql、toml、yaml | `.ad .html .htm .css .json .sql .toml .yaml .yml` | APG，按实际 OUT1、FLD1、INJ1 提供能力，无 SYM1 不虚报导航 |
| AutoLang 追加 | 普通 `.at`、AutoUI `.at/.au`、`pac.at` | 共用 Auto 语法源，代码有高亮、折叠、大纲及本地符号，配置按实际结构提供能力 |

1. 新增构建入口 `tools/portable/build_language_packs.py`，从 `auto-parser/grammars/*/pack.at` 和 Auto 专用构建输入生成版本化索引。记录包 ID、版本、摘要、宿主、语言别名、后缀、文件名匹配、profile、查询能力。用独立预期清单断言覆盖，拒绝重复、漏项和能力降级。
2. Auto 复用 `auto-lang/grammars/auto-source.at` 和 `crates/core/src/source/cst/frontdoor.rs` 的 profile 选择。T-01 对照普通源码、`age-package`、`config-document` 及对应 overlay。已观察到同一 `editor_store.at` 在不同 profile 下可能无损但报错，必须用锁定版本重验。共享源只在构建暂存区组装，补查询规则和样本。当前 `pack-all` 无逐包 overlay，必要时以 `pack` 分别生成并纳入同一校验清单。避免多个提供者争抢 `.at`。
3. 宿主统一解析为语言 ID、匹配依据、包 ID/代次、能力与降级原因。插件页、未就绪、分页或 `big` 先拦截。其余优先手选（含纯文本），再按文件名规则、最长匹配后缀、未知纯文本处理。后缀忽略 ASCII 大小写，同优先级冲突提示明确选择，不能依赖遍历顺序。对共享后缀先识别专用文件名（如 `pac.at`），其余 Auto 文件按工程类型与有界文件头选择 profile，禁止逐个全文试解析。普通文本仅查轻量元数据，禁止实例化解析器或扫描工程。
4. 打开、另存、重命名、快速打开、切页、手选/恢复自动、会话恢复与包代次变化复用相同解析器选择。会话保存稳定 ID，兼容旧名称，禁止保存临时代次。语言菜单或命令面板动态列出可用语言。更换语言保持正文、脏态、光标、选区、滚动和撤销历史。

### 5.2 默认包、市场与更新

- 默认从随程序交付的可信只读基线和用户可写的 `autoedit` 专用目录构造有效目录，无需设置环境变量。保留 `AUTO_APE_ROOT` 作为显式隔离目录，避免污染用户配置或绕过既有测试。宿主初始化在第一次消费前完成，限制在 AutoEdit。共享 AutoUI 中的其他应用不自动加载 AutoEdit 包。
- 复用 `auto-parser-core/src/pack.rs`、`auto-ape/src/{pkg,parser_point,store,trust}.rs`。基础解析包只允许零权限资源，核验宿主、签名、摘要、ABI、依赖和贡献。T-01 实测单项 256 KiB、归档 2 MiB、市场下载 256 KiB、目录 32 包等现有限制，统计装齐后扩展余量。超限先定位生产者和消费者，保持有界校验。私钥不入仓、不入包。
- 兼容 [portable 单文件发布](../../tools/portable/build_portable.py) 与 AutoPacs 两端制品。首选在 AutoEdit 应用构建阶段嵌入经校验的基线索引与包资源，按需读载荷，避免把语言包编入所有宿主。核对 `auto-pacs/scripts/{package-payload.mjs,package-windows.ps1,spark-build-release.sh}` 真实收集路径，测试干净解压后的实际程序，防止只在开发树有效。
- 在 PLUGINS 面板接入 `auto-ape/src/marketplace.rs` 的签名目录、包下载、验证与侧载，以及 `PackageStore` 更新、回滚和撤权。网络仅由用户操作触发。有效的显式选择优先，已批准的同 ID 更新覆盖基线。拒收损坏包时保持旧代次。移除覆盖版恢复可信基线，用户停用或撤权则保持停用，跨重启和程序升级不复活。校验后原子发布，失败时旧版本仍可用，重复启动不重复安装。

### 5.3 真实绘制与增量解析

- 在 `ape_parser.rs` 复用每缓冲区的增量会话，`render.rs` 消费当前视口的 APG 样式。把 token 范围正确映射到文档 UTF-8 字节和换行、软折行后的字形，保留选区、查找命中、诊断及主题层次。滚动、编辑、撤销、主题和目录变化触发必要失效。渲染热路径不做磁盘读取、同步外部调用或每帧全文复制。
- 每次发布校验文档身份、生命周期代次、revision、包代次和视口。迟到结果丢弃，关页、卸载、撤权后清理关联会话、诊断和缓存。沿用 `ParserSession` 的线程归属，跨线程只传快照和可安全共享的结果。折叠、注入、错误恢复和大纲共享同版本语法树。
- 在取全文**之前**检查真实字节数。`≤512 KiB` 的正常文档优先 APG，超限普通文档按可用能力降级到有界 `syntax/v2` 视口。缺包、失效或不支持时才允许兼容旧高亮或纯文本，并报告原因。分页、≥50 MiB 或手选纯文本禁止全文解析和外部同步。回到阈值以内可恢复。大文件不能通过手选绕过保护。

### 5.4 本地符号与外部服务

- 使用 `WorkspaceSymbolIndex` 和现有 `code_editor_ape_lsp_symbols/navigate`，默认大纲按 `tier_a → apg_cst → syntax_fallback → none` 选择。递归呈现同一响应的 `symbols[].children`，仅在缺乏层级时使用扁平 `outline`。禁止再读旧大纲覆盖结果。定义、引用和轻量悬停优先可用的本地能力，按真实工作区隔离，映射 UTF-8 字节、字符列和 LSP 位置。AutoUI 的符号、导航、格式化和文档事件入口目前取进程 `current_dir()`，改由窗口传入文档所属工程根目录。结果绑定文档版本，跳转到未打开文件应等正确版本加载完成。
- 新增可发现的“启用/停用外部语言服务”命令和状态反馈，按工作区、语言、插件身份与代次隔离。本期默认每次新会话关闭。首装、已有 `process.lsp` 授权、打开工程、查看大纲、保存、改动和普通跳转均不得自行启用。显式启用后经权限和命令白名单检查，首个实际请求才启动，后续复用。所有符号、导航、格式化和文档事件入口共用同一门控。
- 启用且就绪的 LSP 只接管其支持的语义请求，保留 APG 着色。将 `auto-ape/src/lsp.rs` 中初始化及请求的阻塞读写移出 UI 线程，设置有界等待和取消，停用时可中断读帧。未就绪、缺程序、拒权、超时、崩溃、撤权或停用时继续本地服务，格式化等无本地实现的操作提示不可用。禁用后禁止自动重拉，终止并回收受管进程，丢弃旧回复。遵守 [格式化和文档事件契约](../specs/modules/ape-auto-lang-dev.md)，只读不改文、一次撤销、过期 edits 拒绝、无消费者零全文读取。

### 规范增量

| ID | 规范路径 | 现有行为 → 交付行为 | 验收 |
|---|---|---|---|
| SD-01 | `docs/specs/modules/editor-store.md` | 四后缀按环境变量分支 → 按目录选语言、手选恢复、失效与大文件优先保护 | AC-01、AC-03 |
| SD-02 | `docs/specs/modules/ape-syntax-fold-decor.md` | 视口接口计数 → 可见 APG 字形、折叠、注入、诊断与降级 | AC-02、AC-03 |
| SD-03 | `docs/specs/modules/ape-auto-lang-dev.md` | LSP 桥及静态大纲 → 本地能力优先、按需外部服务和进程回收 | AC-04、AC-05 |
| SD-04 | `docs/specs/modules/actions-dsl.md` | 静态语言选择 → 动态语言、符号、服务开关与禁用条件 | AC-01、AC-04、AC-05 |
| SD-05 | `docs/specs/modules/ape-language-packs.md`（新增） | 现无默认分发契约 → 基线清单、市场、验签、覆盖、升级、停用与回滚 | AC-01、AC-06、AC-07 |

完成时另更新设计 003 §5 和路线图 004 的实测范围、依赖与未交付项。计划登记不改变已交付规范。

## 6. 测试设计

按 §7 的未关闭项继续。T-01 已保存改造前的失败样例，在候选提交上用同一输入重放。T-09 使用 `specs/auto-edit/tests/ape_language_packs_e2e.py` 及 `fixtures/ape_languages/`，复用 `m5_document_safety.py::AppWindow`、`desktop_mcp.py` 与 038 键盘驱动。先确认窗口、程序路径和可见编辑区，再以实际打开、菜单、键盘、鼠标操作触发功能。MCP 读状态用于交叉核对，禁止用直发刷新消息或手填 `lang` 代替用户操作。

**计时规则（r2，用户于 2026-12-28 确认）。** 单个功能用例仍须在 10.000 秒内完成，计入启动、准备、子进程、等待、断言和清理。允许保留 PLAN-037 全量负载的完整性能采样和批量编排总时长超过 10 秒，须分别报告耗时、每个功能用例结果及性能指标。不得截短采样、降低原指标、漏报慢样本，或把单项功能改称批量来放行。

- 保留每轮至少 200 次有序输入、持续与突发输入、每方向至少 5 秒滚动，按 037 做校准、A/A 噪声评估、冷热分列及至少 5 对交替 A/B。性能样本总时长豁免不表示达到 037 的启动、RSS、帧延迟及滚动门槛。
- 下表及旧报告保留 r1 的实测数、原退出码和超限标记。Windows 续作时先对齐脚本的汇总退出条件，分别验证慢功能项仍失败、单项均合格但批量总时长超限时可通过计时检查、原性能指标失败仍阻断。此前失败不得仅靠改表重标为绿。

### 6.1 实窗与失败对照

| 用例 | 输入和操作 | 必须观察到的结果 | 验收 |
|---|---|---|---|
| V-01 | 逐一打包、验签、安装 §5.1 全集，再分别删除一包、改坏 APG、换错误 ABI/宿主、加入越权贡献 | 正例包、查询和目录完全对应。负例以对应原因拒收，旧代次保持可读，不能把缩小后的集合报成全绿 | AC-01、AC-06 |
| V-02 | 干净用户目录、无环境覆盖、断网、无 LSP。用文件树或 Ctrl+P 打开每种后缀和特殊文件名的样本，再测大写后缀、无后缀、未知、手选、另存、重启恢复 | 对每个样本记录文件、语言 ID、预期和实际包、来源及首屏定位截图。支持项全部命中 APG，未知为纯文本。手选与恢复准确，不启动外部服务 | AC-01、AC-07 |
| V-03 | Python 关键字、JSON 键和值、Rust 字符串分别指定可见坐标。滚出首屏再滚回、修改、撤销、切换主题。另装同语法但单一捕获颜色不同的签名测试包，再回滚 | 采集实际窗口文本区域和同一帧绘制范围，校验目标字形相对对照的颜色及回滚恢复。保留旧 v1 包制造不同颜色，APG 应胜出。故意断开 APG 绘制但保留 token 返回时该检查必须失败 | AC-02、AC-06 |
| V-04 | Auto 普通代码、`app.at`、`editor_store.at`、`status_bar.at`、`.au`、`pac.at`，以及 Markdown 内 Python/Rust 围栏。插入错误、修复、折叠、展开，反复滚动 | 有效样本无误诊，分别检查无损、错误数、增量和全新解析一致。坏样本可见错误，修复后清除，折叠隐藏行正确，围栏内外样式边界不串 | AC-01、AC-02 |
| V-05 | 512 KiB 前一字节、恰好、后一字节。50 MiB 边界及分页、只读、手选纯文本。快速改写、切页、关闭重开和热更新 | 阈值两侧符合 §5.3，超限路径在全文获取前被拦。过期帧不覆盖新文档。核对编辑目标、标签脏标、实际保存路径和撤销都指向同一文档，选区与滚动保留，关页和卸载后无活跃旧会话 | AC-03 |
| V-06 | 在与启动目录不同的工程 A/B 放同名声明，含中文、emoji、CRLF、嵌套方法和未打开目标。查看大纲、定义、引用、悬停并选择第二个同名项 | 各 SYM1 包按能力有正例，代表工程完成跨文件跳转，核对真实路径、光标和视口。无 SYM1 的包按能力降级。符号来源、作用域和层级正确，绝不跨工程误跳 | AC-04 |
| V-07 | 安装并已授予进程能力的 LSP 包。打开、改动、保存、请求符号、跳转、尝试格式化。显式启用后发请求，再重复、切工程、停用、重启 | 启用前进程创建事件为零，启用后用真实 `auto-lsp` 完成握手和一次有已知位置的符号或定义请求。记录进程路径、PID 和结果，复用同一会话。B 未启用。停用后进程退出，重启默认关闭，APG 始终绘制 | AC-04、AC-05 |
| V-08 | 缺程序、拒权、初始化或普通请求挂起、服务崩溃、撤权、过期回复及只读格式化。故障可用受控替身 | 窗口仍能输入与撤销，限时退出并回收子进程，本地大纲和跳转可用，格式化拒绝无副作用，无自动重启循环 | AC-03、AC-05 |
| V-09 | 经真实 PLUGINS 面板访问隔离的签名测试市场，安装额外后缀，更新、回滚、禁用、撤权、重启、卸载。测试目录过期、降版、坏摘要、离线及安装中断 | 打开的脏文档即时换色且无数据丢失。后续重读和重启验证旧版本或新版本完整、停用不复活、移除覆盖恢复基线。生产信任配置不变 | AC-06 |
| V-10 | 分别解压两端发布候选包，脱离源码树、工具链和缓存启动。对空白、纯文本、Python/C/Rust 工程，记录首次启动、100 KiB 以上局部编辑、滚动和卸载 | 实窗通过 V-02，V-03 代表画面、V-04 Auto 样本、V-07 真实开关、V-09 安装后重启可复现。记录启动耗时、编辑 p95、RSS、子进程及包体差异，按 037 既有预算验收 | AC-07、AC-08 |

**矩阵与证据。** Windows 原生 `av/rs × merged/split` 四格运行 core（V-02 代表语言、V-03 正例、V-05 保护、V-06 跳转、V-07 默认关闭），`av/merged` 补 full（V-02～V-09）。Windows x86_64 与 Linux aarch64 各以实际候选程序运行 V-10。允许 Linux 在 Xvfb 中渲染真实 Iced 窗口，要求存在可辨识的编辑内容和输入前后截图。禁止用存活超时、模拟服务器、单元测试、单次状态快照或计数代替实窗证据。

每行留存提交、工具链和候选程序 SHA-256、包摘要、平台、渲染模式、启动参数、操作序列、文件/文档版本、实际绘制来源与位置、截图、子进程时间线、断言及退出码。对照包与故障注入用单独配置。发行正例不设 `AUTO_APE_ROOT`、`AUTO_APE_HOST`、预填语言或测试插件目录。缺平台、缺真实程序、零样本、跳过或无法获取画面均记为未通过并列出缺口。

### 6.2 执行入口

从实施树 `auto-edit` 根执行，依赖仓同级。`ART` 为本次专用绝对目录，`PARSER` 指向本轮构建的 CLI。下列为现有入口，保存实际测试名和命中数。普通打包用于预检，签名基线走 T-02 入口并经真实宿主验签。

```sh
cargo build --locked --manifest-path ../auto-parser/Cargo.toml -p auto-parser-cli --no-default-features
"$PARSER" pack-all ../auto-parser/grammars -o "$ART/dist" --host autoedit --json
"$PARSER" verify-dist "$ART/dist" --json
"$PARSER" inspect-pkg "$ART/dist/rust.apepkg" --json
"$PARSER" parse --grammar ../auto-lang/grammars/auto-source.at --profile age-package specs/auto-edit/src/front/editor_store.at --verify-lossless --json
cargo test --manifest-path ../auto-parser/Cargo.toml -p auto-parser-cli --test plan026_wave8_ecosystem_and_injection_matrix
cargo test --manifest-path ../auto-ui/Cargo.toml -p auto-ui-runtime --lib --features ace-bridge,ape-av ape::tests -- --test-threads=1
cargo test --manifest-path ../auto-lang/Cargo.toml -p auto-ape --lib https_tls_tuf_catalog_real_handshake_and_untrusted_ca_rejection
cargo test --manifest-path ../auto-lang/Cargo.toml -p auto-ape --lib lsp_session_manager_deep_bridge_and_revoke_reap
python -B -c 'from pathlib import Path; from tools.bench.bench import check_full_read; r=check_full_read(Path("specs/auto-edit")); print(r); assert r["status"]=="green"'
python -B specs/auto-edit/tests/m7_command_palette.py --render av --topology merged --suite core
```

实施树已交付下列入口。发行矩阵、符号、文档保护、外部服务、市场及性能分别运行。签名使用隔离的测试发布者和测试密钥路径，`BIN` 指向从本次制品新解压的原生程序，`LSP` 是真实服务器。每次启动使用独立目录。

```sh
python -B tools/portable/build_language_packs.py --parser "$PARSER" --out "$ART/base" --publisher "$PUBLISHER" --sign-key "$KEY_FILE"
T=specs/auto-edit/tests
python -B "$T/ape_language_packs_e2e.py" --auto "$AUTO" --render av --topology merged --suite full --artifacts "$ART/full"
python -B "$T/ape_language_packs_e2e.py" --suite release --binary "$BIN" --manifest "$ART/base/manifest.json" --artifacts "$ART/release"
python -B "$T/ape_local_symbols_e2e.py" --binary "$BIN" --manifest "$ART/base/manifest.json" --artifacts "$ART/symbols"
python -B "$T/ape_document_guards_e2e.py" --binary "$BIN" --case auto --artifacts "$ART/auto"
python -B "$T/ape_language_perf.py" --binary "$BIN" --case python --artifacts "$ART/perf-python"
python -B "$T/ape_market_e2e.py" --prepare "$ART/market" --ape "$APE" --parser "$PARSER" --grammars ../auto-parser/grammars
python -B "$T/ape_market_e2e.py" --fixtures "$ART/market" --binary "$BIN" --out "$ART/market-run"
```

外部服务使用实施树 `docs/reports/039-lsp-verification.md` 记录的 `ape_lsp_optin_e2e.py` 命令。四格将 full 替换为 core 并逐格更换参数与目录。按 [038 回归清单](../reports/038-m7-command-palette-quick-open-report.md) 复跑 M5、M6、M7 和受影响的旧 APE 高亮、侧载、折叠与 LSP 用例。按 [037 测量入口](../../tools/bench/README.md) 校准、冻结基线、配对比较和复验。新指标同时列出绝对值与相对基线，明确区分绘制结束与窗口可见时间。

## 7. 验收标准

| ID | owner_stage | 关闭条件与证据 | 状态 |
|---|---|---|---|
| AC-01 | work | V-01、V-02、V-04 的 20 套语法和 Auto 配置覆盖无缺失，自动发现、选择和恢复一致 | Linux 23 包、43 路径已测，待 Windows |
| AC-02 | work | V-03、V-04 的屏幕颜色、语法范围、增量结果一致，绘制断开对照能使测试变红 | 实窗颜色和负对照已测，待完整 V-03 |
| AC-03 | work | V-05、V-08 的边界、过期结果、撤销、回收与文档保护全部通过 | Linux 边界和关页只读重试已测，退出保存待复验 |
| AC-04 | work | V-06、V-07 的本地符号与真实落点正确，默认无外部服务 | Linux 15 包与跨文件 4 场景功能符合，冷启动超时 |
| AC-05 | work | V-07、V-08 有真实 LSP 开关正例、故障对照、进程回收和本地恢复证据 | Linux 主链与故障有证据，超时未清 |
| AC-06 | work | V-01、V-03、V-09 的签名安装、升级、回滚、停用、卸载与重启状态一致 | Linux 签名市场已测，待补全覆盖 |
| AC-07 | work | V-10 两端干净解压实窗和 Windows 四格均通过，按清单逐项列出结果 | 缺 Windows 发行及四格 |
| AC-08 | work | V-10 性能、§6.2 回归和全文读取检查通过，SD-01～SD-05 与实测一致 | 性能和旧回归未过 |
| AC-09 | review | 独立复核冻结提交与 AC-01～AC-08，复演画面对照、真实 LSP 和市场失败恢复，阻塞项清零 | 待复审 |
| AC-10 | merge | 按依赖顺序合入后核对最终产物和关键实窗，报告、规范、归档、路线图与实际计数一致 | 待合入 |

## 8. 执行步骤

单一写者维护本 Plan。进入 work 后登记以下任务及依赖，有原生任务跟踪器时同步状态。每项记录实际提交、命令、分母、结果和证据后再勾选。T-02～T-08 各自交付对应夹具、自动化断言及针对性验证，T-09 在最终候选上联跑。

- [x] T-01 · work · 无依赖。核对 §4 工作树和所有工具版本，复现旧路由、绘制断开与已授权默认拉起风险。验证 Auto profile、端到端包尺寸与两端构建，冻结语言清单、V-01～V-10 输入和 037 基线，记录首个可区分失败样例（AC-01、AC-02、AC-05、AC-08）。
- [x] T-02 · work · 依赖 T-01。新增 `tools/portable/build_language_packs.py`、Auto 查询和独立期望清单，复用 AutoParser 打包并核对实包能力、可复现性、验签与拒收（V-01、V-04，AC-01、AC-06）。
- [x] T-03 · work · 依赖 T-02。在 AutoUI `core/ape.rs::host` 和 APE 目录接口接入 AutoEdit 专用基线、用户层及代次失效，保留测试隔离和其他宿主行为（V-01、V-02、V-09，AC-01、AC-06）。
- [x] T-04 · work · 依赖 T-03。更新 `editor_store.at::SyncByteMeta/SetManualLang`、`app.at`、`status_bar.at`、`pac.at` 文件关联及实际宿主桥接，统一路径、手选和会话恢复（V-02、V-05，AC-01、AC-03）。
- [x] T-05 · work · 依赖 T-04。在 AutoUI `core/{ape,ape_parser,render}.rs` 接通增量视口至字形绘制并同步折叠、注入和诊断，落实上限、失效与回收（V-03～V-05，AC-02、AC-03）。
- [x] T-06 · work · 依赖 T-04。修正 `RefreshOutline/LspRefreshSymbols/LspNavigate` 与实际工作区传递，接通本地树状符号和导航，补坐标、过期和跨工程测试（V-06，AC-04）。
- [x] T-07 · work · 依赖 T-06。接入服务开关，在 `ensure_editor_lsp_session` 及全部消费入口统一授权，在 UI 线程外实现可取消的有界请求，验证回收、能力降级与真实服务器（V-07、V-08，AC-04、AC-05）。
- [ ] T-08 · work · 依赖 T-02、T-03。接通 PLUGINS 市场和 `tools/portable/build_portable.py`、AutoPacs 候选打包路径，断网从干净目录验证两端实际制品（V-01、V-09、V-10，AC-06、AC-07）。
- [ ] T-09 · work · 依赖 T-05～T-08。完成 §6.2 新实窗脚本与夹具，冻结候选程序后跑 §6.1 全矩阵，重放负例，逐语言核对截图与进程证据（AC-01～AC-07）。
- [ ] T-10 · work · 依赖 T-09。跑 M5～M7、APE、全文读取和性能回归，按 SD-01～SD-05 更新规范和使用说明，记录偏差与复跑结果。全部 work 验收通过才转 `execution_done`（AC-08）。
- [ ] T-11 · review · 依赖 T-10。在同一组冻结工作树独立复审，复验 §7 关键断言，写 `docs/reviews/039-ape-autoparser-default-review.md`，缺口退回对应任务（AC-09）。
- [ ] T-12 · merge · 依赖 T-11。核对合入后的依赖与候选产物，复跑受影响项，写 `docs/reports/039-ape-autoparser-default-report.md`，回填设计和路线图、归档及核对清理范围（AC-10）。

**work 进度（2026-12-28）。** 勾选表示相应实现与针对性用例已交付到实施分支，验收以 §7 为准。T-01 在本地验证 Linux 构建并确认缺少原生 Windows 环境，Windows 组合转 T-08/T-09 继续跟踪。T-08 的 Linux 产物和 T-09/T-10 的部分实测已有记录。实施组根目录为 `../.wt/edit-039/`，报告位于该组 `auto-edit/docs/reports/039-work-verification.md`，证据根目录为 `../plan-artifacts/edit-039/work/`。当前主线只记录计划。实施变更分别在 `auto-edit:codex/plan-039`、`auto-ui:codex/edit-039-auto-ui` 和 `auto-lang:codex/edit-039-auto-lang`，尚未合入。

**Linux 上轮复验（r1 原始计时）。** 发行候选 `auto-edit-1.0.0-linux-aarch64-ca16694fd16e.zip`，解压程序 SHA-256 为 `98d7177726962917e81697c85518e73bd6e4559aa2b450aa22e7eab428b6833c`。程序编译 95.193 秒、打包 2.467 秒。下表按当时的规则分列功能和 10 秒内的计数。完整性能采样及批量总时长按 §6 的 r2 规则复核。详细命令、各阶段提交、逐例时间和早期失败见实施报告及证据根目录的 `039-evidence.html`。

| 观察项 | 断言满足 | 10 秒内 | 计时 |
|---|---:|---:|---|
| 语言路由和实际画面 | 43/43 | 39/43 | 四窗并发 38.031 秒 |
| SYM1 本地符号 | 15/15 | 14/15 | 单窗 46.761 秒 |
| 跨文件导航 | 4/4 | 3/4 | 5.901～29.090 秒 |
| 诊断、注入、手选与大小边界 | 10/10 | 0/10 | 两窗并发 65.598 秒 |
| 真实 LSP、重启、工程隔离、故障 | 11/11 | 10/11 | 真实主链 10.894 秒、重启 4.197 秒，其余 9 项合计 50.851 秒 |
| 市场与会话恢复 | 1/1 | 0/1 | 18 个画面、三次启动，外层 33.563 秒 |
| C 文件 200 键、滚动、保存、关页 | 1/1 | 0/1 | 29.656 秒，输入到宿主绘制 p95 为 21.158 ms |

### 8.1 Windows 续作清单

**取回同一组代码。** Windows x86_64 使用交互式桌面，在同级的 `D:\autostack\.wt\edit-039\` 下恢复工作树。各仓库先在主检出执行 `git fetch origin`。未建工作树时从表中远端分支创建同名跟踪分支，已存在时先核对路径、分支和本地修改，保留已有工作。只读依赖按表中提交以 detached HEAD 检出。不要把 Linux 候选、构建缓存、用户目录或临时签名密钥复制到 Windows。

| 仓库 | 远端实现分支或只读提交 | 交接核验 |
|---|---|---|
| [auto-edit](https://github.com/auto-stack/auto-edit/tree/codex/plan-039) | `origin/codex/plan-039` | 基于含本计划的 main。应用树 `git rev-parse HEAD:specs/auto-edit` 应为 `ba39ea07549660960b1319fe5c70a8d8fb9d47ca`，构建树 `HEAD:tools/portable` 为 `349f247272134c0d86fb7b7dec93d2e12acf4435` |
| [auto-ui](https://github.com/auto-stack/auto-ui/tree/codex/edit-039-auto-ui) | `origin/codex/edit-039-auto-ui` | `c4b63f06194cfaa2ec232b568c9a25d70b3eb3c1`，基线 `6381012d` |
| [auto-lang](https://github.com/auto-stack/auto-lang/tree/codex/edit-039-auto-lang) | `origin/codex/edit-039-auto-lang` | `f545bfd2258027224484aff426a43343c09680b5`，基线 `e1ca7be3e8` |
| auto-parser | `d167ed8917f17a4be2f564573f60f3f341b82021` | 语法、打包与 CLI |
| auto-pacs | `05344ff4f0f6ac457a30b55d415155f1729747e3` | 候选归档 |
| auto-web | `f5ea2536d59ec9147fb449eab28cabcbab81c5ae` | Web 依赖 |
| auto-down | `ec81459e1beb996235032d3f077124276cb858ab` | 编辑器依赖 |
| auto-man | `599270eb59ebb91496cabc829ef39daa451a41d1` | Auto 工具入口 |

例如在已有 AutoEdit 主检出且尚无本地工作分支时，使用下列 PowerShell 命令。其他两仓将仓名与分支替换为表中对应值。

```powershell
git -C D:\autostack\auto-edit fetch origin
git -C D:\autostack\auto-edit worktree add --track -b codex/plan-039 D:\autostack\.wt\edit-039\auto-edit origin/codex/plan-039
git -C D:\autostack\.wt\edit-039\auto-edit rev-parse HEAD HEAD:specs/auto-edit HEAD:tools/portable
```

**继续顺序。** 先读实施分支上的[工作记录](https://github.com/auto-stack/auto-edit/blob/codex/plan-039/docs/reports/039-work-verification.md)、[性能](https://github.com/auto-stack/auto-edit/blob/codex/plan-039/docs/reports/039-performance.md)、[旧回归](https://github.com/auto-stack/auto-edit/blob/codex/plan-039/docs/reports/039-legacy-regression.md)及[导航与 LSP](https://github.com/auto-stack/auto-edit/blob/codex/plan-039/docs/reports/039-lsp-verification.md)。上轮哈希标识当时的输入。rebase 后按新基线重新构建和验证，不把上轮记录转记为新提交通过。

1. **T-08，AC-06/07。** 先核对 Win32 测试用户的应用数据目录隔离和发布包路径。在 Windows 准备 Auto、AutoParser、AutoUI、APE、真实 auto-lsp 和 AutoPacs。按实施树 `tools/portable/README.md` 生成本地候选及 ZIP，干净解压后核对自检、清单和离线启动。受检 AV 合并版是 Linux 已跑路径，生成 Rust 路径此前编译报错，须单独解决，不能用 AV 代替。
2. **T-09，AC-01～07。** `specs/auto-edit/tests/ape_windows_native.py` 仅为未接入的 Win32 辅助草稿，Linux 只解析过 Python 语法。先接入进程跟踪、前台截图、输入和回收，实际核验应用数据目录。将依赖 X11、strace 或 POSIX 权限的用例适配为等价实窗操作。跑 §6.1 的 Windows 四格、AV 合并 full 和候选 V-10，逐项记录 PID、路径、版本、像素与耗时。补 V-03 主题切换、竞争的旧 v1 包、保留 token 同时断开 APG 绘制的负对照，及 V-05/V-08 受影响分支。
3. **T-10，AC-08。** 处理冷启动与首存热点，落实 §6 计时规则并完成 037 预校准和配对。复跑 M5 V-10b 退出保存、M6 缺失的输入与诊断探针、剪贴板和日常编辑、M7 命令面板回调传参及大目录指令预算、旧 APE 全套受影响用例和全文读取检查。改动共享代码后回测 Linux 对应场景。
4. **T-11、T-12。** 仅在 AC-01～08 均有证据且通过时冻结三仓、复审，再按依赖顺序合入。当前无复审结论、未合并、未发布。

**性能定位线索。** 交接前 Linux dev 冷启动诊断在约 53 秒按用户要求停止，暖启动未执行。日志报告 HIR 验证 7931 ms，lazy 启动编译 19132 ms，就绪 26.517 秒，首次保存的 ActSave 编译 8601 ms，进程采样约 1723 MiB。一次写入暂存与 CAS 临时项各为 5203933 B，合计超过 8388608 B 的批次上限。优先检查 lazy.rs 的 save_bundle 写入分批、应用解包临时路径与缓存键的关系，保留校验和冷启动对照。上述为诊断线索，性能问题尚未修复。日志在 Spark 本地 `plan-artifacts/edit-039/work/continue/perf/cold.log`，未上载。

## 9. 复审记录

| 日期 | stage | 基线 | outcome | next | 范围 |
|---|---|---|---|---|---|
| 2026-12-28 | new | PLAN-039 r1，§4 所列提交和 §1～§8 | pass | work / T-01 | 完成立项与基线核对。仅预检旧版 Linux 实窗，新实现及其验收均待执行 |
| 2026-12-28 | work | AutoEdit 93e1e1d，AutoUI c4b63f06，AutoLang 9667ce9fed | partial | work / T-08～T-10 | Linux 已运行签名包、实窗、真实外部服务与市场用例。缺原生 Windows、性能配对、完整负例和部分回归，未进入复审 |
| 2026-12-28 | work | r2，三仓与只读提交见 §8.1 | Windows 交接 | T-08～T-10 | 用户确认完整性能采样和批量编排允许超 10 秒，单功能用例仍限 10 秒。本轮仅 dev 工具准备 58.982 秒、桌面准备 32.96 秒、冷启动诊断中止及 Win32 辅助脚本语法解析 0.001749 秒。无新实窗验收结论，未进入复审 |

**旧版实窗对照。** Linux aarch64，AutoEdit v0.5.1，解压后可执行文件 SHA-256 `ff5a94ee922ac8de2b6d40084116bec6bbc8144f97321f883a0d1c8ef218676c`。隔离用户目录，Xvfb 下真实 Iced 窗口 1280×800，未设置 `AUTO_APE_ROOT` 或 `AUTO_APE_HOST`。用 `AUTO_BENCH=1` 和 `AUTO_OPEN_PATH` 打开含 `def add_one` 的 `sample.py`，根状态 `store.active_key=tab-3`、`store.lang_active=auto`、`0 plugins (0 panels)`。截图中关键字、注释和字符串同色。点击第 2 行输入 `x` 后可见正文改变，但星号出现在 `main.at`，Ctrl+Z 后字符消失，磁盘内容未变。单独去掉启动参数点击文件树时只看到行聚焦，根状态路径未改变。V-02/V-05 须核对实际路径和文档归属。旧制品未提供 `autoui_ape_state`，不能据此判定新实现来源。临时记录在 `plan-artifacts/edit-039/v051-probe.1CNPVE/{edit,focus}/`，不计入候选验收。

建案只读预检使用本机已有 `auto-parser 0.1.0`（SHA-256 `c166f4bf671c45cd69674ce19c124120508516d48fe3a5ad5fb62a6c5e40e0fb`）及 `auto-source.at`（SHA-256 `f5d5b424d6fb98207410b9eab2d0864fd2b5ab8d7f977f0bfdef66fa1a55a988`）。按 §6.2 的 parse 命令切换输入、profile 和 overlay。六次均无损，`editor_store.at` 在 `aac + auto-file-mode` 下报 20,697 个错误，`age-package` 下为 0。`app.at` 与 `status_bar.at` 在 `age-package` 下均为 0。`pac.at` 在 `aac + auto-file-mode` 下报 12 个错误，`config-document + auto-config` 下为 0。现有 `check_full_read` 为 green。以上只供 T-01 重验，未计入任何 AC。

## 10. 待澄清事项

无待用户裁决的产品问题。未关闭的执行项见 §7～§9。Linux 采用独立的受检 AV 合并构建，原生成 Rust 入口保留用于排查。Windows x86_64 的原生制品及四格、完整 037 配对基准和失败回归须在切换到 `execution_done` 前补齐。测试签名只用于本地候选。
