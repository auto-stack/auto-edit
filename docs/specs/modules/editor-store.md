# EditorStore 契约（modules/editor-store）

> 来源：src/front/editor_store.at 头注与实现 + PLAN-003/005/007。
> 本册锁定状态语义与不变量；handler 清单以代码为准。

## 状态面（model）

- `tabs`：数组态，每 tab = `{key, title, path, dirty, src}`（Plan 420 P1）。
  `key` 唯一——code_editor registry 按它保存实例。
- 激活/派生标量（active/tab/tab_count/line/col/sel 等）：由 handler 就地
  重算，模板只读（VM view 不能调函数，Plan 402）。
- Console 面板数据、右键菜单坐标锚态、确认弹层开合态均在 store。

## tabs[i].src 数据语义（PLAN-007 改版，硬契约）

**文件 tab 零全文驻留**（PLAN-007 去文本化；PLAN-005 的「初值/外部
重置镜像」契约退役）：文件 tab 的 `src` **恒空串**——正文经分块装载链
直达编辑器 rope，全文永不进 VM 堆。`src` 种子位仅 untitled/演示 tab
用（T-00 裁定的 AC-01 除外位）。`src_active`（激活 tab 初值镜像，
PLAN-005 降格物）随同退役——矩阵内容到达观测面改 `loaded_bytes`
（= 装载完成时最后 envelope 的 total 字节数）。

**装载链协议**（`OpenPath` 公共核 + `RunPendingLoad` Tick 消费，
块 4MB；T-00 四轮探针实证）：

1. **存在性探针**：`code_editor_edit(key, 0, 0, "")` 返 true 才装载
   （空表插入合法形；编辑器 widget 缺席返 false——本 Tick 静默递延，
   下轮重试。视图重建在 handler 外发生，handler 内忙等会死锁）。
2. **装载前对齐**：`code_editor_set_text(key, "")` 对齐 `last_external`
   ——视图构建序为绑定推送**先于** widget 实化（renderer.rs
   `code_editor_set_text(storage_key, value)` → `CodeEditor::new`），
   首建推送落空、`last_external` 留 None，装载后首次重建的 stale 推送
   会**清场**。此刻文本必空，对齐无害，此后绑定推送（content 绑定值
   空串）永续 no-op。注意 set_text 的 VM shim 对 registry false 无差别
   抛错（false 兼指缺席与 guard no-op，后者正是已对齐常见路径）——
   必须 try/catch 吞错。
3. **块位=文件字节偏移**：`read_text_range` envelope 的 `next_offset`
   推进（纯追加态下文件偏移≡编辑器偏移，规避 .at str len 的
   char/byte 歧义）；错误形（envelope `total:-1`）按旧 read_text
   空串语义静默空 tab。
4. **完成即 drain-弃**：`code_editor_delta(key)` 破坏性读、返回值弃
   ——delta 队列无界且 replacement 持块全文拷贝，不弃则装载量级驻留
   吃掉去镜像收益。

**脏态接线（T-00 裁 A）**：沿既有 `SrcChanged`/on 载荷零改动
（`core.edit` 不触发 on_change 回调——装载不踩 SrcChanged/edits，
源码+探针双证）。Tick 侧 delta drain 置 dirty（候选 B，为 M2 会话
恢复预埋增量流）登记后续，非本期。

**save 过渡位**：编辑器全文只在两个 save 位读出（ActSave/
QuitSaveClose）+ `write_text` 落盘（save 时瞬态一份，非驻留）——上游
`code_editor_save(key, path)` 直写端点供料后收口（docs/upstream 登记）。
**违例检测**：`tools/bench` 的"编辑路径全量读检测器"静态检查——
save 位白名单（ActSave/QuitSaveClose）外任何 `code_editor_text` 即红。

## 收口 helper（store handler 间经 store.Xxx() 互调，038/013 先例）

- `RemoveAt`——关闭 tab 的 remove + 索引修补 + 激活态重算（原
  CloseTab/ConfirmClose 各持一份，合一）。
- `SyncCursor`——line/col/sel 三元组读回（原 5 处重复，合一）。
- `OpenPath`——打开文件 tab 公共核（ConsumeOpen/ActOpen/TreeSelect
  三点合一；PLAN-007：零全文 tab + `load_key` 装载递延）。
- `RunPendingLoad`——分块装载消费（PLAN-007：Tick 侧，协议见上节）。

## 数据面边界（PLAN-003 T-02；PLAN-007 扩端点）

全部 IO 经 `use back.api: ws_root, tree, write_text, exists, env_str,
read_text_range` 裸函数直调（merged=进程内 CALL；split/vue=HTTP）。
front 内**禁止** `fs.*`/`File.*`/`Env.get`/`fs.join`（vue 轨拦截面）；
路径拼接走本地字符串（`ws_dir + "/" + id`）。模块名 `fsys` 刻意避与
内建 fs 对象同名（split 扁平化只吃整模块 use）。PLAN-007 增
`read_text_range(path, offset, limit)`（envelope `{text,total,
next_offset}` 直通；`read_text` 全量端点保留供既有消费者）。vue 轨
ts_adapter 不发射 673 内建（`code_editor_edit` 装载位=vue 断点，
docs/upstream 登记）。

## 生命周期约定

- `.Init` 名保留给根 widget 生命周期——store 侧初始化 handler 不得占用
  （现名 `LoadWorkspace`：fs.tree(AUTO_PROJECT_DIR, 4) + json.to_value
  装载真目录树；树节点 id 为相对路径）。
- 脏 tab 关闭与退出/关窗共用确认链（alert-dialog 模态，PLAN-530 族；
  菜单「退出」同入口）。
- 装载时序（PLAN-007）：建 tab（Tick N）→ 视图重建实化编辑器 → 下轮
  Tick（≤800ms，interval 声明期常量不可运行期调）装载——空窗期为
  过渡形态已知项（bench 的 `spawn_to_open_start` 含此等待，`open_ms`
  标记对只包夹纯装载时长）。

## 字节保真元数据与装载/save 协议（PLAN-008，M2-01）

> 来源：PLAN-008（T-00 决策记录 + T-01..T-04）；追加节，PLAN-007 契约
> （零全文 tab/装载协议四件/save 位白名单）不变。

**tabs[i] 三标量**：`bom: bool` / `eol: str`（"crlf"/"lf"/"cr"/"mixed"）/
`readonly: bool`（种子/OpenPath 默认 false/"lf"/false）。状态栏派生标量
`eol_label / bom_active / readonly_active` 由 `SyncByteMeta` 在激活/结构/
元数据变更位（TabActivate/RemoveAt/OpenPath/ProbeByteMeta/ActNew）重算
——模板只读惯例。

**装载探测协议（ProbeByteMeta；RunPendingLoad 装载成功后）**：

1. **采样窗单读**：`read_text_range(path, 0, 65536)` 单窗 envelope
   （687 真分块 IO，磁盘窗口 O(limit)）。**全文件 census 禁止**——envelope
   全文过 VM 字符串池=机构性滞留（PLAN-007 观察 B③：100MB→RSS 1315MB
   实测）；采样窗池驻留常数界 ~3×64KB/次打开。>64KB 文件行尾形态按窗内
   判定（显示语义；字节保真由 save 位重写承载）。
2. **BOM**：窗首字符码点 65279（U+FEFF）→ `bom=true` + 前缀字符运行期
   捕获进 `store.bom_prefix`（语言面无 `\u` 转义、无码点→字符内建，
   T-00 勘定；不变式：任一 tab bom==true ⇒ 非空）+
   `code_editor_edit(key, 0, 3, "")` rope 剥离（byte 边界=EF BB BF；
   core.edit 纯 rope 拼接不经 buffer 漏斗，EOL 安全；delta drain-弃）。
   正文无 BOM 字符（G-1），save 位回写复原。
3. **EOL 分类**：窗内 `Str.match_count` 三计数（"\r\n"/"\n"/"\r"）→
   crlf/lf/cr/mixed（窗内无行尾→lf）。

