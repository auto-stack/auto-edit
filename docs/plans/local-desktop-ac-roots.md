---
plan_id: LOCAL-EDIT-DESKTOP-ROOTS
status: executing
feature_name: 会话选择合并与正常关窗保存
author: [Codex]
created_at: 2026-12-30
updated_at: 2026-12-30
plan_revision: 1
current_step: 2
total_steps: 3
supersedes_spec_components:
  - docs/specs/modules/editor-store.md
  - docs/specs/00-overview.md
new_spec_components: []
affects:
  - specs/auto-edit
  - tools/bench
---

# AutoEdit 会话持久化

## 目标与范围

用户同意将标签激活带来的重复会话写入合并。采用本机独立工作树
`D:/autostack/.wt/desktop-ac-roots/auto-edit`，分支 `local/desktop-ac-roots`，
基线 `47e6758`。正式项目号待统一分配。本地试验不发布、不合入主线。
配套项目为 LOCAL-LANG-DESKTOP-ROOTS、LOCAL-UI-DESKTOP-ROOTS。

## 设计

将激活来源区分为纯切换与可能改变结构的操作。仅允许已就绪的单栏文件选择在
下个桌面 Tick 合并提交，使用布尔标志存储待办状态，不另存过期快照。结构变更
与退出流程即时处理。正文保存、脏草稿切换备份、外部改动检查和损坏会话隔离
保持独立。规范与异常退出时的边界见 [editor-store](../specs/modules/editor-store.md)。

## 任务与验收

- [x] T-01 区分激活来源，接入 800 ms 定时器和原有同步提交路径。
- [x] T-02 在 AC、A2R 原生程序验证合并、即时结构落盘、正常退出重启、
  脏草稿备份以及写失败后的再次保存。两种实现使用同一份操作序列。
- [ ] T-03 与两个桌面项目一起复核关窗分派、实窗和同源交互计时。

## 本地验证

代码为 `c611e75`。操作探针以同一份生成的 App 连接原有运行库和应用服务。
使用 `python -B tools/bench/session_persistence.py prepare --build <生成目录> --out <新目录>`
单独构建，再用 `python -B tools/bench/session_persistence.py run --out <已准备目录>`
运行。每项使用隔离目录，不读写正式 AppData。保留原始运行记录和编译耗时。


### 2026-12-30 选择合并与数值字段回归

`c611e75` 的选择合并探针在旧版 AC 宿主通过，A2R 首次写入后读取 JSON 失败。
核对旧产物也出现相同故障。动态记录的 cline、ccol 是数字，直接调用 .str()
生成了对 JSON 数字的 as_str()，产生空值。会话构造改为先读取显式 int 局部，
再按整数格式写出。此方式只为 Edit 会话规避该通用生成器问题。源码修复为
`7a4ee35`，两条路径的输入摘要一致。会话格式和版本保持不变。

[实链验证记录](D:/autostack/plan-artifacts/desktop-ac-roots/session/edit-impl/README.md)
包含命令、运行库、原始证据和逐项耗时。六项测试在两条路径各运行一次。
准备耗时 AC 13.92 秒、A2R 58.95 秒。六项执行合计 AC 1.46 秒、A2R 1.13 秒，
最慢单项 0.349 秒。覆盖 99 次快速切换、追加输入、15/16 次桌面定时脉冲、
结构及分屏变更、干净退出后新进程恢复、脏文档草稿、读回失败和恢复。
主动 CloseRequest 和渲染器窗口 X 分开验收。后者由配套桌面工作树覆盖。
未经授权不发布、不合入主线。
