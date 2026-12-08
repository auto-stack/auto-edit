# 005 · AutoEdit × ACE/A2R（`auto run -r rs`）启动路线架构与分期设计

> **日期**：2026-12-08 · **状态**：设计基线（Step 2 规划）
> **前置基线**：`auto run -r av`（ACE/AV 字节码虚拟机路径）已在 `PLAN-033` 完成全链路打通与 E2E 闭环（`auto-lang@{bd56a33d95,63aa44b808,d05b883f5a}`、`auto-ui@{bdcabbf3,5598b823}`）。
> **关联仓库**：`auto-man` · `auto-ui` · `auto-lang` · `auto-edit`

---

## 1. 背景与目标

`auto-edit` 当前通过 `auto run -r av` 在 **ACE/AV（Aura/Auto Virtual Machine）** 引擎上运行全套桌面 UI 与后端逻辑，但受限于 AV 解释执行开销与冷启动包编译时间（Release 下约 24–28s，Debug 下约 60s+），长期仍需原生编译的 **ACE/A2R（Auto-to-Rust 原生 Guest 动态库）** 路线。

然而，直接复用现有 `auto run -r rust` 存在根本歧义：
- `auto run -r rust` 目前路由到旧版 `RustGenerator`（`auto-ui-tools/src/tool_ops.rs:382` -> `rust_ui::run_rust_ui_with_request`），无法区分“旧版 A2R”与“新版 ACE/A2R”。
- `auto run -r iced` 路由到 `iced_a2r.rs`，但当前显式拒绝多单元工程（`ace.iced/multi-unit-unsupported`，`iced_a2r.rs:59-80`），不适用于 `auto-edit` 这类 11 个 `.at` 文件、含 `store` 与 `src/back` 的多文件工程。

因此，本设计确立如下 CLI 演进契约与跨仓架构路线，使 `auto-edit` 能够通过 **`auto run -r rs`** 跑在 **新版 ACE/A2R** 上。

---

## 2. CLI 渲染器契约与生命周期（`-r rs` vs `-r rust`）

参照 **`-r av`（新版 ACE/AV）与 `-r vm`（旧版 Aura VM）** 的双轨隔离与退役模式，明确如下 CLI 契约：

| CLI 参数 | 对应引擎 | 用途与语义 | 生命周期状态 |
|---|---|---|---|
| `auto run -r av` | **ACE/AV** (`AUTO_UI_ENGINE=ace`) | 新版受检 AV 字节码路径，支持 merged / `--no-merge` split | **现役主力**（保留） |
| `auto run -r vm` | 旧版 Aura VM | 旧版桌面 VM（Windows 上已退役并具名拒绝 `ace.ui/vm-retired`） | **待删除**（旧版引擎退役后移除） |
| **`auto run -r rs`** | **ACE/A2R** (`AUTO_UI_ENGINE=a2r`) | **新增**：新版 ACE/A2R 原生编译 Guest 路径，支持 merged / `--no-merge` split | **目标原生主力**（保留） |
| `auto run -r rust` | 旧版 A2R (`RustGenerator`) | 保留旧版代码生成 A2R 路径，避免破坏遗留单测与迁移期工程 | **待删除**（旧版引擎退役后移除） |
| `-r vue` / `-r tauri` / `-r jet` / `-r ark` / `-r vscode` | Web / 移动端 / 扩展目标 | 非桌面原生引擎的构建与运行目标 | **保留** |

### 2.1 约束规则

1. **CLI-only 覆盖**：与 `-r av` 一致，`"rs"` **只作为 `auto run -r rs` 的运行期 `--render` 覆盖参数**，禁止写入工程 `pac.at` 的 `render` 字段（`auto-man-runtime/src/automan.rs` 显式拒绝 `"av"`，同理拒绝 `"rs"`）。
2. **禁止静默回落**：当用户传入 `-r rs` 时，若目标工程触发不支持的 ACE/A2R 边界或构建错误，必须具名报错并终止，**绝不静默回落到旧版 `-r rust` 或 `-r vm`**。
3. **退役清理**：待 ACE/A2R 在主力工程（含 `auto-edit`）达到功能与 E2E 对等后，从 `auto-man` 中彻底删除 `-r vm` 和 `-r rust`，仅保留 `-r av` 与 `-r rs`（及 Web/移动端目标）。

---

## 3. 现状实勘与 4 大架构阻塞

对 `auto-edit`（`specs/auto-edit/src/front/app.at`，11 个 `.at` 文件 / ~6,441 LOC）直接强制注入 `AUTO_UI_ENGINE=a2r` 运行 `auto-ui-tool.exe --internal-vm-exec-ace` 时，已定位到以下 4 个阻断点：

