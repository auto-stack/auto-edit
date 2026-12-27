# 动作三源绑定（modules/actions-dsl）

> 来源：README Concepts（Plan 418/423/451）+ app.at actions 块。

## actions {} 声明块（Plan 451 DSL 化）

动作注册表（14 个 action）+ menubar/toolbar 结构以 `widget App` 内的
`actions {}` 声明块表达（原项目根 auto-edit.at 外挂配置退役；外挂文件
形态仍兼容——DSL 优先）。vm 渲染器经 `action_config()` 消费三源：

1. **键盘回退层**（DSL onkeydown 之下）；
2. **menubar{}/toolbar{} 占位的配置合成渲染**；
3. **MCP 自动化同源派发**。

## 契约要点

- `handler: .ActXxx` 在**解析期校验**命中本 widget 的 `on{}` 事件。
- `enabled_if`/`checked_if` 为条件表达式字符串，对**合并根 state** 求值
  （`.tab_count` 等，无前缀）。
- 热重载：改 app.at 后经 MCP `action_config_reload` 工具（或渲染器
  mtime 轮询）重读源文件重新提取 + generation bump → 视图重建
  （实测 50/0 全绿，T10 测试锚此路径）。
- OS 用户键位层（`%APPDATA%/auto/keymaps/auto-edit.at`）保持外部文件
  ——用户偏好覆盖而非 app 代码；app id 由 pac.at 的 `name`（经
  `auto run` 注入 `AUTO_APP_ID`）提供。

## 声明式 menubar 组件族（Plan 630，与 actions DSL 并存）

菜单可改用声明式 `menubar{}` 组件族（不依赖 actions DSL 合成）：VM 端
lowering 到公共 Popover 原语（BottomStart + MENUBAR_OPEN 开合注册表），
Vue 端直出 shadcn Menubar 树。item 支持 `title/icon/shortcut`、
`checked`/`enabled` 表达式（实时求值）与 `onclick`；`menubar-separator`
横向通栏。**空标签 `menubar {}` 保持 actions DSL 合成语义**（向后兼容），
actions 块仍负责快捷键三源绑定。

## 多页切换、另存为与条件异步 FileDialog（PLAN-034 / M5，SD-04）

- **动作扩展**：`actions {}` 新增 `file.save-as` → `.ActSaveAs`（`enabled_if: ".store.tab_count > 0"`）；`ActSwitchTab`（`Ctrl+D`）改为按标签数循环（取代旧双页切换）。
- **异步文件选择器**：`ActOpen`、`DiffOpen`（A/B 双实例）与无路径保存/另存为统一接入官方 `FileDialog`（`singleFile` / `saveFile`），处理 `accepted` / `cancelled` / `error` 与冻结文档身份 `(key, doc_id, gen)`；取消比较 B 不改动原 Diff 视图，取消保存不改动原路径/脏态并中止对应关闭或退出队列。
- **条件挂载约束**：三个 `FileDialog` 实例必须分别由 `if .store.file_dialog_open`、`if .store.diff_b_dialog_open`、`if .store.save_dialog_open` 包裹，防止关闭态 `FileDialog` 的 50 ms 子定时器常驻空转并抢占根 800 ms `App.Tick`。

## 查找导航、跳转与 Escape 消费顺序（PLAN-035 / M6，SD-02）

- **新增动作与快捷键**：`edit.find-prev` → `.FindPrev`（`Shift+F3`）、`edit.goto-line` → `.GotoOpen`（`Ctrl+G`）、`edit.escape` → `.ActEscape`（`Escape`）。`diff.close` 移出独立 `Escape` 快捷键，统一交由 `.ActEscape` 消费。
- **Escape 优先级**：模态确认/覆盖层 > 跳转栏（`goto_open`）> 查找栏（`find_open`）> Diff 视图（`diff_open`）。编辑器在非 Vi 透传态且无活跃 IME `preedit` 时放行 `Escape` 冒泡至应用层；`Escape` 不加入 `is_global_shortcut_when_captured`。
- **按键归一与焦点**：`auto-ui` `ace_actions::normalize_shortcut` 保留 `Shift+` 前缀（区分 `F3`/`Shift+F3`、`F7`/`Shift+F7`、`Ctrl+F`/`Ctrl+Shift+F`）；`devtools.rs::component_shortcut_key` 与 `is_global_shortcut_when_captured` 覆盖 `F1`–`F12`、`Shift+F3`/`F7`、`Ctrl+Shift+F`、`Ctrl+G`/`O`/`S` 等全局快捷键。查询框 `onenter` 触发 `.FindNext`，正文 Enter 仍负责换行；IME 组合输入确认先交给输入法。

