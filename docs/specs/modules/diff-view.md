# diff 视图状态面与过渡计算层契约（modules/diff-view）

> 来源：PLAN-011 交付 + src/back/fsys.at `diff_files_json` +
> src/front/{editor_store.at, app.at} diff 段；上限三参数=PLAN-011 §10
> T-00 决策（probe_diff.py 五轮，r5 26/0 绿）。本册=M3 首件新面。
> **替换缝声明**：envelope 契约=计算层↔视图层唯一接口——内核 diff 引擎
> （供料包 docs/upstream/2026-09-diff-engine-supply.md）落地后仅换
> `fsys.diff_files_json` 实现体（Rust 直调或端点转发），envelope/
> 视图/矩阵零改动。
> PLAN-012 追加「目录 diff」节（M3-02——同一视图态族同册归口；
> 来源=PLAN-012 交付 + `diff_dirs_json` + editor_store/app dirs 段 +
> probe_dirdiff.py 27/0 决策，T-00 定案见 §10）。
> PLAN-015 追加「内联视图」节（M3-03——完全体两视图后半；来源=
> PLAN-015 交付 + DiffBuildIrows/DiffToggleView + probe ⑥推导器 58/0
> + smoke P15 四断言族 37/37；envelope/back 零改动=替换缝红利首兑现）。
> PLAN-016 追加「引擎时代与缓冲区比较」节（M3-04——替换缝兑现：fsys
> 双实现体换 native 直调、上限门全套退场、diff_snapshots 缓冲区比较
> v1；来源=PLAN-703 供料包 46efa926a + probe_bufdiff.py 8/0 + 对账
> evidence-p016-recon.json。**上游双缺陷 D-1/D-2 已清偿**
> （2026-09-28 auto-lang PLAN-704 b2f8761e0——rows 流位单源化+anchor
> 单调过滤）：修复轮 golden 重定完成（五简单形 golden 原样恢复=
> 引擎≡过渡参考逐字节全等；big_reorder 按修复后引擎重定=引擎时代
> 换位语义 310/310），缺陷期绊线纪律（同步≠放宽，不 golden 化缺陷
> 输出）执行实录保全在档）。

## envelope 契约（back `diff_files(path_a, path_b, ctx) str`）

GET `/api/diff_files?path_a=..&path_b=..&ctx=..` → JSON 字符串
（标量返回铁律：HTTP 层再包一层 JSON 引号串——merged 直调拿裸串，
单次 `json.to_value` 即解；HTTP 客户端需深解码两层）：

```json
{"hunks":[{"a1,a2,b1,b2"}], "rows":[{12 字段渲染就绪行}],
 "adds":int, "dels":int, "truncated":bool, "degraded":bool, "err":str}
```

- hunks 区间 **0 基半开** `[a1,a2)`，含 ctx 上下文扩张（默认 3，钳位
  文件界）；rows=逐 hunk 展开的渲染就绪行。
- rows 字段：`lo/ro`=1 基行号（**缺席侧 0**）+ `ln/rn`=全行文本 +
  `lk/rk` ∈ {ctx, del, add, ""}（双侧行 lk=del/rk=add；单侧行缺席侧
  空串）+ 三段标记 `lpre/lmid/lpost/rpre/rmid/rpost`（配对行公共前后
  缀裁剪——mid=着重段；ctx 行 lpre=全文本 mid 空；不成对行整行入 mid）。
- `truncated` v1 恒 false（保留字段——渲染截断在 front 侧，见下）；
  `degraded`=中段超上限走整块 replace；`err` 无错=""，错误形
  （缺文件/超限）hunks/rows 为空数组。
- **CR 容忍**：CRLF 行剥尾 `\r`（\r\n 与 \n 等价；与 golden 的
  universal-newlines 参考实现对齐）。
- 已知偏差（golden 集不覆盖 corner）：相邻 hunk 仅因 b 侧间距分组而
  b 窗交叠时，前组 add 行参考实现双渲染、本实现单渲染（视觉=同行只
  画一次）。

## envelope 窗口形（back `diff_files_window` 五参——PLAN-022 SD-02，M4-05）

GET `/api/diff_files_window?path_a=..&path_b=..&ctx=..&rows_offset=..&rows_limit=..`
→ JSON（9921 窗口投影消费[上游 r3 改签]——PLAN-716 组C 交付，上游契约
docs/specs/auto-lang/ui/design/diff-endpoints.md「rows 窗口投影」节）：

```json
{"hunks":[{"a1,a2,b1,b2"}], "rows":[{12 字段——同全量形行形}],
 "adds":int, "dels":int, "rows_total":int, "truncated":bool,
 "degraded":bool, "err":str}
```

- **rows_total**=全量行计数（窗口只影响物化不影响计数）——分页/
  滚动条真源；**hunks/adds/dels 恒全量**（导航域不受窗口影响）。
- **truncated 激活语义**：头部省略（offset>0）与尾部省略（offset+
  返回行数 < rows_total）任一即置位；**9915 全量形 truncated 恒
  false 不变**（默认形零扰动 frozen③——键集 8 字段不增 rows_total，
  probe_diffwin ① 断言在档）。
- **边界形**：offset ≥ rows_total → rows:[]+truncated=true（total>0
  时）；limit 0 → 空+truncated 同语义；跨 hunk 任意切片=全量
  rows[offset..offset+limit] 逐行等价（probe_diffwin ②③ --back 形
  8/8 PASS 在档；VM 轨窗口调用=供⑧ 上游缺口——codegen 裸名臂缺失，
  上游供料档 §8 登记）。
- **判定口径（bench diff_100mb 窗口档，armed PASS 784.8ms 在档
  budgets validity）**：「出结果」语义=全量 hunks/counts/rows_total
  +首窗 rows（rows_limit=600 对齐 front 渲染 cap[PLAN-011]）——BC
  渐进显示同类语义；全量形保留为对照档（kind=full-ref，数字在档
  不删）。
- **front 消费面零改动**：front 仍默认全量形消费（日常文件量级）；
  惰性拉行（滚动按 offset 分页拉取）=UX 后续件——本端点 v1 消费者
  仅 bench/探针。

## 过渡计算定位（朴素分层，非 histogram/patience）