### 阻塞 1：CLI 与 ToolSession 路由缺失（`auto-man` + `auto-ui-tools`）
- **现状**：`auto run -r rust` 走 `auto-ui-tools/src/tool_ops.rs:382` 的旧 `rust_ui`；`auto-man` 无 `RS_RUN_RENDER` 与 `ToolSession::Rs`。
- **实测表现**：`-r rust` 启动旧版 A2R 生成器；无正式入口触发多文件包模式的 ACE/A2R。

### 阻塞 2：`ace-a2x-rust` 缺少 `auto.http.{get,post}-json.v1`
- **现状**：直接执行 `AUTO_UI_ENGINE=a2r` 进入 `A2rGuestEngine::load_package`（`ace_node_desktop.rs:4356`）-> `ace-a2x-rust`，在降阶阶段立即失败：
  ```text
  A2xReject { code: "a2x.unsupported-expr", detail: "intrinsic 'auto.http.get-json.v1' is outside the compute surface" }
  ```
- **影响面**：`auto-edit/specs/auto-edit/src/back/api.at` 声明了 16 个 `#[api]` 后端接口，前端 `editor_store.at` 全部通过 `auto.http.get-json.v1` / `post-json.v1` 调用（merged 走进程内直调，split 走 loopback HTTP）。

### 阻塞 3：`ace-a2x-rust` 仅降阶了 3/60 个 `auto.widget.*` 宿主原语
- **现状**：`D:\autostack\auto-lang\experimental\ace\crates\a2x-rust\src\lower.rs:2985-3039` 中的 `lower_widget_host_call` 仅实现了 3 个原语（`auto.widget.storage.get.v1`、`auto.widget.storage.set.v1`、`auto.widget.time.now-sec.v1`），其余全部返回 `widget host intrinsic ... is outside the A2R runtime surface`。
- **影响面**：`widget_host_ops.rs` 已注册约 60 个 `auto.widget.*` 原语，`auto-edit` 重度依赖其中核心原语族：
  - `code_editor_*` 基础编辑/光标/选区/换行/折叠/只读原语；
  - 20 个 `code_editor_ape_*` 扩展原语（语法高亮、大纲、APE Diff 目录/比对、Typed Editor Tab）；
  - `console_*`、`clipboard_*`、`diff.snapshots`、`scroll_*`、`dialog_*`；
  - `file.*`、`fs.*`、`env.get`、`process.exit` 等平台/IO 原语。

### 阻塞 4：`A2rGuestEngine` 宿主服务授权桩未接线
- **现状**：`D:\autostack\auto-ui\crates\auto-ui-runtime\src\ui\ace_a2r_guest.rs:499-512` 中 `grant_host_services`、`host_grant_file_read` 均直接返回 `Err("...not wired for the A2R arm yet")`，`poll_host` 为空实现。
- **影响面**：即使代码成功编译为 A2R cdylib，运行时也无法向宿主请求文件读授权、目录/APE 能力或轮询异步宿主任务。

---

## 4. 跨仓技术方案设计

### 4.1 `auto-man` & `auto-ui-tools`：`-r rs` 路由与会话管理
1. **`auto-man/crates/auto-man-runtime/src/automan.rs`**：
   - 新增 `pub const RS_RUN_RENDER: &str = "rs";` 与 `is_rs_render(render: &str) -> bool`。
   - 在 `pac.at` 校验中同步拒绝 `"rs"`（与 `"av"` 相同）。
2. **`auto-man/crates/auto/src/cmd_run.rs`**：
   - 镜像 `av_run` 分支，新增 `rs_run` 校验与拓扑处理：
     - 拒绝不支持的 `-q/--render-queue`；
     - 规范化 `render` 为 `"rs"`；
     - 支持默认 `merged` 与 `--no-merge`（`split`），记录并传递拓扑信息。
3. **`auto-man/crates/auto/src/tool_ui_ops.rs`**：
   - 扩展 `enum ToolSession { Legacy, Av(String), Rs(String) }`。
   - 当会话为 `ToolSession::Rs(topology)` 时，向 `auto-ui-tool` 子进程注入 `AUTO_UI_ENGINE=a2r` 与 `AUTO_UI_BACK_TOPOLOGY=<topology>`，确保进程切换时（如先 `av` 后 `rs`）自动重建工具子进程而不混用会话。
4. **`auto-ui/crates/auto-ui-tools/src/tool_ops.rs`**：
   - 新增 `rs_requested(request)` 与 `run_rs(request, args)`（镜像 `av_requested` / `run_av`），检查 `ace-a2r` 特性门控并拉起 A2R 桌面通道，绝不落入 `rust_ui`（`-r rust`）。