## 标签上下文菜单、右键实参与跨帧事件身份（PLAN-036 / M6，SD-02）

- **新增动作与快捷键**：`file.close-tab` → `.ActCloseActive`（`Ctrl+W`，
  `enabled_if: ".store.tab_count > 0"`）、`view.tab-next` → `.TabNext`
  （`Ctrl+Tab`）、`view.tab-prev` → `.TabPrev`（`Ctrl+Shift+Tab`）、
  `view.reopen-closed` → `.ReopenLastClosed`（`Ctrl+Shift+T`）、
  `tab.close-others` → `.CloseOthersActive`；`file.save-as` 补 `Ctrl+Shift+S`。
  菜单项与 `actions` 声明共用同一处理器，用户键位覆盖照旧生效。
- **右键事件实参**：受检 `oncontextmenu` 事件向处理器传指针坐标 `(x, y)`
  （如 `.EditorCtx(x, y)`，无捕获实参）。处理器声明了捕获自视图作用域的实参
  （标签的 `.TabCtxMenu(i)`）时，事件携带作者实参，与其 `onclick` 一致——
  此前坐标覆盖了标签序号，标签右键菜单无法定位到目标。
- **跨帧事件身份**：无 queued-control 的受检事件（编辑器 `oninput`/`oncursor`、
  右键）入队时记录 `(node, instance, message, source)`。帧已推进时按该身份在
  新帧中重新定位，且要求唯一；找不到即计为 stale 丢弃。不再用旧索引在新帧中
  取事件（旧索引可能指向另一个处理器）。
- **测试通道**：`AUTOUI_TEST_FIXTURES=1` 下
  `autoui_bridge_pointer op=context_menu_target&target=<动作序号>` 对指定的
  参数化 `oncontextmenu` 动作投递一次右键事件。

## 命令面板与快速打开动作、全局快捷键与 Escape 优先级（PLAN-038 / M7，SD-01）

- **新增动作与快捷键**：`view.command-palette` → `.PaletteOpenCommands`（`Ctrl+Shift+P`）、`file.quick-open` → `.PaletteOpenFiles`（`Ctrl+P`）。菜单栏“视图 → 命令面板…”与“文件 → 快速打开…”复用同一 `.PaletteOpenCommands` / `.PaletteOpenFiles` 处理器。
- **全局放行**：`auto-ui` `devtools.rs::is_global_shortcut_when_captured` 补充 `"Ctrl+Shift+P"`（与已有 `"Ctrl+P"` 并列），编辑器持有键盘焦点时仍直达命令面板与快速打开。
- **Escape 优先级**：模态确认 / `FileDialog` > `palette_open`（命令面板/快速打开）> `goto_open` > `find_open` > `diff_open`。
- **MCP 模态键路由**：`TickWrap::drain_mcp` 支持 `__focused_button_key`、`__activate_focused_control`、`__modal_escape` 并把 `.key_*` 事件按活跃模态或作用域输入键（`Enter`/`ArrowUp`/`ArrowDown` 等）分发至 `CommandPalette` 内部 `input`。

## 当前文件符号与导航历史动作、全局放行（PLAN-039 / M7，SD-01）

- **新增动作与快捷键**：`edit.goto-symbol` → `.PaletteOpenSymbols`（`Ctrl+Shift+O`）、`nav.back` → `.NavBack`（`Alt+ArrowLeft`）、`nav.forward` → `.NavForward`（`Alt+ArrowRight`）。菜单栏与 `actions {}` 声明同源，用户键位覆盖照旧生效。
- **全局放行**：`auto-ui` `devtools.rs::is_global_shortcut_when_captured` 补充 `"Ctrl+Shift+O"`（`"Alt+ArrowLeft"` / `"Alt+ArrowRight"` 既有在册），编辑器持有键盘焦点时直达当前文件符号跳转与历史前进/后退。