> **【退役·PLAN-016】**本节算法已随引擎时代退役（历史口径保留）：
> `fsys.diff_files_json` 实现体=native `diff_files`（9915）裸名直调
> 纯转发（PLAN-011 替换缝声明兑现），计算层入内核 Rust
> （auto-lang `ui/code_editor/diff/`——histogram+patience 锚点分块，
> 703 SD-02）。DP-200 降级/100k 字符预算/10M VM 步墙=VM 过渡期约束，
> 引擎侧均不存在（refine 恒开）。现行算法契约见尾部「引擎时代」节。

① 公共前后缀行裁剪 → ② 中间区 ≤200 行/侧 **DP-LCS**（O(N·M) 行级，
del 优先确定性回溯）→ ③ 大中段降级**整块 replace**（degraded=true，
视觉=一大段红绿无细粒度——内核引擎清偿后消失）→ ④ replace 区**索引
对齐配对**（i-th del 对 i-th add）+公共前后缀三段标记（全局字符预算
100k，超预算行退化整行 mid=Q-4 已接受形态）→ ⑤ ctx 窗切 hunk
（非 keep 间距 ≤2·ctx 归组）+ rows 流切片摊销展开。
选型依据：.at 无 sort/index_of/hash 原语（native_catalog 实勘）——
O(n²) 排序/hash 类算法出局；单 handler **10M VM steps 硬墙**
（engine.rs:2145，T-00 WARN[budget]×4 实证），全链 ~2.2M steps ✓。
三段数据恒在 envelope 供引擎时代 refine。

## 上限门（~~T-00 §10 保守定参~~ **PLAN-016 起全套退场**）

> **【退役·PLAN-016】**计算域三门（尺寸 1MB/行数 10k/DP 中间区 200）
> 随实现体替换消亡——超限文件**正常出结果**（>10k 行 dels=10493 实
> 证、>1MB 全等对 trim 快路 0 hunk 实证）；degraded **恒 false**
> （引擎时代无降级语义，上游成文）；「等待内核引擎 diff_snapshots
> （架构阻塞）」err 文案族退役（grep 零残留）。
> **保留=渲染 cap 600**（front store 显示域截断+`渲染截断（600）`
> 注记——显示预算，非计算门；015 内联级 600 截断注记并列保留）。

| 门（历史口径） | 值 | 语义 |
|---|---|---|
| 尺寸 | ~~1MB~~（pre-read，fs.metadata） | **已退役**——即时拒防长等（VM 时代） |
| 行数 | ~~10k 行~~（post-split） | **已退役**——拒绝于读后 DP 前（VM 时代） |
| DP 中间区 | ~~200 行/侧~~ | **已退役**——超出降级整块 replace（VM 时代） |
| 渲染 cap | **600 行**（front store 侧） | **保留**——超出截断+truncated 注记（显示域） |

## front 状态面（EditorStore，SD-01 字段清单）

`diff_open/diff_a/diff_b`（开态与路径）、`diff_rows/diff_rows_count/
diff_rows_truncated`（渲染就绪**显示行**——store 侧预变换：`d_lo/
d_ro`=字符串行号缺席侧 ""（视图零条件格式化）+ `lo/ro` 整数（导航
归属判定）+ `sx_ctx/sx_pair/sx_del/sx_add` 形状旗标 + 六段文本字段）、
`diff_hunks/diff_hunk_count/diff_hunk_idx/diff_hunk_pos`（信封净形+
导航位+位次显示串）、`diff_adds/diff_dels/diff_degraded/diff_err`
（计数与边界态）、`diff_scroll`（controller 句柄 "diffctl"）、
`diff_title_a/b`（file_basename 派生）、`diff_bypass_done`（旁路防
重入）、`diff_dbg_ctx/pair/del/add`（形状计数——矩阵断言面）。

## 入口契约

- **手动**：「工具 → 比较文件…」静态 menubar item（010 menubar-content
  四边界内）+ actions `diff.compare`（Ctrl+Alt+D）→ `dialog_open`×2
  （rfd 阻塞式；任一取消=整链零动作 console 记 cancelled）。
- **矩阵旁路**：env `AUTO_DIFF_A/B` 双设 → **Tick 消费自开**（首拍
  一次，`diff_bypass_done` 防重入；desktop open_with ConsumeOpen 先例）。
  menubar 展开项 2044 不进 vtree + 键盘合成 AltGr 疑虑——双双不可作
  矩阵依赖（T-02 实勘）；单边 env 残缺 → console 记录零动作（防矩阵
  悬挂，不回退 dialog）。
- **关闭**：视图 × 按钮 / Esc（action diff.close）→ `DiffClose` 清态，
  tab 集零扰动（编辑区条件面复原）。

## 导航契约（G-4）

`DiffNext/DiffPrev`（F7/Shift+F7+按钮同源）：hunk_idx 推进/回绕 →
`DiffScrollToHunk`：遍历显示行找首条归属当前 hunk 的行（lo-1∈[a1,a2)
或 ro-1∈[b1,b2)）→ `scroll_to(handle,"y",target×24px)`（绝对像素，
T-00③ 实测行高 24.0=content_h÷行数；float 累加规避 int×float 混合
算术）。空 hunk 零动作（AC-04 disabled 语义=无操作——按钮无 enabled
面，handler 守卫达成）。双栏同步=单 scroll-pane 行对齐设计天然成立
（原双独立窗格联动 want 撤销，upstream §14 注记）。

## 视图与快照断言口径（矩阵/探针实证）