**save 保真回写（WriteFidelity；ActSave/QuitSaveClose 共用收口，
`code_editor_text` 唯一读出位——检测器白名单登记件）**：按 tab 元数据
包装落盘——`bom` → bom_prefix 前缀回写；`eol`=crlf/cr → 主形态重写
（先 `"\r\n"→"\n"` 幂等归一、lone `"\r"→"\n"`，再 `"\n"→目标`；两步
互抵使无编辑纯形态 rope 无损）；lf/mixed 零动作。重写补偿**buffer 编辑
即归一 LF**：突变漏斗 `push_delta_from_texts(old=rope, new=buffer_text)`
而 buffer_text=`lines.join("\n")` 丢弃 cosmic-text 逐行 LineEnding——
首次键入/cut/paste/undo 即全文 LF（PLAN-008 T-00 实测+源码双证）；
mixed 逐行保真为上游 want（docs/upstream 2026-09 供料 §11）。

**非法 UTF-8 无损兜底（RunPendingLoad 错误形分支）**：load_file 返 -1
且 `exists` → `readonly=true` + 标题后缀「（编码错误-只读）」+ 状态栏
只读标注 + WriteFidelity 拦截落盘（原文件字节零触碰——旧行为会把空
编辑器清写盘，T-00 实测 32B→0B）；文件缺失 → 维持旧静默空 tab 语义 +
console 记录（错误路径专用 exists 前置判定区分两态）。widget 无禁编面
（T-00 勘）——本期边界=save 拦截+显著标注；替换符查看=上游 lossy 读
want。

**行尾转换命令（EolConvert 链，检测器白名单登记件）**：三命令（转
CRLF/LF/CR；编辑菜单「行尾」组=menubar-label 平铺——menubar 族无子
菜单）；mixed 先确认 alert-dialog（EolConvertRequest 门 + EolConfirmGo/
Cancel）；转换本体=code_editor_text 读出 + 归一替换 + **结构化
`edit(0, body.len(), out)` 全文重写**（VM `str.len()`=Rust `s.len()`
字节语义）+ delta drain-弃 + eol 元数据/SyncByteMeta/dirty 同步。
**禁用 handler 侧 `code_editor_set_text` 重写正文**——它触 registry
last_external，下轮视图绑定推送（content=t.src 空串）不等值即清场
（装载协议②同款防御面；PLAN-008 执行期实测教训）。

## 查找替换状态与 effective pattern 拼装（PLAN-009 SD-01，M2-02）

> 来源：PLAN-009 T-01..T-04 交付；拼装协议=T-00 决策记录
> （probe_find.py 23/0 实证）。本节为三消费面（高亮/替换/find-in-files）
> 的语义契约。

**find 状态字段（EditorStore）**：`find_open`（栏开合）/`find_replace_mode`
（替换行展开，Ctrl+H）/`find_query`/`find_replacement`（两输入行）/
`find_case`/`find_word`/`find_regex`（三开关；默认 false/false/false=
字面+不敏感+非整词）/`find_effective`（拼装产出）。
find-in-files 结果态：`fif_results`（条目数组 {file,line,preview}）/
`fif_count`/`fif_truncated`/`fif_open`。

**SyncFindEffective 拼装协议（单一事实源）**：find_query + 三开关 →
find_effective；拼装序固定——①字面模式先转义（`regex_escape` 14 元字符
Str.replace 链，反斜杠最先防二次转义；正则模式直通）→ ②大小写敏感前缀
`(?-i)`（内联旗标覆盖内核 builder `case_insensitive(true)`，T-00② 正案）
→ ③整词首尾 `\b` 锚。空 query → 空串（内核语义=清搜索态、高亮熄灭）。
同一 effective 串驱动 search prop 高亮、back regex_replace、back
search_files 三面——语义一致性由同串保证。

**input 派发协议（T-00④ 定案）**：vm 轨 input 键入文本 = handler 首参
（015-notes SearchChanged(q) 形）——`FindInput(q)`/`FindReplaceInput(r)`
显式赋值 store 字段；框架写回（input_state_map）仅根级字段，store 子树
`.store.X` 不适用；裸 value（无 oninput）对 store 字段不 mint type
handler。视图 `value:` 绑定仅作显示回读（单向）。

**查找高亮/跳转**：code_editor `search: .store.find_effective` Ident 绑定
（T-00① 正案）——eff 变更 → 下轮视图 apply_search diff + 非空首跳（高亮
+光标落首匹配；跳转后 cursor=匹配末位 exclusive）。「下一处」（按钮/F3）
= 内核 `code_editor_find`（光标后下一处、回绕、选区、滚动入视）+
SyncCursor 回读；空 eff/tab_count==0 零动作。

**全部替换（ReplaceAllRequest，检测器白名单第三件显式全文操作）**：
readonly 拦截（WriteFidelity 拦截面复用）→ `code_editor_text` 读出 →
back regex_replace（pattern=find_effective 同串）→ json.to_value 解包 →
count>0 才 `edit(0, len, out)` 全文重写 + delta drain-弃 + dirty +
SyncCursor +「替换 N 处」console 计数。空 query/零匹配零动作。链形态=
EolConvert 复用面（禁 handler 侧 set_text 重写，防 last_external 清场）。

**find-in-files 结果面**：面板内联**根视图**（Plan 449 快照定位约束——
条目点击必须 MCP 可达，组件子树对快照不可见故不用 console_panel 形态）。
搜索打 `.find_effective` 同串（与查找面语义一致）；条目点击 = FifResultClick
→ OpenPath 公共核（同路径已开则激活，TreeSelect 同款遍历）→ pattern 高亮
经 find_effective 天然延续新 tab（首匹配跳转）。

**已知边界**：单处替换/上一处/匹配计数 n/m/goto 行=上游 want
（docs/upstream 2026-09 供料 §12）；Esc 关栏未接（input widget 无
keydown 面，× 按钮为关闭路径）；跨行正则不匹配（内核逐行 find 同口径）。

### 单文件查找、定位与宿主原子替换（PLAN-035 / M6，SD-01，取代上节单文件执行路径）

> 来源：PLAN-035 T-03..T-07 + `src/front/editor_store.at`、`app.at`、
> `status_bar.at` + auto-ui `code_editor/core/search.rs`。

- **唯一执行入口**：单文件查找/导航/定位/清理/替换全部经受检宿主操作
  `code_editor_search(key, request_json) -> str`（符号
  `auto.widget.editor.search.v1`）执行。`app.at` 移除
  `search: .store.find_effective` 绑定，杜绝 `search` 属性与显式命令双跳。
  `find_effective` 仅保留给 `FifSearch` / 旧 T13.1 兼容性。
- **统一快照与坐标单位**：`core/search.rs` 在同一版正文快照上以 Rust
  `regex`（`multi_line(true).crlf(true)`）计算不重叠命中（UTF-8 字节半开
  区间 `[start,end)`）。字面模式单次转义且替换串原样插入（`$1` 不展开）；
  正则整词以 `\b(?:...)\b` 包裹保留捕获组编号；支持 `$1`/`${name}`/`$$`，
  非法模板或不存在组在写入前拒绝。`Ctrl+G`（`goto`）支持一基 `行` 或
  `行:列`（由 Rust 解析 `"target"` 字符串，列按 **Unicode 标量**计，允许行尾后
  一位）。零宽命中按有效边界推进且不切分 CRLF/多字节字符。
- **方向、回绕、选区范围与代次保护**：`FindNext`（`F3`/查询框 Enter）与
  `FindPrev`（`Shift+F3`）访问同一组命中区间并回绕；状态栏与查找栏共用
  `find_status_text`（`index/count`、`(选区)`/`(局部)`、`已回绕`、`无匹配`、
  `错误`）。仅选区模式（`selection_only`）锁定打开查找栏时的真实选区两端
  （零宽左闭右开），导航选区不覆盖原范围，外部编辑/撤销/切页使范围失效时
  提示重选而不静默扩到全文。请求与回执携带 `(doc_id, gen, request_id,
  expected_revision, query_gen)`，迟到或旧代次响应丢弃。