## 行编辑与代码结构动作、标点快捷键归一与冒泡（PLAN-040 / M7，SD-01）

- **新增动作与快捷键**：在 `actions {}`、菜单栏「编辑」「视图」及命令面板同源注册 9 项动作：`edit.toggle-comment` → `.ActToggleComment`（`Ctrl+/`，`enabled_if: ".store.can_comment_active"`）、`edit.indent-lines` → `.ActIndentLines`（`Ctrl+]`）、`edit.outdent-lines` → `.ActOutdentLines`（`Ctrl+[`）、`edit.move-lines-up` → `.ActMoveLinesUp`（`Alt+ArrowUp`）、`edit.move-lines-down` → `.ActMoveLinesDown`（`Alt+ArrowDown`）、`edit.duplicate-lines-down` → `.ActDuplicateLinesDown`（`Alt+Shift+ArrowDown`）、`edit.goto-bracket` → `.ActGotoBracket`（`Ctrl+Shift+\`）、`view.fold-at-cursor` → `.ActFoldAtCursor`（`Ctrl+Shift+[`）、`view.unfold-at-cursor` → `.ActUnfoldAtCursor`（`Ctrl+Shift+]`）。保留既有 `view.fold`（`ActFold` /「折叠切换」）。
- **标点 `Shift+` 归一、反斜杠反转义与 `Alt+Arrow*` 冒泡**：
  - `auto-ui` `devtools.rs::component_shortcut_key` 补充 `'['|'{' → '['`、`']'|'}' → ']'`、`'\\'|'|' → '\\'`、`'/' → '/'` 并在 `'['|'{'|']'|'}'|'\\'|'|'` 按下 Shift 时保留 `"Shift+"` 前缀；`is_global_shortcut_when_captured` 增补上述全部 9 组快捷键。
  - `auto-ui` `ace_actions.rs` 在 `group_end()`、`fields()` 与 `parse()` 中跳过字符串内转义字符，并把 quoted 字符串中的 `\\`/`\"` 反转义为 `\`/`"`，确保 `shortcut: "Ctrl+Shift+\\"` 与 `component_shortcut_key` 产出一致。
  - `auto-ui` `code_editor/core/mod.rs::handle_key_inner` 在 `motion` 分支前冒泡 `Alt+Arrow{Up,Down,Left,Right}`（无 `Ctrl`/`Logo`），避免抢移光标。

## 共享文档与独立视图动作、双视图挂载与队列派发（PLAN-041 / M7，SD-01）

- **新增动作与快捷键**：在 `actions {}`、菜单栏「视图」及命令面板同源注册 3 项动作：`view.open-shared-view` → `.ActOpenSharedView`（`Ctrl+\`，`enabled_if: ".store.tab_count > 0"`）、`view.focus-shared-view` → `.ActToggleSharedFocus`（`F6`，`enabled_if: ".store.shared_view_open"`）、`view.close-shared-view` → `.ActCloseSharedView`（`enabled_if: ".store.shared_view_open"`）。`app.at` 在无共享视图时保持原有单视图渲染树；开启时以并排 `row` 挂载主/副 `code_editor`，副视图携带 `oninput: .SharedSrcChanged(.store.shared_view_id)` 与 `oncursor: .SharedCursorMoved(.store.shared_view_id)`。
- **命令面板队列派发（MIR 预算控制）**：`PaletteDispatchCommand` 将 `view.open-shared-view`、`view.focus-shared-view`、`view.close-shared-view` 经 `.nav_queued_action = "view:open_shared" | "view:focus_shared" | "view:close_shared"` 入队，并将 `file.close-tab` / `tab.close-others` 移至 `"cmd:close_active"` / `"cmd:close_others"`，统一由 `NavPendingTick` 消费，防止 `PaletteInvoke` 超出 `65536` MIR table entries 预算。`PaletteBuildCommands` 中提前提升 `let can_shared bool = .shared_view_open` 供列表字面量引用 `!can_shared`。

## 多光标与矩形选区动作、全局放行与 Escape 层叠（PLAN-042 / M7，SD-01）

- **新增动作与快捷键**：在 `actions {}`、菜单栏「编辑」及命令面板同源注册 9 项动作：`edit.mc-add-next` → `.ActMcAddNext`（`Alt+J`）、`edit.mc-select-all` → `.ActMcSelectAll`（`Ctrl+Shift+L`）、`edit.mc-add-above` → `.ActMcAddAbove`（`Ctrl+Alt+ArrowUp`）、`edit.mc-add-below` → `.ActMcAddBelow`（`Ctrl+Alt+ArrowDown`）、`edit.mc-col-up`/`down`/`left`/`right` → `.ActMcColUp`/`Down`/`Left`/`Right`（`Ctrl+Alt+Shift+Arrow*`）、`edit.mc-exit` → `.ActMcExit`（`enabled_if: ".store.cursor_count > 1"`）。既有 `view.switch-tab`（`Ctrl+D`）切页行为保持不变。
- **全局放行与输入冒泡**：`auto-ui` `devtools.rs::is_global_shortcut_when_captured` 补充 `"Alt+J"`、`"Ctrl+Shift+L"`、`"Ctrl+Alt+ArrowUp"`、`"Ctrl+Alt+ArrowDown"`、`"Ctrl+Alt+Shift+ArrowUp"`、`"Ctrl+Alt+Shift+ArrowDown"`、`"Ctrl+Alt+Shift+ArrowLeft"`、`"Ctrl+Alt+Shift+ArrowRight"`；`code_editor/core/mod.rs` 在 `motion` 前冒泡 `Ctrl+Alt+Arrow*`，确保编辑器聚焦时快捷键直达应用层。
- **Escape 优先级**：模态确认 / `FileDialog` > 命令面板（`palette_open`）> 跳转栏（`goto_open`）> 查找栏（`find_open`）> Diff 视图（`diff_open`）> 多光标（`.cursor_count > 1` 调 `store.McOp("exit")` 保留主光标）。
- **命令面板队列派发**：6 项 `edit.mc-*` 命令经 `.nav_queued_action = "mc:<op>"` 入队，由 `NavPendingTick` 统一消费（`store.McOp(mop)`），保持 `PaletteInvoke` 低于 `65536` MIR table entries 预算。`PaletteBuildCommands` 中提前提升 `let can_mc_exit bool = .cursor_count > 1`。

## 双栏编辑动作、全局放行与命令面板预算分拆（PLAN-043 / M7，SD-01）

- **新增动作与快捷键**：在 `actions {}`、菜单栏「视图」及命令面板同源注册 8 项动作：`view.focus-left-pane` → `.SplitFocusLeft`（`Ctrl+1`）、`view.focus-right-pane` → `.SplitFocusRight`（`Ctrl+2`）、`view.move-tab-right` → `.SplitMoveRight`（`Ctrl+Alt+ArrowRight`）、`view.move-tab-left` → `.SplitMoveLeft`（`Ctrl+Alt+ArrowLeft`）、`view.split-widen-left` → `.SplitWidenLeft`、`view.split-widen-right` → `.SplitWidenRight`、`view.split-reset-ratio` → `.SplitResetRatio`、`view.merge-panes` → `.SplitMerge`。除 `view.move-tab-right`（`enabled_if: ".store.tab_count > 0"`）外均要求 `.store.split_open`。
- **全局放行**：`auto-ui` `devtools.rs::is_global_shortcut_when_captured` 补充 `"Ctrl+Alt+ArrowLeft"` 与 `"Ctrl+Alt+ArrowRight"`（既有 `"Ctrl+1"`、`"Ctrl+2"`、`"Ctrl+\"`、`"F6"` 复用不变），并附单测 `test_plan043_split_pane_global_shortcuts`。
- **命令面板队列与 MIR 预算分拆**：新增纯函数 `pal_queued_action(cmd_id str) str` 收拢所有入队命令（含 `"split:<op>"` 经 `NavPendingTick` 消费）；`PaletteDispatchCommand` 将后半部直调拆至 `PaletteDispatchViewDiff(cmd_id str)`，保持 `PaletteInvoke` 低于 `65536` MIR table entries 预算。