- 根视图全幅态 `if .store.diff_open` 条件替换编辑区（console_open
  同款形态；tab 集零扰动）。**2026-10 均一化渲染（BC 对齐形态，
  终稿）**：并排=**单 for 循环零条件分支**——行序还原 envelope 原序，
  BeyondCompare 式逐行对齐（新增/删除块在对侧占空位）。形状差异全部
  store 侧预变换为每行字段（`DiffCompute` 尾段）：`btn_a/btn_b`（编辑
  跳转钮 label，缺席侧=""——handler `lo/ro>0` 守卫=零动作，空槽可点
  无害）+ `nls/nrs`（行号列 style 串）+ `lps/lms/lts/rps/rms/rts`
  （三段 style 串，mid=amber 着重）。`style: "${r.*}"` 逐字段插值=
  已证面（extract_string_with 与 text 同通道，截图像素实证）。
  动机实录：同循环多兄弟 if 在 vm 轨全分支无条件渲染、else 链仅首
  分支渲染、原生轨 iced 线程挂起——多分支循环体=平台损坏面（上游
  债务 want=语义修复）；单 if/循环曾=唯一实证形（四循环按形状分组=
  行序脱钩），均一零-if 形态绕过该面且行序完整。行结构：**gutter
  收敛为纯行号双列**（`A:/B:` 行级编辑钮 2026-10-11 用户裁定退役——
  色块行号已承载形状信息，VSCode/BC gutter 无钮对齐；`DiffRowEditA/
  B`/`DiffIRowEditA/B` msg+handler+薄委托同步移除，T15.20c 转为退役
  断言；行级 btn 字段留 store 数据面不渲染）+ 左右 flex-1 单元格
  （`pl-1` 分隔；**色块落单元格容器级**——段
  text shrink-0 仅染字形/空段不 paint，BC/VSCode 式整半幅色块=单元格 row
  的 `bg-red-500/30`/`bg-emerald-500/30`（2026-10 二轮用户反馈加重，
  初版 /15 过淡）逐行字段 `lcell/rcell`；单侧行空侧 `bg-muted/40`
  ghost 淡底（VSCode 斜纹占位近似——引擎无斜纹背景图）；行号列**只留字色
  不染底**（带 bg 的 text 走容器包装路径会吞 w-12 宽度类——色块行行号
  盒窄 13px 致 gutter 错位实测，2026-10-11 末轮修复；VSCode 行号亦素底）；行内 mid 段
  `bg-amber-300/25` 底块=VSCode 框选着重等价物）+
  栏间 w-px 分隔线 + scroll-pane 外并排列头。**全文⇄差异窗切换**
  （`diff_full` 旗标+`DiffToggleFull` handler+工具栏双钮：ctx 3↔
  100000 钳文件界=整文件入 envelope——BC 式全量对齐；默认差异窗=
  矩阵面零扰动，切换态 store 保持；全文态 hunk 归一=导航退化预期形）。
  已知边界：**引擎修复史**——font-mono 文本走 Rich 语法高亮臂曾只应用
  字号，`whitespace-nowrap`/`truncate`/宽度/对齐全被忽略（长行折行→行
  高 48px 翻倍→左右栏纵向错位+滚动条高频抖动，2026-10-11 双问题共因
  实锤）；auto-lang L0 fix（25ce68e80，Rich 臂对齐 text 构造链消费
  wrap_none/width/align，日常 5243/5243 绿）后行高恒定 24px、单行裁切。
  **空侧 gutter 固定槽**（2026-10-11 末末轮用户诊断）：单侧行空侧行号
  文本为空时节点零宽坍缩，flex-1 单元格左移吃 gutter 区与邻行错位——
  行号 text 统一包 `container w-12` 固定槽（空内容宽度类仍生效，行头
  占位同款语义）。**上游搬迁适配**：auto-lang 4707b9742（Plan 763）
  将 blueprints 迁至 packages/blueprints——pac.at bps dep 路径同步
  （`auto-lang/blueprints` → `auto-lang/packages/blueprints`；缺失形=
  tree_util 链接失败 App 启动即挂）。**滚动抖动格斗源修复**（auto-lang
  L0 fix 三阶）：滚动控制器 F-4 防御回显曾不分来源地把快照偏移重发
  scroll_to——用户滚轮实测值（on_scroll 读臂）滚动期间天然滞后，回显
  把滞后值强行写回形成「滚轮推进 vs 回显拉回」来回格斗（大幅滚触发/
  反向滚退场/差异区重帧放大滞后窗三规律全吻合）；修法=快照加
  `offset_from_measure` 来源标记——读臂实测值永不回显（注册表即真源），
  仅写臂投影值重建后补发（terminal/015 防御语义保留）。`sx_*` 旗标
  保留=导航/调试计数面。
- **PLAN-017 badge 探针编辑器圈定修正**：`code_editor` 的 style 被
  iced 渲染层整体丢弃（`AbstractView::CodeEditor { style: _, }`），
  `h-0 w-0` 直挂从未生效、编辑器默认 Fill 吃掉 diff 视图全部剩余
  高度（用户实报+截图实证）——改由外层 `h-0 w-0 overflow-hidden`
  container 包裹圈定零布局面（registry 实化语义不变，badge 链零扰动）。
- **三段=分离 text 节点**：快照断言必须按分离节点口径（如 `"4-changed"`
  单独成节点），拼接串探针（"L4-changed"）=假阳性（T-03 教训入档）。
- for 动态行实例在 a11y 快照中**不携带 style 行**——着色断言归截图/
  人工视觉门（T-15 口径）。
- 模板插值：纯字段已证（`${r.x}`/`${.store.f}`）；**算术插值未证面**
  （曾致视图冻结嫌疑）——位次显示走 store 预计算 `diff_hunk_pos`。

## 目录 diff（PLAN-012 SD-01 追加，M3-02）

### envelope 契约（back `diff_dirs(path_a, path_b) str`）

GET `/api/diff_dirs?path_a=..&path_b=..` → JSON 字符串（标量返回铁律
同上）：

```json
{"entries":[{"rel,str status,size_a,size_b,is_dir,note}],
 "counts":{"same,added,deleted,modified,binary"}, "truncated":bool,
 "err":str}
```

- **左右语义（BC 同款）**：左=path_a=旧（`deleted`=只在左）、右=
  path_b=新（`added`=只在右）。
- **五态分类序**：①存在性（单侧→deleted/added）→②kind 冲突
  （dir↔file→modified）→③**二进制启发式**（size>0 且
  `File.read_text==""`——非法 UTF-8 即二进制近似；**判定域=≤2MB
  全文读**，启发式读与全等比对读共用零双读；>2MB 不读）→④尺寸差
  →⑤≤2MB 全等（`Str ==`）→>2MB 同尺寸=`same`+`note="uncompared"`
  （「同(未比对)」注记态——字节级 hash=上游 want 清偿前形态）。任一
  侧二进制命中→整条 `binary`（尺寸差在 size 列可见；双侧同尺寸二进
  制亦归 binary，未比对语义）。