- **宿主原子替换与通知去重**：`replace_current`（光标已移则先 `relocated`
  供确认）与 `replace_all` 在宿主内完成单次撤销组 span splice 并直接更新
  Rope（零 VM 全文往返，可处理 >1 MiB 与 >256/4096 处）；等值替换返
  `no_change` 且不推进版本/撤销栈。`search.rs` 不调用
  `core.mark_external_dirty()`，避免延迟重复触发 `SrcChanged`/`ApeDocDidChange`
  与即时保存的 `did_save` 竞态。

## 会话持久化与懒恢复（PLAN-010 SD-01，M2-03）

> 来源：PLAN-010 T-01..T-03 交付；恢复协议与 loaded 语义=T-00 决策记录
> （probe_session.py 23/0 实证）。会话=跨进程状态契约；back-api 零端点
> 变更（env_str/read_text/write_text/exists 四件既有复用）。

**会话文件契约**：APPDATA 根 `auto-edit-session.json`（`env_str("APPDATA")`
定位 + 根级落文件——零 mkdir，fs.create_dir 属 back 面；APPDATA 缺席兜底
""=会话链整体禁用，写入挂点与恢复链双重门）。JSON 字段：`ws_dir`（键控
——不匹配即全新启动）/`tabs[]`（仅文件 tab：path/title/cline/ccol；
**untitled 排除**，脏标记与正文永不入会话）/`active`（持久化数组内索引，
-1=激活 tab 为 untitled，恢复按 0 兜底）/`open_count`（防撞号推进）/
`recents[]`（{path,title}）。拼装=front `json_escape` 两字符转义（反斜杠
最先防二次转义）+ `.str()` 整数化（`json.stringify`(1918) 在册但 vue
映射面未证——拼装侧不赌，双轨铁律）；解析=try 门 + `json.to_value` +
`??` 逐字段兜底（损坏 JSON 实测**容忍形**→ws 门/try 门双保险=静默全新
启动，T14.9 回归锚）。

**会话快照与恢复时序**（PLAN-010、LOCAL-EDIT-DESKTOP-ROOTS）。以下操作
会改变文件集合、最近记录、分栏或窗口生命周期，保留同步的 `SessionSave`。
包括 `OpenPath`、`RemoveAt`、`ActNew`、保存后路径变化、重排、分栏操作及
`CloseRequest`。关窗时先处理待备份草稿，再保存会话，最后决定退出或确认。
进入恢复阶段、隔离损坏会话及未设置 `APPDATA` 时继续使用原有保护条件。

单栏且目标已有文件路径、文档就绪时，`TabActivate`、前后切换及
`ActSwitchTab` 将 `session_pending` 置位。每个 `App.Tick`（名义周期 800 ms）
处理完 `DraftTick` 后由 `SessionTick` 读取当时的完整状态，最多提交一份待写快照。
切换不会重置周期。任何即时 `SessionSave` 都会消费该标志，避免旧选择在后续
Tick 覆盖新结构。脏正文切换时仍立即备份，文件写入仍以读回一致为准。
写入失败通过 `prefs_notice` 提示，下一次保存会再次尝试；不会在空闲时频繁重试。
进程在下一个 Tick 前异常终止时，最后选择和光标可能停留在上一份快照。
主事件循环阻塞时 Tick 可能延后。会话文件格式及正文恢复协议不变。
将动态标签记录的 `cline` 与 `ccol` 先提取为显式整数再写入 JSON，保持数字类型。
[桌面会话探针](../../../tools/bench/session_persistence.py) 在两种原生构建中
直接打开实际会话文件并检查两个字段。

**恢复协议（LoadWorkspace 尾段，bench 标记之后）**：存在门 → try 解析门
→ ws_dir 匹配门（任一不过=静默全新启动，现状零回归）→ tabs 重建（key=
tab-N 顺序推号、title=basename、src 恒空、**loaded=false**、bom/eol/
readonly 默认值——装载时 ProbeByteMeta 重探；缺席/不存在文件条目丢弃）
→ open_count 推进防撞号 → 激活位 + `load_key=active 文件 tab`（仅当
存在；下轮 Tick RunPendingLoad 消费=装载协议②③原样——视图只实化
active 编辑器，**恢复 N tab 只读 1 个文件**）。recents 同源恢复（元素级
防御重建，畸形条目丢弃）。bench 实例 ws 键控自隔离（AUTO_PROJECT_DIR≠
session.ws_dir → 不恢复，steady_start 面零扰动）。

**懒装载协议增补（tabs.loaded 标量）**：`loaded`=「装载完成」——文件 tab
创建位 false（OpenPath）/恢复链位 false；RunPendingLoad 成功分支置 true
（错误形不置位——文件修复后激活可重试）；**TabActivate 触发**：激活
loaded==false 的文件 tab → 置 load_key（path_active 由 TabActivate 联动
写——RunPendingLoad 读 `.path_active` 的协议假设天然满足；编辑器实化前
探针 edit 失败静默递延=协议①）。切回语义=T-00③ 定案 **registry 存留、
切回免重装**（内容留存于编辑器 registry，loaded=true 激活零动作）。
cline/ccol=激活 tab 光标位镜像（SyncCursor 位更新；**持久化并应用**
——PLAN-014 T-06 转正（2026-09-25）：RunPendingLoad 成功分支装载完成后
`code_editor_set_cursor(key, cline-1, ccol-1)`（PLAN-701 供②端点）——
会话 1 基→端点 0 基换算；端点内建钳位（越界→末行/行尾 char，陈旧会
话安全）+Selection 弃置；fresh 打开 1/1→set(0,0)=零行为差异。**不
republish on_cursor**（端点契约）——恢复位读回经既有 CursorMoved/
TabActivate 面（矩阵 T18.2 断言=Down/Up 往返驱 CursorMoved 读回持久
位）。排序在 ProbeByteMeta（BOM 剥离 edit）之后——防剥离 edit 复位光
标）。滚动位不恢复（现状注记维持——供② editor-scroll 读/写端点已
delivered，但读=注册表投影（≤2s 新鲜度窗+读回生态依赖）在隔离探针
未得非零实证，消费持久化待投影生态证据（T18.3 断言现状锚）；Q-3
条件形部分落地）。

**recents 契约（最近文件）**：OpenPath 前段维护（去重前移，上限 10 淘尾
）——OpenPath 是全部打开入口的公共核（菜单/树/fif 点击/最近文件四路
同源）；持久化入会话。UI 面=**Explorer 侧栏「最近文件」节**（设计适配
在案：menubar-content 组件内容模型边界——for 不吸收/menubar-label 不
吸收/if 守卫动态条目跨重建不可靠/带参 onclick 实参归零，探针 menu2+
隔离实验实勘，upstream §13 观察；根视图 for+裸循环索引 onclick=fif
结果面板同款已证面）。点击=RecentOpen→RecentOpenAt：已开同路径 tab
激活 / 未开 OpenPath（recents 维护随公共核自带，零重复）。

**检测器口径**：会话链零 `code_editor_text`（结构态/元数据序列化，正文
永不出编辑器）——检测器白名单零变更（对照：009 ReplaceAll=第五件登记）。

**边界（非目标，如实成文）**：脏内容/未保存编辑不恢复（自动存盘/
checkpoint 依赖 back 文件版本化，战略 §3.2 L 线审阅面件）；光标恢复
已启用（PLAN-014 T-06——上文 cline/ccol 转正条）；滚动恢复不启用（
scroll 持久化/应用待读投影生态证据，Q-3 注记）；会话恢复开关无
config-as-data 配置面（v1 恒开，配置项列
未来件）；多 workspace 并行会话（v1 单文件 last-wins，ws_dir 键控判匹配
）；tree 展开态/滚动位/fif 结果/查找栏开合等瞬态不恢复（v1 只恢复
tab 集与激活位）。

