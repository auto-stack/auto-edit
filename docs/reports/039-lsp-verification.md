# PLAN-039 本地导航与外部 LSP 实窗验证 · Linux aarch64

[计划 V-06～V-08](../plans/039-ape-autoparser-default.md) 在 Linux 实窗仍有未通过项。V-06 在 `7b40e591` 上跳到远端行时视口未跟随，修订包 `98d71777` 的四组实窗均能看到目标。V-07、V-08 在 `7b40e591` 解压程序上首轮 **9/11 通过**。真实主链的功能断言通过，但超过单例 10 秒上限。普通请求挂起时有一次未观察到输入，原命令复跑通过。保留两次失败，不能据此判定全部验收通过。

## 环境与证据

证据根目录 `A=plan-artifacts/edit-039/work`。从 `$A/final/payload/auto-edit` 启动 Iced 实窗，每例独立 Xvfb 和端口。使用已有的隔离测试用户和引擎缓存。通过 XTest 输入，按实窗按钮文字触发 MCP 操作，再核对截图、文档状态、磁盘内容、`strace` 进程轨迹和 `/proc`。每例证据在 `$A/zip-lsp-1/<下表目录>/`，包含 `case.json`、`exec.log` 和 PNG。首轮脚本版本为 AutoEdit `f1c1215`。

| 输入 | SHA-256 |
|---|---|
| $A/final/payload/auto-edit | `7b40e5914d4f8f8981381007fea76d8a31720c2fa003126b502d90acd9919ecf` |
| 外置 auto-lsp | `4b65beb13192d2b97854db357bf1d9bff01132c776907bfa81111ea1755582f3` |
| auto-ape | `37cc8c4b6021e4ca862f852e7aa8835db64cbec5f60dd21983898c9738e97b06` |

`auto-ape` 用临时测试密钥签名、安装并授权 `autoedit.auto-lang-dev`，已授予 `process.lsp`。服务器与语言包分开提供。仅 `hung`、`blocked`、`crash`、`stale` 使用故障替身。

## V-07、V-08 结果

表内耗时取脚本 `seconds`，含启动、实窗交互和清理。首轮合计 68.488 秒，含复跑共 76.415 秒。外层 `/usr/bin/time` 分别为 69.72 和 77.77 秒。

| 证据目录 | 秒 | 结果及观察 |
|---|---:|---|
| `real-uo6o2g7i` | 10.655 | **超时**。打开、输入、保存、符号、定义、拒绝格式化及点击启用均未创建服务。首个显式请求才启动 PID 1671288，握手、符号、引用、停用与回收通过 |
| `restart-v2xpo5q5` | 4.201 | 复用上一例配置和恢复目录，默认关闭，本地大纲可用，零启动 |
| `workspace-awd1k5vf` | 6.002 | 从文件树经符号链接进入真实根目录 B，无授权，走本地大纲。返回 A 复用 PID 1673822 |
| `missing-tka0gwdv` | 4.654 | 找不到程序，输入与撤销有效，本地大纲恢复，格式化未写入 |
| `readonly-ns74jx3f` | 4.904 | 外部服务就绪前后均拒绝格式化，版本及磁盘内容不变 |
| `stale-k_9mtfeb` | 4.812 | 接收格式化请求后输入并撤销，再放行旧回复。版本只增加两次，未应用过期编辑 |
| `blocked-mk1bqxz9` | 10.300 | **失败**。收到符号请求后挂起，约 3.025 秒后终止并回收。已发送空格但 `edits=0`，未确认编辑，原因未定 |
| `hung-nfa8amht` | 8.027 | 初始化超时，输入和撤销有效，回收后使用本地大纲，格式化无写入 |
| `crash-88q289_7` | 4.798 | 服务退出，输入和撤销有效，回收后使用本地大纲，无重启 |
| `denied-8__qqlo6` | 4.634 | 撤掉包权限后启用被拒，零启动，输入和撤销有效 |
| `revoke-m33g5qnw` | 5.500 | 运行时撤权，PID 1676737 被回收，恢复本地大纲 |
| `blocked-nn15h4m0` | 7.928 | 同命令复跑通过。挂起期间输入与撤销有效，超时后回收，恢复本地大纲，格式化无写入 |