- `counts` 与 `entries` **同域**（截断后计数=已处理域——AC-03 计数
  一致性）；条目上限 **5000**（超限 `truncated=true` 不静默）。
- 遍历=`fs.list_dir` 递归扁平（search_files 先例）；**skip-list=
  fif_skipped 同语义**（隐藏段/target/node_modules/gen/dist/build/
  __pycache__——Explorer 与 find 口径一致）；rel 统一 `/` 分隔剥根；
  元数据采集 try 包裹（竞态删除跳过条目不炸端点）。**边界：空目录不
  产生条目**（仅经 `is_dir` 条目参与同步；deep 空树不可见——v1 口径）。
- **对齐=长度桶**：rels 按 `len()` 直索引 256 桶+桶内等值扫（.at 无
  sort/hash 原语的面内解）。**桶积护栏 Σk²≤700k**：同长分布过密超
  VM per-handler 10M steps 墙（定标 N=600 单桶 0.40s ✓/N=800 0.94s ✓
  /N=1000 WARN[budget] 死）→ 超限 err 形「对齐超限（同长桶积 >700k
  ……）——等待内核 sort/hash（架构阻塞）」（011 上限门同款；正解=
  sort/hash 原语，upstream §15 want）。
- **错误形**：根缺失 → err 不静默（entries 空数组）；读竞态/锁定
  →端点错误响应（响亮失败，v1 不吞）。

### 同步动作端点（back，PLAN-012 T-02）

- **`sync_copy(src, dst, is_dir) bool`**（POST）：文件=**字节往返**
  `File.read_bytes`→`File.write_bytes`（1005/1006 原生 shim
  Vec<i32>↔VM list 零 VM 步循环）——**fs.copy(1007) 表面被 `copy`
  保留字阻断**（Plan 122 废弃 ParamMode token 词法全局收编，T-00①a
  迷你 app 复现）的替代面；**≤2MB 预算域**（与内容比对同域，超限
  false+front 注记）；目录=`fs.copy_recursive`（嵌套 E2E 实证）。
  **覆盖语义=静默覆盖**（fs::write truncate / copy_recursive 合并
  覆盖，Q-2 定案）——front 确认链管目标存在形。