**任务栏跳转列表消费（PLAN-014 T-02，2026-09-25）**：OpenPath 公共核
recents 维护后直调内核 `shell_add_recent(p)`（PLAN-701 供⑥ native
9914——SHAddToRecentDocs(SHARD_PATHW) 一调用；非 Windows no-op 返
false 零行为差异）。打开文件即报 shell Recent（任务栏跳转列表「最近
」面）；注册表关联零依赖（T-01 五面勘定：pac `opens` 是 auto 桌面壳
内部注册非 Windows 关联）；恢复链不走此挂点（重建非新开）。

## 大文件模式（PLAN-013 SD-01，M2-04）

> 来源：PLAN-013 T-01..T-03 交付；探测时点/双阈值/护栏语义=T-00 决策
> 记录（probe_bigfile.py 实证 + 内核静态勘，计划 §10 Q-1..Q-4）。内核
> 零改动（wrap prop/lang plain 白名单/apply_config 热应用皆现役面）。

**模式态与探测协议**：per-tab `big: bool` 标量（阈值 **52428800B=
50MB**，战略 §2.2 原文；≥判 big）。探测位=**RunPendingLoad 装载前门**
（pre-load 形，Q-1 裁定）：`file_size(path)` 一次性（back 第 14 端点，
envelope JSON——**裸 int 返回过 AutoVM HTTP 面=serialize null**，T-00
Phase A 实勘，merged 直调 ✓/split ✗；upstream §16 观察）→ `vsize.size
?? -1`。负值=缺席/IO（跳过模式判定——既有 load_file 错误形承接，零行
为差异）。OpenPath/会话恢复链统一单点（两链 tab 均 loaded=false 建
tab→编辑器空实化（零内容渲染）→Tick 装载；恢复链 big=false 重建、
装载时重探=「重装载即重探」，会话只存 path 天然兼容）。big 置位先于
`load_file`——装载完成渲染时 props 已按模式态走（同 handler 原子性+
apply_config 逐字段 diff 热应用[lang_changed=同 buffer 重建 SyntaxEditor/
wrap_changed=set_wrap，内核 mod.rs apply_config_locked]=首帧即模式态）。

**模式切换链（视图 props）**：big tab → `lang: "plain"`（激活 tab 派生
标量 `lang_active`，SyncByteMeta 重算；Ident 绑定=search prop 已证面）+
`wrap: false` 显式绑定。plain 语义=**跳过**非「延迟」（lang_to_extension
白名单 plain/none/""→None——syntect 高亮跳过+syntax_by_extension 不设；
warm_language 兜底 warm txt=无害常数）。wrap 现状勘定（Q-2）=**恒
false**（内核 builder 默认 view.rs:1921+现视图未绑）——「关折行」项=
零动作注记，显式绑定防内核默认漂移。切换联动=激活 tab 变更→
SyncByteMeta 重算→视图重建（big↔normal 往返无残留；ActNew untitled
化同时清 big/ro_reason）。undo 历史在 lang 切换位重置（内核语义，v1
接受——big 态编辑为小步精修域）。

**命令护栏（全文本三件→二件，PLAN-014 T-05 save 解禁后）**：big 态
入口拦截+显式提示（console+状态栏 `big_hint`，绝不静默）——①
`ReplaceAllRequest`、②`EolConvertRequest`（+本体 `EolConvert` 同门=
确认链直呼防御）仍拦截；③`WriteFidelity`（save）**已解禁改道**
（PLAN-014 T-05，2026-09-25）：big 分支直调上游 `code_editor_save`
端点（PLAN-701 供①——rope 直写落盘，零全文 VM 往返；护栏时代拦截
语义退役）。**readonly 外层先行**（编码错误形拦截落盘不变——008 兜
底语义；空 rope 清写盘防线保持；PLAN-025 超大拒绝形退役后唯一形态）。
字节保真归属（T-04
探针实证）：端点**裸写 rope 字节**——未编辑内容 LF/CRLF/BOM 三变体
+50MB 逐字节全等（load_file 装载保真+CRLF 存于 rope；BOM 剥离是
front ProbeByteMeta 编辑语义、非 rope 行为），50MB save≈46ms（护栏
时代 1.3–4.2s 且拦截不可用态）。normal 态链零变更（读出+包装+
write_text 维持——Q-2 v1 界定）；检测器白名单零变更（`code_editor_
text` 读出位随 normal 链保留——原「读出位四→三」预记不成立，勘定
记录）。EolConvert 菜单入口在 menubar-sub（MCP 失明=T12.6
同源已知上游缺——护栏门不可矩阵直驱，门本体在 store 侧成文）。

**超大拒绝位（退役——PLAN-025 T-01，2026-10-02 历史注记）**：原参
**536870912B=512MB**（013 Q-3 定参；依据=探针 200MB 峰值 RSS ~1.55GB
实测外推+687 锚交叉）。`file_size > 512MB` → 拒绝装载（错误形 tab
readonly+`ro_reason:"big"`+标题后缀「超大文件-拒绝装载」+BENCH
bench_open_rejected 机读标记）——**随上游 728 后援分页 rope 交付
（delivered@69059dfaa）退役**：用户裁定 (a) 移除（AskUserQuestion
回执 2026-10-02；728 契约册退役回执 (a) 臂=「内核上界契约+budgets
open_1gb 断言化重测兜底」；裁定回执链 designs/002+供料档 §10 消费
回执）。退役后 **50MB 界=唯一分域线**（≥52428800B 判 big→内核后援
分页臂装载——阈值与内核 `PAGED_LOAD_THRESHOLD` 对齐，双界统一）；
`ro_reason` 字段保持 "encoding"/"" 两态（"big" 值域随之退役）；
状态栏 `readonly_label` 只读标签=编码错误单形态。安全语义零回退：
big 态命令护栏（①②拦截+save 直写）与 readonly 外层先行（编码形）
原样——门退役≠护栏退役。

**会话恢复兼容**：会话只存 path——重装载即重探（恢复链 big=false，
RunPendingLoad 探测门统一置位）。**>50MB tab 会话语义现状勘定
（PLAN-025 T-00③/T-04——按现状成文不发明）**：会话 tab 全量入册
（无大文件排除位——010 懒装载×013 big 态交互实况：tab 结构持久化
loaded=false/src 恒空，仅激活 tab 首轮装载、其余 TabActivate 懒装
载）；1GB tab 会话恢复=激活时再装载（728 谱 ~4s 量级，现状可接
受——不新增排除/预装载语义）；拒绝形 tab loaded=true 终结语义随
门退役消亡。

**检测器口径**：白名单五件封闭集**零变更**（护栏=前置门，不动读出
位；探测链走 back file_size，零 `code_editor_text` 新面）。

## 本地语言高亮包（TOML、JSON 与 Python）

Windows 原生窗口设置 `AUTO_APE_ROOT` 后，已完成加载、文件名后缀为 `.toml`、`.json` 或 `.py` 的普通标签页走 `editor.syntax/v1`（未设置 `AUTO_APE_ROOT` 时维持默认 `ts-off/ts-on`）。后缀比较忽略 ASCII 大小写。大文件的 plain 判定优先，初始未加载帧也无需读取插件载荷。其他后缀沿用原编辑器语言提示。

JSON 与 Python 本地包使用 `treesitter_query` 载荷绑定宿主内置 `json`（ABI 14）与 `python`（ABI 15）parser；未安装匹配包或离线缺包时保持基础显示与可编辑撤销。在同一目录通过宿主准入入口（`auto-ui-tool ape` / `auto-ape`）更新、回滚或卸载后，当前标注文档会重着色或回落到基础文本，编辑缓冲、选区和撤销由编辑器保有。安装及管理步骤见 [TOML 本地包](../../../specs/auto-edit/plugins/toml/README.md)、[JSON 本地包](../../../specs/auto-edit/plugins/json/README.md) 与 [Python 本地包](../../../specs/auto-edit/plugins/python/README.md)。RQHost 渲染拓扑与原生 DLL 分发仍由[供⑭](../../upstream/2026-09-m4-perf-unblock-supply.md)产品排程门控。

## 只读大纲扩展点（`editor.outline/v1`, PLAN-1198 SD-02）