主链中本地定义从第 5 行调用处跳到第 1 行第 4 列。真实进程工作目录为 `workspace A`，符号 `helper` 和 `caller` 的零基坐标分别为 (0, 3) 和 (3, 3)，同一进程返回两条引用，URI 含 `workspace%20A`。首屏、编辑、保存、定义、就绪、复用和停用各次绘制来源均为 `apg_cst`。停用时进程轨迹有 `SIGKILL` 和 `wait4` 回收记录。

上表只覆盖 Linux 和 Auto 示例。未在每个故障下重复验证跳转，也未覆盖 Windows、全语言矩阵或无缓存首开。

## V-07、V-08 复跑

从 AutoEdit 仓库根目录运行[实窗脚本](../../specs/auto-edit/tests/ape_lsp_optin_e2e.py)。将 `A` 设为上述证据根目录的绝对路径。需 Python 3.11 以上、Pillow、psutil、python-xlib、Xvfb、strace。下例按本机 CPU 范围运行。准备阶段只执行一次，独立目录首次运行包含冷启动成本。`--trace-all` 延长采证窗口，单例超过 10 秒仍返回失败。

```bash
root="$(mktemp -d)/profile"
run_lsp_case() {
  /usr/bin/time -f 'wrapper=%e exit=%x' taskset -c 15-19 python3 -B \
    specs/auto-edit/tests/ape_lsp_optin_e2e.py --artifacts "$root" \
    --ape "$A/target/debug/auto-ape" --lsp "$A/target/debug/auto-lsp" \
    --binary "$A/final/payload/auto-edit" --trace-all --case "$1"
}
run_lsp_case prepare || exit 1
failures=0
for name in real restart workspace missing readonly stale blocked hung crash denied revoke
do
  run_lsp_case "$name" || failures=$((failures + 1))
done
test "$failures" -eq 0
```

## V-06 本地跨文件导航

使用 [f1066fc 的导航脚本](../../specs/auto-edit/tests/ape_local_navigation_e2e.py) 和 `7b40e591`。启动目录为独立的 `launcher`，工程 A 与 B 都有 `lib.py` 声明 `helper`。A 内单定义应自动跳转，同名用例增加 `alpha.py` 并点击第二个候选。每例都从新的 `main.py` 打开，从未打开过目标。证据在 `$A/zip-nav-1/<下表目录>/`。

| 证据目录 | 目标 | 秒 | 结果 |
|---|---|---:|---|
| `unique-o7k2cm2x` | 单定义 11:5 | 4.723 | 通过，目标在绘制区间内 |
| `duplicate-a0aom6sn` | 同名第二项 11:5 | 5.517 | 通过，选中 A 的 lib.py |
| `duplicate-2mec7xt2` | 同名第二项 71:5 | 12.683 | **失败**，视口仍在第 1～36 行 |
| `unique-a4v_wjjq` | 单定义 71:5 | 12.708 | **失败**，视口仍在第 1～36 行 |

四例都显示 `function helper()`，引用含本文件 3:5 和带中文、emoji 的 CRLF 行 4:19，以及 A 中的对应声明。没有工程 B 的结果或外部服务进程。新标签路径和光标正确，大纲记录 `Box` 为一级、`method` 为二级。远端两例中，`end.png` 底部显示 71:5，但仍绘制文件开头。等待 7 秒后 `case.json` 的 `last_paint` 仍为 `apg_cst` 的零基区间 `[0, 36)`，目标行 70 不可见。该失败与是否存在同名项无关。

复跑时将 `--case` 换成 `unique` 测单定义，`--line 11` 测短文件对照。每次调用在同一隔离测试用户下创建全新样本工程和 Xvfb。