- **`sync_delete(path, is_dir) bool`**（POST）：文件=`fs.delete`；
  目录=**仅空目录** `fs.remove_dir`（非空原生失败=T-00 护栏实证；
  **递归删除 v1 不提供**——remove_dir_all 在册不暴露）。空路径/
  根路径（`/`、`\`、盘根）/缺失→false（护栏三条；空串在 HTTP 层即
  missing-param 错误包）。bool 返回=动作后 `exists` 磁盘 E2E 终判。
- **安全注记**：①动作仅对已完成一次比对的 entries 态开放（无比对
  无动作）；②破坏性动作（覆盖复制/删除）alert-dialog 确认链；③back
  端点空路径拒绝。**删除域=单侧条目**（deleted 删 A 侧/added 删 B 侧
  ——双侧条目删除不提供，copy 已覆盖同步意图）。

### front 状态面（SD-01 字段追加）

`diff_mode`（契约字段 "file"/"dirs"，矩阵断言面）+ `dir_mode`
（视图旗标——**dir_mode ⟺ diff_open 由 handler 组维护**：dirs 面板
=顶层面板条件、文件 diff 视图增 `!dir_mode` 内卫、编辑区 `!diff_open`
条件零改动）、`dir_from_dirs`（下钻来源门——DiffCompute err/DiffClose
双外科归位点，011 路径零扰动）、`dir_a/dir_b`（输入绑定）、
`dir_entries`（envelope 全量在 store——**过滤=front 纯态零重比**，
AC-03）、五 `dir_n_*` 计数、`dir_truncated/dir_err/dir_has_err`
（err 行视图条件走 bool 旗标——空串比较禁面）、五 `dir_f_*` 过滤钮
旗标、`dir_view/dir_view_count/dir_view_truncated`（过滤投影渲染
就绪行 cap 600：徽标/尺寸串/`[目录]` 标记/未比对注记全 store 预变换）、
`dir_confirm_*`+`dir_pending_*`（确认链冻结意图，op ∈
copy_r/copy_l/del_a/del_b）、`dir_bypass_done`。

### 入口/下钻/刷新协议

- **入口**：「工具 → 比较目录…」静态 menubar item → 双路径输入框+
  比较钮（**v1 无 folder picker**——dialog_open=rfd pick_file 文件
  专用，T-00④ 静态勘定；输入路径=人工面）；矩阵旁路 env
  `AUTO_DIRDIFF_A/B`（Tick 自开臂，011 同款）。
- **下钻（BC 工作流闭环）**：「改」条目点击 → 拼 abs → 011
  `DiffCompute` 复用（diff_mode 切 "file"+并排视图+hunk 导航全套）；
  「返回目录」钮/Esc（dir_from_dirs 门）→ 回目录态 **entries 保留
  不重比**；下钻失败（>1MB 超限/错误形）自动归位目录面板。其余条目
  点击 → OpenPath（fif 先例）。
- **刷新**：同步动作成功 → `DirDiffRefresh` 重调 diff_dirs（磁盘
  E2E 断言面）；过滤态保持（dir_filter 不动，DirApplyFilter 重放）。

### 视图断言口径（T16 实证）

- 行渲染=**五状态五独立 for 循环×单 bool 旗标 if**（011 四循环同款
  规避）；同步动作钮按行形状分布（改/二进=→←、增=←✕、删=→✕、
  同=无钮）。矩阵动作定位=**过滤先行走最小单状态树**（单状态=按钮
  find 唯一）。
- 同步动作走 tmp 生成树（fixtures 保 pristine——008 先例）；
  >2MB 未比对注记=生成式 fixture+快照「未比」断言。

## 内联视图（PLAN-015 SD-01，M3-03）

> 来源：PLAN-015 交付 + editor_store.at DiffBuildIrows/DiffToggleView +
> app.at vmode 条件双视图段 + probe_diff.py ⑥推导器（58/0）+
> smoke_t234 P15 四断言族（37/37）。战略 §2.3「并排+内联两视图」后半
> 落账——**envelope/back 零改动**（替换缝红利首兑现：011 声明的
> 计算层↔视图层唯一接口在本件未破一寸）。

### 投影契约（store 纯派生，派生自 capped diff_rows）

| 源行（diff_rows） | 内联展开 | d_lo/d_ro | pre/mid/post | lo/ro（导航归属） |
|---|---|---|---|---|
| sx_pair（lk=del+rk=add） | **两行：del 先、add 后**（统一 diff 惯例） | del 行=d_lo/""；add 行=""/d_ro | del 行取 l\*；add 行取 r\* | del 行=lo/0；add 行=0/ro |
| sx_ctx | 一行 | 双在 | l\*（信封 ctx 行 lpre=全文本 mid 空） | lo/ro 双在 |
| sx_del（单侧删） | 一行 | d_lo/"" | l\* | lo/0 |
| sx_add（单侧增） | 一行 | ""/d_ro | r\* | 0/ro |

- irows 记录字段：`d_lo/d_ro`（行号串缺席空串——视图零条件格式化）
  + `pre/mid/post`（三段，mid 着重）+ `lo/ro int` + `ix_ctx/ix_del/
  ix_add` 三形状旗标（**pdel≡del-only、padd≡add-only 渲染同构合形**
  ——三旗标非五）。
- **双 cap 语义**：irows 派生自强截断的 diff_rows（600 信封行），自身
  再独立 cap **600 显示行**（pair 展开最坏 ×2；**拦腰形合法**——pair
  的 del 行入列后 add 行可弃，本件 smoke big_reorder=298 全 pair+1 孤 del
  实证）；注记双列（`渲染截断（600）`信封级 + `内联截断（600）`
  内联级，互斥不抵消）；截断尾 hunk 导航零动作=并排态同语义。
- 状态字段族：`diff_vmode`（契约字段 "side"/"inline"）+ 
  `diff_vmode_inline`（视图旗标，handler 组维护 ⟺ 不变式——dir_mode
  同款）+ `diff_irows/_count/_truncated` + `diff_dbg_ictx/idel/iadd`
  （显示域口径形状计数，矩阵断言面）。

### 切换与生命周期（G-2：纯态零重比）

- handler `DiffToggleView`（action `diff.view-mode` + diff 工具栏钮
  ——bool 旗标双钮形态，钮文「内联」/「并排」随态翻转）：切换=vmode
  翻转 + irows 重建/清空，**零 back 调用零重比**（矩阵断言=envelope
  派生面 diff_dbg_pair/del/add/ctx、diff_hunk_count、adds/dels 切换
  前后逐字段不变）。仅文件 diff 态开放（dir_mode 守卫零动作）。
- 生命周期：**跨 DiffCompute 保持**（重算尾段 vmode=inline 时投影重建
  ——handler 组维护不变式）；**DiffClose 复位 side**+投影清空。

### 导航（irows 域）

DiffScrollToHunk 增 vmode 条件扫描源：inline 态扫 `diff_irows`
（irows 携带 lo/ro 整数，命中式同式 lo-1∈[a1,a2) ∨ ro-1∈[b1,b2)）；
并排态扫 diff_rows。偏移公式共用（行高 24px=h-6 双态同款，T-00③
定标延续）。空 hunk/截断尾零动作守卫不变。

### 视图断言口径（P15 实证）

- 内联态=**单 for 循环零条件分支均一形**（2026-10 与并排同轮改造——
  行序=irows 投影序，pair 展开 del 先 add 后相邻）；形状字段继承
  源行（`btn_a/btn_b/ns/ms/ps/mds/pts`——DiffBuildIrows 推送时从
  diff_rows 新字段继承，缺席侧 btn ""+muted 行号列）。曾试单循环
  if/else 链=vm 轨 else 分支哑火（截图仅剩 del 行实证）、三独立循环=
  形状分组行序脱钩——均一零-if 为终稿（同「视图与快照断言口径」节
  动机实录）。
- 行布局=行号双列继承（缺席空串零宽保列对齐——w-12×2）+单文本列
  三段；着色与并排态同系（del 红/add 绿/ctx 无底色，mid 着重 amber）。
- 矩阵断言面：irows 计数+dbg_i\* 三计数=**golden 推导器**期望
  （probe_diff.py `derive_inline`——与 011 参考实现同源族，纯 python
  先行决策门）；零重比=切换前后 envelope 派生面 state 对照；双 cap=
  big_reorder 现役 fixture（信封 600+内联 600+双注记快照）；着色断言
  归截图/人工视觉门（a11y 快照不携 style 行——T-15 口径延续）。

## 引擎时代与缓冲区比较（PLAN-016 SD-01，M3-04）

> 来源：auto-lang PLAN-703 供料包（delivery 46efa926a，五件 SD 三册
> docs/specs/auto-lang/ui/design/{diff-engine,diff-endpoints,
> rope-subtree-hash}.md）+ 消费侧 probe_bufdiff.py（8/0）+
> probe_diff.py ⑦引擎对账段 + evidence-p016-recon.json。
> **替换缝兑现**：`fsys.diff_files_json`/`fsys.diff_dirs_json` 实现体
> =native 裸名直调纯转发（envelope 契约/视图既有路径/导入名零改动
> ——PLAN-011 声明在本件兑现）；裸名解析落位 fsys.at（模块内无同名
> 本地符号——api.at 契约 fn/editor_store 导入名零歧义，T-00 探针
> 实证绑定 9915/9916/9917）。

### 文件/目录 diff（native 直调语义）

- **envelope 同形面**：12 字段 rows/hunks 0 基半开/ctx 钳 3（上游
  envelope 构建器 `ctx==0→3`，shim 层 `max(0)` 双保险）/CR 容忍/
  universal-newlines 尾空吸收/err 形（「文件不存在: …」/「读取失败:
  …」/「目录不存在: …」，值不 raise）。**degraded/truncated 恒
  false**（引擎时代语义）。
- **目录面语义零漂移**（对账实证）：五态分类序/counts 同域/skip-list
  />2MB 同尺寸 uncompared 注记/cap 5000 全保持；**长度桶对齐+桶积
  700k 护栏退役**（对齐在 Rust 侧——同长巨桶目录正常出结果）；
  **条目序漂移**：引擎每目录排序定序 vs 过渡遍历序——断言面序不
  敏感（T16 组/probe_dirdiff 均按 rel→status 映射消费），零语义差。
- **rows 面规范锚（缺陷已清偿）**：rows 投影语义（逐 hunk 切片无
  重复/变更行必在/域不越 hunk 窗）以 011 过渡参考实现为规范锚。缺陷
  史：上游 D-1（fc/lc 单位错配——变更行丢失/前导 ctx 重复）与 D-2
  （锚集非单调——换位族 counts 错 620/0）曾致 rows 承载面 blocked
  （同步≠放宽纪律执行实录：golden 不 golden 化缺陷输出）；**PLAN-704
  （b2f8761e0）修复后**：四族形状与过渡参考零漂移（golden 原样恢复
  实证）、换位族=引擎时代正确形（big_reorder 310/310 双向对称+rows
  632>600 双 cap 场景保持）、判绿口径恢复 014/015 原集。缺陷期对账
  证据 evidence-p016-recon.json 保全（绊线方法论=漂移再现即 FAIL
  强制重定轮）。

### 缓冲区比较 v1（diff_snapshots 解锁件）

- **back**：第 15 端点 `GET /api/diff_buffers?key_a=..&key_b=..` →
  `fsys.diff_buffers_json` → native `diff_snapshots`（9916）——
  buffer registry 直读，**零全文 VM 往返**（011 边界注记「零全文
  tab 铁律正解」落位）。envelope **净形**：`{hunks:[{a1,a2,b1,b2}],
  rows:[],adds,dels,truncated:false,degraded:false,err}`（rows=文件
  面渲染投影，缓冲区面供 hunk 导航）；缺键 err 形「编辑器不存在: …」。
  键语义=**tab.key**（code_editor 族同形；registry storage_key 前缀
  normalize 上游对齐——T-00 merged 臂 tab-N 逐字面实证）。快照面尾
  行语义=尾空行保留（与文件面吸收语义不同——上游内部行为，按实测
  真值断言）。
- **front 状态面**：`diff_buf_open`（独立面板开关——fif 面板先例，
  与 diff 视图互斥由 handler 组维护：DiffBufOpen 先关 diff 视图、
  DiffOpen/DirDiffOpen 先关本面板）+ `diff_buf_ka/kb/na/nb`（键与
  显示名）+ `diff_buf_ia/ib`（双 tab 序号输入，str 域）+
  `diff_buf_hunks/rows/_count/_adds/_dels/_err/_has_err`（净形+计数
  ——rows=label 预变换渲染行 `L{a1+1}–{a2} ↔ R{b1+1}–{b2}`，模板
  算术插值未证面规避）+ `diff_buf_bypass_done/diff_buf_pend`。
- **handler 族**：`DiffBufOpen`（面板开+默认序号=active 与次 tab；
  <2 tab console 记录面板仍开）/`DiffBufAInput`/`DiffBufBInput`/
  `DiffBufCompute`（to_int 平式解析→1 基序号→0 基下标→键解析；越界/
  空序号 console 记零动作）/`DiffBufRun`（端点消费内部收口——err 形
  不静默）/`DiffBufJump`（hunk 行点击→切 ka 对应 tab+
  `code_editor_set_cursor(ka, a1, 0)`——A 侧首位左锚，014 先例 1 基
  →0 基换算；B 侧跳转=后续件）/`DiffBufClose`（清态+tab 零扰动）/
  `DiffBufBypassTick`。
- **矩阵旁路**：env `AUTO_DIFFBUF_A/B` 双设→Tick 消费（011/012 同款
  消费形）——双路径 `OpenPath`×2 装载成 tab→**跨 Tick 装载等待**
  （`diff_buf_pend`+`tabs[].loaded` 双真门；load_key 单槽协议=**B→A
  固定序轮转**——B 后开占槽先装、A 经激活重排队，序错置互抢槽位
  死锁，首轮烟测实勘）→ `DiffBufRun` 预填；单边残缺 console 记零
  动作（防矩阵悬挂）。
- **视图**：独立面板（BUFDIFF 头+双序号输入+比较钮+双缓冲区名+±
  计数+hunk 数+err 行+净形行按钮列表——裸循环索引载荷
  FifResultClick 已证面）；编辑区条件零改动（面板与编辑器并存，
  跳转切 tab 后编辑器同屏可见）。
- **矩阵断言口径（15.16-15.19）**：旁路自开+装载轮转+净形计数/跳转
  set_cursor 生效（切走再切回 TabActivate SyncCursor 读回——不
  republish on_cursor 契约的读回面，014 18.2 同款）/旁路单边残缺
  （console+零动作）/关闭复原+tab 零扰动。**缺键端点 err 形由
  probe_bufdiff.py 承载**（矩阵 MCP 面不可达裸键——面板序号输入恒
  解析为现存 tab 键）。

## 差异侧编辑回路（PLAN-017 SD-01，M3-05）

> 来源：probe_bufdiff.py ③段（13/0——P1 未实化键否定面/P2 registry
> 卸载存活/P3 隐藏 widget 装载轨形/P4 set_text 内容驱动面）+ 开发期
> E2E 实证（跳转落点/保存重开/badge 生命周期/无关保存零扰动）。纯
> front 件——back 零改动（api.at/fsys.at 零 diff）。战略 §2.3「差异
> 侧直接编辑（编辑后即时重比）」的 **v1 形态=编辑回路闭环**；BC 同款
> 「diff 视图内直接键入（in-place）」=上游混源 rows envelope 缺位，
> 供料 want 登记（供料档 §6.3），不在本件。

### 编辑跳转协议（G-1）

- **入口**：diff 视图头部双侧钮「编辑 A 侧」/「编辑 B 侧」（静态钮
  零字面量实参边界——DirFilter* 拆分先例，双 msg `DiffEditJumpA/B`
  薄委托同核 `DiffEditJumpAt(side)`，目标=当前 hunk 首行 a1/b1）+
  hunk 变更行内联钮（并排态 `DiffRowEditA/B`：pair 行双钮/del 行 A
  钮/add 行 B 钮、ctx 行零钮=T-00 定案变更行域；内联态
  `DiffIRowEditA/B` 投影同构；label 嵌行号 `A:{lo}`/`B:{ro}`——find
  唯一性矩阵锚，1 基→0 基换算 -1）。下钻态（dir_from_dirs）同权。
- **公共核（`DiffEditOpen(path, line0)`）**：目标 tab 查径（path 精确
  匹配→TabActivate 激活[OpenPath 去重语义同源]；未开→OpenPath 新建）
  →装载等待（`diff_edit_pend` 旗标+`tabs[].loaded` 双真门——load_key
  单槽协议 016 旁路 B→A 轮转先例 handler 化，`DiffEditTick` 于
  RunPendingLoad 之后同拍收口落光标 `set_cursor(key, line0, 0)`）；
  tab 中途关闭=清 pend 记录（绝不悬挂）；文件缺失=零动作+旗标回退。
- **跳转即藏视图**：`diff_open=false`（编辑器区还原=装载/编辑 widget
  实化前提——diff 视图条件替换编辑区），rows/vmode/dirs 态原样保留；
  `diff_edit_return` 旗标=保存钩子重开视图面（用户 DiffClose 显式
  清除=放弃重开）。
- **registry 实化边界（T-00③ 勘定）**：diff 视图开态覆盖编辑器区，
  此间经 +/ActOpen 新开的 tab **不实化**（registry 无条目）——装载
  悬置至视图隐藏；对未实化 tab 的 `diff_snapshots` 报缺键 err（badge
  优雅空串）、「保存」链 `code_editor_text` 静默死亡（**011 起既有
  隐患**，矩阵流规避+§10 登记）。registry 条目**卸载存活**（P2——
  曾挂载的 tab 在 diff 视图开态仍可快照/读出）。

### 保存自动重比钩子（G-2）

- **单一挂钩点**：WriteFidelity 两臂（big 直写/normal write_text）
  保存完成位（`dirty=false` 后、console 记录前）调 `DiffSaveHook(i)`
  ——保存失败臂不进（既有错误面不动）。
- **三域分派**：①文件 diff（`tabs[i].path ∈ {diff_a, diff_b}` 精确
  匹配）→`DiffCompute`（envelope 原地刷新/vmode 保持[015 生命周期
  不变式]/导航位既有复位语义）+下钻态 `DirDiffRefresh` 双刷新（012
  同步动作协议复用；DirDiffCompute 成功臂翻回目录面板的既有语义由
  旗标三行复原覆盖=下钻视图保持，失败臂让位归位语义）+视图隐藏态
  （`diff_edit_return`）→重比+视图自动复原（「保存自动重比零手动」
  闭环，console「diff: 已重比（保存触发[——视图复原]）」）；②缓冲区
  面板（`tabs[i].key ∈ {ka, kb}`）→`DiffBufRun`（console「bufdiff:
  已重比（保存触发）」）；③无命中=零动作零 console（矩阵断言面：
  无关保存 console 增量无重比行）。
- **big 直写臂同钩**（同一挂钩点）；大文件实例 UI 卡死回归 blocked
  集（015/016 承接）未清偿——big 变体矩阵注记 blocked 承接，不新增
  硬红。

### 净形 live 预览与 badge（G-3）

- **live 防抖**：内容变更位单行标记 `DiffBufLiveMark(i)`（SrcChanged
  =键入主源；ReplaceAll/EolConvert/Cut/Paste 族=MCP 可驱动内容变更
  面同源——P4 set_text 驱动面同域）→`diff_buf_live_pend` 旗标→
  `DiffBufLiveTick` 单拍合并消费（面板开→DiffBufRun 净形刷新；文件
  diff 开[非目录面板]→badge 重算）。
- **badge（probe 隐藏键轨形——T-00③ 成立随件落）**：`diff-probe-a`
  h-0 实化键随 diff 视图开/关生命周期建/弃；`DiffBadgeRefresh`：
  装载协议②对齐位（set_text("") try）+`code_editor_load_file` 磁盘
  A→`diff_snapshots` vs B 侧脏 tab 缓冲→`diff_badge` 预览串「预览
  +N/-M（未保存）」（diff 视图头部 amber 显示）。门：B 侧未开 tab/
  不脏=清空（磁盘 diff 与主视图同形冗余）；B 侧 big=跳过；A 侧体积
  门 `diff_badge_gate`（DiffCompute 尾一次探测，≥50MB 大文件模式
  阈值跳过 probe 装载成本）。保存后 B 清空=badge 消退（磁盘 diff 归
  主视图）。

### B 侧跳转补全（G-4）

- `DiffBufJump` 单臂退役→`DiffBufJumpA/DiffBufJumpB` 双臂（A=016
  既有语义 ka 激活+a1 锚；B 对称 kb 激活+b1 锚——0 基换算同款；tab
  缺失零动作守卫）。净形行双钮「→A L{a1+1}–{a2}」「→B R{b1+1}–
  {b2}」（d_a/d_b label 预变换——嵌区间唯一性；15.17 期望同步一处：
  全区间单钮→→A 钮，语义不变）。

### 矩阵断言口径（15.20-15.24）

双侧跳转（A 新开/B 菜单重开后新开/行级锚/已开激活——落点读回=切走
切回 SyncCursor 面）/保存自动重比（jump→cut→菜单重开 badge→ReplaceAll
live badge→保存→视图自动重开+vmode 保持+计数变形+重比行+落盘）/
无关保存零扰动（saved 行+console 增量无重比行+重开计数不变）/面板
live 预览（ReplaceAll→防抖单拍净形保存前变化→保存钩子刷新一致）/
B 侧跳转（→B kb 激活+b1 光标读回——label 解析行号真值）。**console
镜像滞后卫生**：`.console` state 相对 handler 执行异步滞后（状态字段
即时、console 行延后到齐——开发期实证）——console 断言一律
`wait_console_line` 轮询式。

## APE Wave VI-A1 扩展消费（PLAN-030 SD-01，2026-12-05）

> 来源：消费 `auto-lang@0e1041e099` / `auto-ui@d13c1cf5`（`PLAN-1239` Wave VI-A1）+
> `specs/auto-edit/plugins/{diff-filters,diff-json-toml}` + `editor_store.at` /
> `app.at` 接线 + `ape_diff_e2e.py`（14/14 PASS）+ `smoke_t234_diff.py`（ALL PASS）。
> 架构锚：[004-ape-diff-extensions.md](../../designs/004-ape-diff-extensions.md) Step 1。

- **双轨隔离消费**：`DiffCompute` 仅在 `AUTO_APE_ROOT != ""` 时走原生 `code_editor_ape_diff`（`9928`）并置 `diff_ape_enabled = true`；未设 `AUTO_APE_ROOT` 时维持既有 `diff_files`（`9915`）直调，非 APE 路径与 `T15/T16` 零回归。
- **独立 APE 次工具栏**：为避免挤压主工具栏导致 600 行截断场景下 `"内联"` / `"×"` 按钮水平溢出，APE 切换按钮（`"原生文本"` / `"语义Diff"`、`"忽略次要"` / `"显示次要"`）、激活徽标（`[语义:...]`、`[规则:...]`）与降级提示（`diff_ape_notice`）收口于 `if .store.diff_ape_enabled` 独立次工具栏（`h-7`）。
- **语义 Provider 原行号回跳**：`DiffEditJumpAt(side)` 仅在 `.diff_active_provider != ""` 时扫描 `.diff_rows` 映射 `orig_lo`/`orig_ro` 落盘原行号（优先变更行）；原生文本 Diff（`diff_active_provider == ""`）保持 `hk.a1`/`hk.b1` 原语义不变。`DiffEditOpen` 与 `DiffEditTick` 落光标时同步刷新 `.line`/`.col` 与 `tabs[].cline/ccol`。
- **次要差异标注与 `F7` 跳过**：`imp == "unimportant"` 的非 ctx 变更行在并排/内联视图采用 `bg-sky-500/15` / `text-sky-300` 弱显；开启 `diff_hide_unimportant` 后后端裁剪纯次要行，`DiffNext`/`DiffPrev` 自动跳过 `h.important == false` 的 hunk。
- **第一方插件包**：
  - `autoedit.diff-filters`（`diff.filter/v1`，`resource`）：`ignore_leading_trailing_ws`、`line_comment_prefixes`（`//`, `#`）、`unimportant_regex`（ISO 时间戳），覆盖 `.at`/`.rs`/`.js`/`.ts`/`.py`/`.toml`/`.txt`/`.log`；
  - `autoedit.diff-json-toml`（`diff.provider/v1`，`source` 编译为 `av.text-entry.str/1` ABC）：支持嵌套 JSON 与分节 TOML 的键序无关规范化及 `orig_line_a/b` 映射，语法错返回 `diagnostics` 触发自动降级原生文本并展示 amber `diff_ape_notice`。