- **后缀路由与原生查询**：设置 `AUTO_APE_ROOT`（并可选 `AUTO_APE_HOST=autoedit`）后，已加载 `.md` 标签页的 `lang_active` 路由至 `"ape:.md"`。`editor_store.at` 新增状态 `outline_json str = "[]"` 与 `outline_jump_line int = 0`：
  - `RefreshOutline`（经 `app.at` `.ActRefreshOutline` 转发）调用 `code_editor_ape_outline(.tabs[.tab].key)` 更新 `outline_json`。
  - `OutlineJump`（经 `app.at` `.ActOutlineJump` 转发）读取 `outline_jump_line` 并调用 `code_editor_set_cursor(.tabs[.tab].key, line, 0)` 跳转光标，同步更新 `.line` / `.col` 与当前 tab 持久化游标，不修改文档正文或撤销栈。
- **本地 Markdown 大纲包**：示例包位于 `specs/auto-edit/plugins/outline/{plugin.at,outline.json,README.md}`（`point: "editor.outline/v1"`, `suffix: ".md"`, `payload: "resource"`），同包可直接安装到 `autoedit` 与 `autodown` 两宿主。

## 远端目录安装与离线回退（PLAN-1200, SD-02）

- **单源远端生命周期**：Windows 原生窗口设置 `AUTO_APE_ROOT` 后，通过 `auto-ape` 管理端 `remote-set` / `remote-list` / `remote-install` / `remote-update` / `rollback` 安装与切换已签名远端包（如 `third.toml` v1→v2→rollback v1），AutoEdit 已打开的对应后缀标签页随目录修订自动重着色，编辑缓冲与撤销栈保持不受影响。

## 共享文档与独立视图状态、路由及跨视图历史（PLAN-041 / M7，SD-02）

- **`SharedDoc` 与宿主协议（`auto-ui` `core/shared_doc.rs` + `core/search.rs`）**：将文档正文、版本号、撤销/重做历史、`changelog` 与视图状态（光标、选区、滚动、折叠、查找会话、IME 预编辑、焦点）解耦。在 `code_editor_search` 通道新增 `view_bind`、`view_unbind`、`view_state`、`view_deltas`、`view_focus`。
- **锁序与 `FontSystem` 透传**：调用 `notify_shared_edit`、`notify_shared_rewrite`、`execute_shared_history` 时不得持有 `core.doc`、`core.editor` 或 `CODE_EDITORS` 锁；自 `handle_input` / `handle_key` / `set_text` / `edit` / `apply_span_edit` 进入时透传 `fs: Option<&mut FontSystem>`，防止重入 `font_system().write()` 造成 UI 线程死锁。`shared_doc.rs` 与 `m5.rs` 不在 `if let` / `.or_else` 临时作用域内再次加锁。
- **原始 DSL 键契约**：`editor_store.at` 的 `.shared_view_key` 与 `.shared_view_doc_key` 保持**原始 DSL 键**（如 `tab-1#sv1` / `tab-1`），不得保存 `view_bind` 规范化后的 `__code_editor_` 前缀键，避免 `app.at` 挂载副 `code_editor` 时被 `storage_key()` 双重加前缀。
- **焦点与操作路由**：维护 `active_pane`（`0`=主、`1`=副）与 `active_view_key`（经 `SyncActiveViewKey` 同步）。视图级操作（`ActUndo`、`ActRedo`、`ActSelectAll`、`DoCut`、`DoCopy`、`DoPaste`、`ActFold`、`StructOp`、`FindSendQuery`、`FindNext`、`FindPrev`、`FindClose`、`GotoConfirm`、`PaletteOpenSymbols`）路由至 `.active_view_key`；文档级状态（脏态、草稿、保存、APE 通知）归属规范文档。
- **统一撤销/重做与 CRLF 保真**：单视图阶段保持 `shared_mode = false` 沿用既有 `ViEditor` 撤销/IME 语义并镜像记录 `HistoryEntry`；绑定第二视图时切换 `shared_mode = true`，绑定前单视图历史与双视图修改均可跨视图 `Ctrl+Z` / `Ctrl+Y` 同步回退/重做并保持 `\r\n` 字节保真。`apply_byte_span_to_sibling` 对兄弟视图按 `remap_byte_offset` 重定位光标、选区、折叠与滚动，不触发多余 `external_dirty`。
- **非破坏读取与 APE 去重**：`view_deltas` 按 `since_rev` 非破坏式读取共享 `changelog`，避免一侧消费导致另一侧漏更新；`ape_doc_event_json` 统一解析规范 `canonical_key`（包括 `host()` 未启用时的提前返回分支）并归并去重文档通知。
- **故障零推进与离线保活**：远端下载遇到 `Content-Length` 截断、摘要不匹配、目录/清单字段错配、未签名（开启 `require_signed` 时）、302 重定向或未配置远端源时，均在暂存阶段拒绝，活动目录与窗口高亮保持最后授权版本；断网后重启 AutoEdit 仍恢复最后授权版本，已撤销版本在离线状态下继续被拒绝（由 `specs/auto-edit/tests/ape_remote_catalog.py` 端到端验证）。

## 双向宿主 ABI v2：命令、诊断与撤销安全原子编辑（PLAN-1208, SD-02）

- **命令与诊断桥接**：`auto-ui-runtime` `CodeEditorCore` 新增 `ape_diagnostics: Mutex<ape::EditorDiagnostics>`、`code_editor_ape_diagnostics(key)` 与 `registered_commands(catalog, store)`，支持从 `editor.command/v1` 包读取已校验命令描述符，并将结构化诊断（`DiagnosticItem[]`）安全绑定当前文档修订。
- **撤销安全原子编辑事务**：`CodeEditorCore::apply_ape_action` 强制校验 `editor.edit` 权限、`base_revision == core.revision()` 乐观并发版本及升序不重叠 UTF-8 字符边界；通过单次 `cosmic_text::Edit` `start_change()..finish_change()` 事务逆序应用 `TextEdit[]`，同步更新 `doc` rope、递增 `revision`、推送增量并清除过期诊断，保证单步 `Ctrl+Z` / `do_undo()` 完整原子回退；过期修订、重叠区间与缺权调用均被拒绝且正文零破坏。

## 语言智能补全/悬停与受控 LSP 托管集成（PLAN-1211, SD-02）

- **补全与悬停事务桥接**：`auto-ui-runtime` 新增 `apply_intelligence_response` 与 `admit_package_for_host` 对 `language.intelligence/v1` / `language.lsp/v1` 的准入校验；补全候选与格式化编辑经 `base_revision` 与 `editor.edit` 校验后走 `apply_ape_action` 单步可撤销应用，过期修订静默拒绝且正文零破坏。
- **受控 LSP 生命周期**：外部 LSP 子进程受 `process.lsp` 权限、命令白名单、可选 SHA-256 与工作区根绑定约束，卸载或异常退出时隔离回收而不影响编辑缓冲。

## 宿主内可视化插件市场、权限增权审批与运行监控（PLAN-1213, SD-02）

- **宿主市场视图（`auto-ui-runtime::ui::code_editor::core::ape`）**：`MarketplaceHostView` 聚合已安装列表（`MarketplaceInstalledItem`）、搜索结果、侧载入口、待批增权请求（`MarketplacePendingApproval`）及运行态监控指标（`MarketplaceMonitorItem`：生命周期、状态、燃料耗用、异常计数、停用控制）。
- **权限增权审批与单步切换**：插件更新或侧载若新增未授权敏感权限，进入 `pending_approvals` 等待显式批准后方可激活；宿主面板支持一键停用、启用与卸载并同步更新 `ApeUiMountRegistry`。

## AutoEdit 桌面真窗 PLUGINS (APE) 面板与 9925/9926 控制契约（PLAN-1227, SD-02）