### 4.2 `ace-a2x-rust`：HTTP 与 Widget Host C-ABI 扩展
1. **统一 Host Dispatch ABI**：
   - 在 `ace-a2x-rust` 编译生成的 guest cdylib 初始化契约中，扩展 Host VTable（或统一 `a2x_host_call(op_id, args_ptr, args_len, out_buf)` 调度入口），支持传出/传入 `Str`、`I32`、`Bool`、`Dyn`/`JSON` 值。
2. **HTTP 原语降阶**：
   - 在 `ace-a2x-rust/src/lower.rs` 支持 `auto.http.get-json.v1` 与 `auto.http.post-json.v1` 降阶到 `a2x_host_http_get_json` / `a2x_host_http_post_json`。
   - 宿主侧根据 `AUTO_UI_BACK_TOPOLOGY` 路由到进程内 `#[api]` 后端处理器（`merged`）或 loopback HTTP 客户端（`split`）。
3. **Widget & Platform 原语降阶**：
   - 将 `lower_widget_host_call` 从硬编码 3 项扩展为基于静态签名表的完整映射，覆盖 `widget_host_ops.rs` 中的 `code_editor_*`、`code_editor_ape_*`、`console_*`、`clipboard_*`、`diff.*`、`scroll_*`、`dialog_*` 与 `fs.*`/`file.*`/`env.get`/`process.exit`。

### 4.3 `auto-ui-runtime`：`A2rGuestEngine` 宿主能力闭环
1. 在 `ace_a2r_guest.rs` 中实装 `grant_host_services`、`host_grant_file_read` 与 `poll_host`，对齐 `ace_node_desktop.rs` 中 AV 臂的 capability token 与文件访问白名单模型。
2. 保证 `autoui_snapshot`、`autoui_state`、`autoui_action`、`autoui_fixture` 四大 MCP 工具在 A2R 模式下输出结构与 AV 臂一致，确保现有 Python E2E 测试无需重写断言逻辑即可切换 `AUTO_RENDER=rs` 复用。

---

## 5. 分期实施路线图（W1–W4）

| 期数 | 计划代号 | 范围与核心交付物 | 出口门禁 |
|---|---|---|---|
| **Wave 1** | `PLAN-RS-1` | `auto-man` + `auto-ui-tools` 接入 `-r rs`、`ToolSession::Rs` 与 `AUTO_UI_ENGINE=a2r` 门控；`-r rust` 保持旧版 A2R 不变 | 最小单文件/简单多文件 widget 在 `auto run -r rs` 下起窗并响应点击事件；`-r rust` 原有行为无回归 |
| **Wave 2** | `PLAN-RS-2` | `ace-a2x-rust` 支持 `auto.http.{get,post}-json.v1` 与 `fs.*`/`file.*`/`env.get`/`process.exit`；`ace_a2r_guest.rs` 打通 `grant_host_services` / `host_grant_file_read` / `poll_host` | 带 `src/back/api.at` 的双端应用可在 `auto run -r rs`（merged & `--no-merge`）下完成前后端交互 |
| **Wave 3** | `PLAN-RS-3` | `ace-a2x-rust/src/lower.rs` 补齐全部 60 个 `auto.widget.*` 原语（含 `code_editor_*`、20 个 `code_editor_ape_*`、`console_*`、`clipboard_*`、`diff.snapshots`） | `auto run -r rs` 可完整编译并启动 `auto-edit`，状态栏、Console、编辑器、APE 插件均正常工作 |
| **Wave 4** | `PLAN-RS-4` | 在 `auto-edit` 上以 `AUTO_RENDER=rs` 跑通全套 E2E（`ape_diff_e2e.py`、`ape_editor_tab_e2e.py`、`smoke_t234_diff.py`、merged & split），对比 `-r av` 冷启动与帧率，并从 `auto-man` **删除 `-r vm` 与 `-r rust`** | 全套 E2E 在 `-r rs` 全绿；`auto-man` 仅保留 `-r av` / `-r rs`（及 web/mobile 目标） |

---

## 6. 风险、回退与非目标

| 风险点 | 缓解与回退策略 |
|---|---|
| `auto-edit` `editor_store.at`（3,672 行）包含动态 `Dyn`/JSON 结构，A2R 静态类型降阶可能触发部分 `A2xReject` | 按 Wave 3 逐模块开启 `A2xReject` 诊断清单，复用 `Value::Dyn` 运行时箱式表示，不破坏静态快路 |
| 过渡期内用户/脚本误混用 `-r rs` 与 `-r rust` | CLI 显式打印会话引擎横幅（`RS session (AUTO_UI_ENGINE=a2r)` vs Legacy Rust），且禁止两者静默互落 |
| **非目标（Non-Goals）** | 本设计不改动 `-r vue` 生成链路；不扩展 `-r iced` 去支持多单元工程（多单元统一走 `-r rs`）；不在 Wave 1–3 完成前删除 `-r rust` |