## Typed-Tab 与 ui.editor_tab/v1 CSV/TSV 表格 Diff（PLAN-031，SD-01）

> 来源：消费 `auto-lang@cb2a641719` / `auto-ui@4f78367d`（`PLAN-1241` Wave VI-A2）+
> `specs/auto-edit/plugins/diff-csv-table/` + `editor_store.at` / `app.at` 接线 +
> `ape_editor_tab_e2e.py`（10/10 PASS）+ `ape_diff_e2e.py`（14/14 PASS）。
> 架构锚：[004-ape-diff-extensions.md](../../designs/004-ape-diff-extensions.md) Step 2。

- **Typed-Tab `tabs[]` 均一记录形**：`EditorStore.tabs` 统一携带 `{kind, plugin_tab_id, path_a, path_b, only_diff}`（`kind` ∈ `"file"` | `"plugin_tab"`），所有 `.tabs` 构造/重置点保持同构字段集合以通过 ACE/MIR 类型校验；`OpenPath` 切换回文件页签时显式复位 `active_tab_kind = "file"` 与 `active_plugin_tab_id = ""`。
- **宿主原语与原生 `UiNode::Table` 渲染**：`editor_store.at` 接线 `code_editor_ape_tab_{open,event,close,view}`（`9943..=9946`），将插件响应 JSON 中的 `"view":` 改写为 `"vobj":` 规避 AutoUI `view` 关键字冲突；`app.at` 在 `active_tab_kind == "plugin_tab"` 时切换为主区插件页签视图，渲染工具条（仅看差异开关/刷新）与原生表格行，点击行经 `PluginTabRowClick` 跳转至原文件 `source_line`/`source_line_b` 且保留插件页签不销毁。
- **第一方插件 `autoedit.diff-csv-table`**：位于 `specs/auto-edit/plugins/diff-csv-table/`（`ui.editor_tab/v1`，`payload: "source"`），使用 ACE 安全的字符串切片助手（`lcnt`/`lnth`/`ccnt`/`cnth`，避免 `List<Str>` 视图逃逸）实现 CSV/TSV 列对齐表格 Diff 与 `only_diff` 过滤；缺失行号输出 `"0"` 哨兵值，防止 `skip_serializing_if` 导致前端 `ObjectMissing` 陷阱。
- **ACE 动态 JSON 守卫契约**：`DiffCompute`、`DiffNext`、`DiffPrev` 中对 APE 扩展字段（`active_provider`、`active_filter`、`important_adds`/`dels`、`unimportant_hunks`、`orig_lo`/`orig_ro`、`imp`、`h.important`）按 `.diff_ape_enabled` 门控；`v.ape_notice` 先经 `raw_env.contains("\"ape_notice\":{")` 确认非 `null` 对象后再读 `.degraded`/`.code`/`.message`（规避 `DynTypeMismatch`）；`file_size(.diff_a).await` 提到 `try/catch` 之外，仅在 `raw_fsz.contains("\"size\":")` 时解析 `.size`。

## 保存通知归属与插件页写保护（PLAN-034 / M5，SD-05）

- **按实际保存文档触发**：`DiffSaveHook(i)` 与 `ApeDocDidSaveFor(i)` 仅在受检保存 `status == "ok"` 后按实际保存的标签索引 `i`、路径与版本触发一次；取消、冲突、失败零通知，无关比较不刷新。
- **插件页保护**：`kind == "plugin_tab"` 拒绝 `ActSave` 与文本写入（`EnsureDocOpen`/`SaveToPath` 门控），防止插件页被覆盖为空文本。