- **`auto-lang-core` natives `9925`/`9926`**：新增 `code_editor_ape_state()` 与 `code_editor_ape_action(action_json)`，由 `auto-ui-runtime` 聚合已安装列表、待批增权、`ApeUiMountRegistry` 挂载的 `ui.panel/v1` 与 `<AUTO_APE_ROOT>/dev-sandbox/state.json` 只读状态，并分派 `refresh`/`sideload`/`approve`/`revoke`/`authorize`/`uninstall` 动作。
- **`editor_store.at` + `app.at` 实窗 UI**：在左栏根视图呈现 `PLUGINS (APE)` 区块（已挂载 UI 面板卡片、待批权限提示与 `批准权限` 按钮、`[DEV]` 实时沙箱徽标与诊断、刷新/停用/启用切换），并经 `ape_last_mile.py` 在 Windows 原生桌面真窗完成端到端验收。

## 统一激活、每文档元数据、草稿恢复与退出保护（PLAN-034 / M5，SD-02）

- **统一激活与独立新建**：`OpenPath`、`TabActivate`、`RemoveAt`、`ActSwitchTab`、文件树、最近文件、搜索、Diff 与任务跳转共用 `ActivateAt(i)`（取消旧 `load_key`、确保 `EnsureDocOpen(i)` 并仅在 `state == "loading"` 时排队冻结身份装载）。`ActNew` 在任意标签数（含零标签）下始终创建独立、就绪、无路径空文档。`ActSwitchTab`（`Ctrl+D`）按标签数循环。
- **每文档字节元数据**：每标签独立保存 `bom`（仅识别单个 U+FEFF）、`eol`（`lf`/`crlf`/`cr`/`mixed`）、`readonly`/`ro_reason`（含 `missing`/`encoding`/`io`）、`big`（`>= 52,428,800` 字节）及磁盘基线 `disk_*`；不再使用全局多字符 `bom_prefix`。
- **草稿恢复与清理**：编辑后 2 个根 Tick（800 ms，最长约 1.6 s）经 `DraftTick`/`DraftFlushAll`/`DraftBackupAt` 写盘到 `AUTO_EDIT_STATE_DIR` 或 `%LOCALAPPDATA%/auto-edit-state`（`ws_<hash>/index.json` + `index.prev.json` + `docs/<doc_hash>/vN.dat`）；旧 `auto-edit-session.json` 保持可读且不嵌未保存正文。成功保存或显式放弃后清理对应版本。
- **关闭与退出续行**：单页关闭与退出（`QuitSaveClose` / `QuitContinueFlow`）按 `doc_id` 顺序处理；失败、冲突、取消或无路径稿未选路径均阻止对应关闭/退出并聚焦该文档，不丢稿、不重复写已成功文件。完整不变量见 [document-safety.md](document-safety.md)。

## 启动恢复、日常标签命令、最近与重开、视图偏好（PLAN-036 / M6，SD-01）

> 来源：PLAN-036 T-04～T-08 + `src/front/editor_store.at`、`app.at`、
> `status_bar.at`；auto-ui `code_editor/core/{mod,m5}.rs`、`ace_package_bridge`。
> 验收：`specs/auto-edit/tests/m6_daily_editing.py`（core 在 av/merged 通过；
> 其余组合、full 与人工实窗见计划 §9 的未完成项）。

- **启动顺序**：初始模型不预填正文。先读匹配工作区的会话并恢复草稿，再处理显式
  打开请求；无可恢复页面且无打开目标时只建一个干净、无路径、纯文本的空稿
  （`startup_blank_key`，显式打开时若仍未改动则移除）。运行期间关到零页合法，
  `Ctrl+N` 无条件新建独立文档。
- **重复装载保护**：懒装载标签被再次激活时可能到达第二次装载请求。宿主
  `code_editor_document_load` 记录每个 `(key, doc_id, gen)` 装载完成时的版本；
  同一文档代次的版本已推进（用户在首次装载后输入过）时返回 `status: "kept"`
  并保留正文，store 将该页按已就绪处理。草稿恢复结束后调用 `SessionSave`
  落盘新增的页。
- **标签命令**：`view.tab-next`/`view.tab-prev`（`Ctrl+Tab`/`Ctrl+Shift+Tab`）
  按当前可见顺序循环，零页与单页为空操作；`file.close-tab`（`Ctrl+W`）复用
  `CloseTab`；`file.save-as` 补 `Ctrl+Shift+S`。`Ctrl+D` 的既有切换保留。
- **标签菜单与关闭队列**：标签 `oncontextmenu: .TabCtxMenu(i)` 打开标签条内
  菜单（关闭其他/关闭此标签/取消）。“关闭其他”以右键目标为保留页，冻结其余页
  的 `doc_id` 顺序进入 `close_queue`，逐页走现有 `CloseTab` 流程：干净页直接
  关闭，脏页停下确认并聚焦该页；保存失败、取消立即 `AbortCloseMany`（已关闭的
  页不回滚，未处理页原样保留）。
- **重开与最近**：`view.reopen-closed`（`Ctrl+Shift+T`）弹出窗口内后进先出的
  `reopen_stack`（至多 50 条，仅记录带原路径的成功关闭，保存路径、光标；明确
  放弃的脏稿不入栈）。缺失文件跳过并提示，已开则激活。最近文件支持
  `RecentRemoveAt`（移除单项，不删磁盘内容）与 `RecentClear`（清空本应用列表），
  均写回会话。
- **拖动重排**：`TabPress`/`TabDragMove`/`TabDragEnter`/`TabDragEnd` 以稳定
  `key` 重排 `.tabs`，不调用 `RemoveAt`、不释放文档；显示顺序经 `SessionSave`
  进入会话，`tab_order_sig` 供测试观测。确认框、保存或退出流程进行中拒绝重排。
- **视图与缩进偏好**：`pref_wrap`、`pref_line_numbers`、`pref_whitespace`、
  `pref_insert_spaces`、`pref_tab_width`（2/4/8）保存于
  `%APPDATA%/auto-edit-prefs.json`。装载时校验：损坏回退默认并提示“偏好文件
  损坏”，非法宽度回退 4，未知字段忽略；写入失败只提示“偏好写入失败，正文
  保存不受影响”。
- **语言选择**：“语言”菜单写每文档 `manual_lang`（空串=随会话的自动模式），
  `SyncByteMeta` 按大小写归一的后缀选择宿主语言（`.at`→AutoLang、`.json`、
  `.toml`、`.md`、`.py`、`.rs`、`.js`、`.ts`，其余纯文本），随会话恢复。

## 局部行切片增量与测量开关缓存（PLAN-037 / M6，SD-02）

> 来源：PLAN-037 T-06/T-08（`auto-ui @ 6b3cde565`、`auto-edit @ c5805d7`）。

- **局部行切片增量（宿主）**：非分页、非 Vi、非撤销/重做且选区不超过 256 行的
  `handle_key` 与 `ImeCommit` 改为调用 `try_capture_localized_pre_edit()` +
  `buffer_line_slice()` + `commit_localized_edit()`，仅复制光标/选区周围有界
  行切片并校验 rope/buffer 字节区间一致（不一致、分页、Vi 或大选区自动回退
  全文对比）。实测 1 MiB 逐键复制 `2,097,177 B → 175 B`（`11,984×↓`）、
  `full_text_reads_per_key: 2.0 → 0.0`（5/5 AB/BA 配对）；10 MiB 逐键复制
  `20,971,545 B → 175 B`（`119,837×↓`）、`input_to_commit_ms.median 1,265.39 → 954.91 ms`。
- **帧探针开关缓存**：`editor_store.at` 新增 `bench_frame_enabled bool = false`，
  仅在 `LoadWorkspace` 初始化读取一次 `AUTO_FRAME_BENCH`，消除 `SrcChanged`
  与 `CursorMoved` 路径的逐键 `env_str` 查询。
- **探针关闭约束**：关闭 `AUTO_FRAME_BENCH` 时不采集事件、不保留测量正文、
  不改变撤销、IME、查找、Diff 或分页全局坐标语义。

## 命令面板与快速打开状态契约（PLAN-038 / M7，SD-02）

> 来源：PLAN-038（`auto-lang @ f6a74c21a8`、`auto-ui @ 2896d12f4`、
> `auto-edit @ ea59873`）。验收：`specs/auto-edit/tests/m7_command_palette.py`
> （`av/rs × merged/split` 四格 core 全过，`av/merged full` 8/8 通过）。