```bash
python3 -B specs/auto-edit/tests/ape_local_navigation_e2e.py \
  --binary "$A/final/payload/auto-edit" --artifacts "$A/v06-rerun" \
  --case duplicate --line 71 --trace-all
```

## 只读保护修订包上的 V-07 复验

`$A/readonly/payload/auto-edit` 的 SHA-256 为 `a5386095b9724bc4d4011e35e64b45bfe21d8623c343e1ae5b45291e2713d3ea`。用 `f1066fc` 的脚本在同一测试用户上复验，替换上方命令中的 `--binary`，按顺序运行 `real` 和 `restart`。证据仍在 `$A/zip-lsp-1/`。

- `real-kasjdu59` 通过全部功能断言。启用前零启动，PID 1697497 完成真实符号与引用，关闭后回收。耗时 **10.568 秒，超出 10 秒**。
- `restart-1b79v6i0` 复用上例恢复目录，4.179 秒通过，默认关闭且无进程。

## 视口修订包上的 V-06、V-07 复验

`$A/jump/payload/auto-edit` 的 SHA-256 为 `98d7177726962917e81697c85518e73bd6e4559aa2b450aa22e7eab428b6833c`。将上文两组复跑命令的 `--binary` 替换为此路径。证据保留原目录，未覆盖前两版。

### V-06 本地导航

复核 `$A/nav-jump/` 中的实窗记录。四组功能断言均通过，远端光标 71:5 对应零基行 70，已位于 `apg_cst` 的绘制区间 `[41, 77)`。四份目标文档均为版本 1。

| 证据目录 | 目标 | 秒 | 结论 |
|---|---|---:|---|
| `duplicate-vg1dhra4` | 同名第二项 71:5 | 29.090 | 无缓存首开，**超过 10 秒** |
| `unique-k4wublga` | 单定义 71:5 | 6.174 | 通过 |
| `duplicate-gy2qyju6` | 同名第二项 11:5 | 6.158 | 通过 |
| `unique-6hjwiioq` | 单定义 11:5 | 5.901 | 通过 |

### V-07 真实服务器

用 `ca16694` 的脚本在已有隔离配置上运行。新增版本断言仅允许输入空格改变文档版本。两个证据目录均位于 `$A/zip-lsp-1/`。

- `real-5u3l264v` 的 PID 1728532 在工程 A 完成握手、符号与引用，停用后已回收。首屏版本为 1，编辑后为 2，保存、定义跳转、服务就绪、引用和停用时均保持 2。七次绘制均为 `apg_cst` 且各有 13 个着色片段。功能断言通过，耗时 **10.894 秒，超出 10 秒**，外层为 11.01 秒。
- `restart-mljpusoe` 复用上一例的恢复目录，默认关闭，零启动，4.197 秒通过，外层为 4.31 秒。

### 98d71777 的工作区和故障复验

按上文入口在同一隔离配置上复跑，使用 `jump/payload/auto-edit`。工程切换、程序缺失、只读、过期、请求挂起、初始化挂起、崩溃、拒权、撤权均通过。9/9 在单例时限内，用例耗时合计 50.851 秒，外层合计 51.82 秒。每项的进程、APG 和文档状态见 `zip-lsp-1/<目录>/case.json`，外层日志为 `jump-lsp-<用例>.log`。

| 实窗目录 | 用例秒数 | 外层秒数 |
|---|---:|---:|
| `blocked-j4eargn2` | 7.972 | 8.08 |
| `crash-n40dtc99` | 4.719 | 4.83 |
| `denied-g75wt96l` | 4.475 | 4.59 |
| `hung-rgffdynb` | 7.921 | 8.03 |
| `missing-1hz1e_os` | 4.815 | 4.92 |
| `readonly-3jeut9u2` | 4.926 | 5.03 |
| `revoke-smzet3xo` | 5.532 | 5.64 |
| `stale-4ze965gz` | 4.762 | 4.87 |
| `workspace-hwsyk8x6` | 5.728 | 5.83 |