- **条件挂载**：单个 `CommandPalette` 实例（复用 `auto-ui/packages/command-palette`）由 `if .store.palette_open` 条件包裹，关闭时不挂载，避免 50 ms 子定时器常驻空转。
- **命令模式（`filterMode: "local"`）**：动态构建 36 条编辑器命令（含中英文 `keywords`、快捷键提示与实时 `disabled` 状态）。`PaletteInvoke` 严格校验 `palette_open`、`instanceToken`、`session`、`querySeq`、`query` 与 `baseRevision`，并在执行前权威重算命令权限（`has_tab`/`can_multi`/`can_edit`/`can_full_edit`/`can_reopen`/`can_diff_nav`）：不可用或过期时递增 `palette_reject_count` 并回传 `status: "rejected"`，不触发任何处理器；可用时回传 `accepted`、关闭面板并调用与菜单同源的 `store.PaletteDispatchCommand(cmd_id)`。
- **快速打开（`filterMode: "provided"`）**：按规范化路径去重合并三组条目——已打开标签（脏页前置 `● `、`id="tab:<idx>"`）、`recents` MRU 最近文件（`id="path:<abs>"`）、以及 `GET /api/quick_open_files` 工作区结果（`id="path:<abs>"`）。同名文件在 `shortcut` 槽显示相对目录并在 `label` 追加 ` — <dir>`。
- **陈旧结果防护与截断提示**：异步 `.wait` 返回后二次校验 `.palette_open && .palette_mode == "files" && req_session == .palette_session && req_qseq == .palette_query_seq`，防止旧会话/旧序号覆盖新列表；`truncated == true` 时在默认 `slot {}` 显示截断与扫描总数提示。
- **运行期基础设施配合**：`auto-lang` 修复 `expand_store_call_markers` / `expand_event_store_call_markers` 在同级 handler 互调时清空并合并 callee outbound 队列（避免覆盖前序 `queryChanged` 等外部事件）；`auto-ui` `step_package_lane` 在 `replay.replayed > 0 && replay.states.is_none()` 时仍同步 `front.package_frames[instance]` 并标记 `worker_pending`，消除在途根转发导致的 `widget-event-stale`。

## 当前文件符号与统一导航历史契约（PLAN-039 / M7，SD-02）

> 来源：PLAN-039（`auto-ui @ dc337fd21`、`auto-edit @ 3e365e3`）。验收：
> `specs/auto-edit/tests/m7_symbols_navigation.py`（`av/rs × merged/split` 四格 core 全过，
> `av/merged full` 7/7 通过）。

- **宿主协议（`code_editor_search`）**：新增 `symbols`、`capture_location` 与 `navigate_to` 三个动作，并在 `goto` 返回中向后兼容增补 `byte_offset`/`scroll_line`/`scroll_y`/`anchor_text`/`units`。全部坐标统一使用 `line_1_unicode_scalar_col_1_utf8_byte`（1 基行、1 基 Unicode 标量列、0 基 UTF-8 字节偏移），并提供 `utf16_col_to_scalar_col` / `scalar_col_to_utf16_col` 双向换算。绝不自动拉起外部 LSP 进程。
- **符号来源与提取**：分页或 `>= 50 MiB` 文档返回 `source: "none", symbols: []`。优先复用已加载 `ape_outline_json()`（`source: "ape"`），否则按语言/后缀执行进程内内置结构提取（`source: "builtin"`：AutoLang、Rust、Python、JS/TS、Markdown、JSON、TOML）；纯文本/无符号返回 `source: "none"` 并提示可用 `Ctrl+G`。
- **重定位、展开与只读保障**：`navigate_to` 校验 `(doc_id, gen)`；修订变更时按 `anchor_text` / `symbol_name` 就近重定位；找不到且 `require_relocate: true` 时拒绝（`stale_unrelocatable`）且不破坏光标与历史。成功时自动展开覆盖折叠（报告 `unfolded` 并刷新 `fold_hidden`）、滚入视口，保持零编辑零脏态。`EditorKey::Enter` 分支补 `bump_after_edit()`，保证回车换行递增文档修订。
- **符号面板与双挂载**：`PaletteOpenSymbols` 复用 `CommandPalette`（`palette_mode: "symbols"`, `palette_filter_mode: "local"`），同名符号追加容器与行号消歧，嵌套符号按 `depth` 缩进。`app.at` 按 `palette_mode == "commands"` 与 `!= "commands"` 互斥条件挂载两个 `CommandPalette`，分别绑定 `PaletteInvoke`（39 条命令）与 `PaletteInvokeNav`（`files`/`symbols`），消除导航调用首帧懒编译 33 条命令分支的开销。`symbols` 跳转同步提交 `NavCommitHistory("jump")`，避免立即按 `Alt+ArrowLeft` 时竞态。
- **统一导航历史栈**：`nav_back` / `nav_forward` 上限各 100，通过 `NavCaptureCurrent` / `NavExecuteJump` / `NavCommitHistory` / `NavPendingTick` 串联 7 个显式跳转入口（`PaletteInvokeNav(symbols)`、`PaletteInvokeNav(files)`、`GotoConfirm`、`OutlineJump`、`FifResultClick`、`TaskProblemJump`、`DiffEditOpen`）。取消、`Escape`、失败跳转与普通光标移动不入栈；新跳转清空前进栈；已关闭目标经 `OpenPath` 懒开后落点；磁盘已删除目标返回 `nav_last_status = "missing"` 且不损坏当前位置。

## 行编辑与代码结构操作契约（PLAN-040 / M7，SD-02）

> 来源：PLAN-040（`auto-ui @ 4ef403946`、`auto-edit @ 68c14f9`）。
> 验收：`specs/auto-edit/tests/m7_line_editing_structure.py`（`av/rs × merged/split`
> 四格 `core` 全过，`av/merged full` 7/7 通过）。

- **宿主协议（`code_editor_search`）**：新增 `line_edit`、`bracket_match` 与 `fold_at_cursor` 三个动作（零 `auto-lang` 源码变更，`AV` 与 `A2R` 同源）。坐标统一 `line_1_unicode_scalar_col_1_utf8_byte`。
- **`line_edit`（单事务撤销与字节保真）**：拒只读（`readonly`）、分页（`paged_unsupported`）与 `>= 52,428,800` B（`protected_large`）。支持 `toggle_comment`/`indent`/`outdent`/`move_up`/`move_down`/`duplicate_down`；多行选区末端在 `col == 0` 时不纳入末行；保留选区方向与混合缩进/CRLF/EOF 无换行。`toggle_comment`/`indent`/`outdent` 在单一 `start_change()..finish_change()` 事务内逐行原地编辑前缀以保持 `\r\n` 在单步撤销后完整复原；`move_up`/`move_down`/`duplicate_down` 经单次 `apply_span_edit` 提交。不调用 `mark_external_dirty()`。
- **行注释语言启用规则**：`//` 仅对 `auto`/`rust`/`javascript`/`typescript` 启用，`#` 仅对 `python`/`ape:.py`/`toml`/`ape:.toml` 启用；纯文本、JSON、Markdown、大文件、只读/锁定与零标签下 `can_comment_active = false`，应用层拦截且宿主直接调用亦以 `comment_unsupported` 拒绝。
- **`bracket_match`（只读跳转）**：支持 `()`、`[]`、`{}`；代码语言走 `mode: "syntax"` 跳过注释与字符串（含 Python 三引号、Rust 原始字符串与生命周期、JS 模板字符串），纯文本走 `mode: "text"` 回退。自动展开覆盖折叠并滚入视口，零脏态且经 `NavCaptureCurrent`/`NavCommitHistory("jump")` 接入统一导航历史栈。
- **`fold_at_cursor`、`ActFold` 兼容与查找展开刷新**：`fold`/`unfold`/`toggle` 按 `FoldMap::innermost_region_containing(line)` 定位最内层区域且零脏态。`ActFold`（`view.fold` /「折叠切换」）改调 `fold_at_cursor(op: "toggle", allow_line2_fallback: true)` 保持既有测试兼容。`FindApplyResponse` 在活动文档且 `.fold_hidden > 0` 时刷新 `.fold_hidden`。
- **Store 状态与队列化派发**：新增 `can_comment_active`、`struct_last_{status,code,mode,op}` 与 `StructOp(op str)`；`SyncByteMeta` 实时重算 `can_comment_active`。命令面板新增的 9 条命令经 `.nav_queued_action = "struct:<op>"` 入队由 `NavPendingTick` 消费（`let sop str = act.substr(7, act.len() - 7); store.StructOp(sop)`），避免 `PaletteInvoke` MIR 膨胀；`.StructOp` 内拒绝分支使用独立 `if st == "rejected"`（规避 `ace_source_prep.rs` `parse_block_form` 对 `} else if` 的整块未切分）。

## 多光标与矩形选区契约（PLAN-042 / M7，SD-02）

> 来源：PLAN-042（`auto-ui @ bb5bd74ec`、`auto-edit @ 2e38ea5`、`auto-lang @ 65a33ebc6a` 零源码变更）。
> 验收：`specs/auto-edit/tests/m7_multi_cursor.py`（`av/rs × merged/split` 四格 `core` 5/5×4 全过，`av/merged full` 7/7 通过）。

- **每视图独立状态（`core/multi_cursor.rs`）**：`MultiCursorState` 按视图保存次选区 `secondary`、视觉列锚点/端点 `column_anchor` / `column_head` 及单步撤销/重做元数据（`undo_meta` / `redo_meta`，上限 256，仅存选区与起止行号及每行 1 字节 EOL 编码 `0=LF / 1=CRLF / 2=CR`）。`normalize_selections` 钳位至 UTF-8 字符边界、按 `(start, end)` 排序并合并重叠/重复选区与相同光标。
- **视觉列矩形选区**：`char_display_width`、`line_byte_to_vcol` 与 `vcol_to_line_byte` 精确处理 Tab 制表位（`tab_width`）、CJK/东亚宽字符与 Emoji（宽 2）、组合/零宽字符（宽 0）以及短行钳位至行尾，绝不拆分 UTF-8 字节或 CRLF。
- **宿主协议（`code_editor_search`）**：新增 `mc_add_next`、`mc_select_all`（上限 10,000，实测支持 257 处）、`mc_add_above`、`mc_add_below`、`mc_col_up`/`down`/`left`/`right`、`mc_column_select`、`mc_exit`、`mc_state`。`probe` 输出 `cursor_count` 与前 32 项 `selections`（`{line, col, anchor, head}`）。
- **单事务原子批量编辑与行尾保真**：`apply_multi_edits` 统一校验全部选区后以单一外包区间 `[first_start, last_end)` 执行单次 `start_change()..finish_change()`、单次 Rope `replace_bytes`、单次版本递增与单次 `notify_shared_edit(..., fs)`，形成**单个撤销/重做步骤**。`apply_buf` 与单视图 `undo`/`redo` 的 `restore_history_endings` 恢复缓冲区的精确 `LineEnding`，防止 `cosmic_text::Editor` 重放时丢失 `\r\n`。
- **多行粘贴与行编辑联动**：多行粘贴在 `lines.len() == cursor_count && lines.len() > 1` 时按行一一分发，否则整段复用插入所有光标处。`structure.rs::execute_line_edit` 通过 `selected_line_indices` 收集全部选区覆盖行，支持多光标 `toggle_comment`/`indent`/`outdent`。
- **与 `SharedDoc` 协作**：兄弟视图仅同步正文变化并调用 `remap_secondary_after_edit` 重定位自身次光标（不复制源视图的光标数）；跨视图单步 `Ctrl+Z` 回退整批多光标修改。
- **应用层状态**：`editor_store.at` 新增 `cursor_count`、`mc_last_{op,status,code}` 与单一参数化 `.McOp(op str)`（路由至 `.active_view_key`，切页/清零标签/切换共享焦点时同步更新）；`status_bar.at` 在 `.store.cursor_count > 1` 时显示 `"${.store.cursor_count} 光标"`。

## 双栏编辑组模型、焦点不变量与会话恢复契约（PLAN-043 / M7，SD-02）

> 来源：PLAN-043（`auto-ui @ b3f49d8cc`、`auto-edit @ 0462c63`、`auto-lang @ 65a33ebc6a` 零源码变更）。
> 验收：`specs/auto-edit/tests/m7_dual_pane_session.py`（`av/merged full` 7/7，`av/rs × merged/split` 四格 `core` 5/5×4 全过）。

- **原生根视图双栏布局与单一真实文档表**：不用 `DockLayout` 包裹编辑器（规避 Plan 449 快照不可见与动态标签限制）。`.tabs` 保持唯一真实文档表；`left_docs: []int` / `right_docs: []int` 维护左右组归属（使用 `[]int` 以满足 `typecheck.rs` 静态相等校验）；`right_views` 保存共享副视图记录 `{doc_id, gen, view_key, view_id, doc_key, cline, ccol}`（字段读回均用 `??` 兜底）；`left_tab_items` / `right_tab_items` 预计算每栏标签文本与样式（纯函数 `pane_tab_style`）。`status_bar.at` 在 `.store.pane_label != ""` 时显示 `"左栏"` / `"右栏"`。
- **比例布局与共享辅助函数**：`split_ratio` 范围 `30..=70`（步进 `10`）；`SyncSplitLayout` 产出 `split_left_style = "w-N/10 h-full"` 与 `split_right_style = "w-(10-N)/10 h-full"`，经 `style_iced_adapter.rs` 映射为 `IcedSize::FillPortion`。纯函数 `detect_doc_lang(manual_lang, path)` 统一左右栏语言映射；`SyncPaneTabs` 自 `SyncPaneViews` 拆出，使布局/视图绑定与标签条重建解耦。
- **焦点不变量与 `SyncActiveViewKey` 单栏修复**：`.tab` 恒为焦点栏活动文档索引；`SyncActiveViewKey` 在双栏右焦点下取 `.shared_view_key`，在双栏左焦点下取 `.left_active_key`，在单栏（`!.split_open`）下恒取 `.active_key`（`ActivateAt` 同步刷新 `.left_active_key`，避免切页后单栏残留旧键导致 `document identity mismatch` 或符号查询错文档）。
- **`right_cb_token`（PLAN-041 兼容）**：右栏绑定 `oninput: .SharedSrcChanged(.store.right_cb_token)` 与 `oncursor: .SharedCursorMoved(.store.right_cb_token)`；活动右栏文档共享时取 `rv.view_id`（`> 0`），独占时取 `-doc_id`（`< 0`）。`SharedSrcChanged(tok)` / `SharedCursorMoved(tok)` 仅接受 `tok != 0 && tok == .right_cb_token`，确保旧 `view_id` 回调持续被丢弃。
- **`SplitOp(op)` 统一收口与 MIR 预算**：支持 `focus_left`、`focus_right`、`move_right`、`move_left`、`widen_left`、`widen_right`、`reset_ratio`、`merge`、`close_left_active`。`move_right` 在单栏下直接检查 `.tabs.len() <= 1`（单标签转共享视图，多标签从 `.tabs` 构造 `nleft` 并移出当前标签至右栏）。所有分支收敛为单尾 `do_layout`/`do_sync`/`do_focus`/`do_cursor`/`do_mc`/`do_save`（将 `store.*()` 调用由 29 处压缩至 8 处），保持低于 `65536` MIR table entries 预算。
- **会话持久化与向后兼容恢复**：`SessionSave` 在 `auto-edit-session.json` 增写 `split: {open, ratio, active_pane, left, left_active, left_line, left_col, right, right_active, right_line, right_col}`（旧版无 `split` 字段仍正常按单栏恢复）。`LoadWorkspace` 在 `RestoreDrafts()` 后读回 `split`（`try` 块解析，缺席或任一栏无有效文件则安全回退单栏），于 `RunPendingLoad` 串联装载双栏活动文档并在就绪后按栏恢复光标与焦点。
