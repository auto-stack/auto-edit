# PLAN-039 既有编辑回归 · Linux aarch64

本记录补充 [PLAN-039 §6](../plans/039-ape-autoparser-default.md) 的既有用例复测。**回归未全绿**，不能据此关闭 AC-08。语言切换、会话恢复和查找替换有通过证据。文档只读保护、命令面板和旧 MCP 探针仍有失败或未覆盖项。

## 测试范围与环境

采用 [038 报告](038-m7-command-palette-quick-open-report.md) 的 AV 合并模式命令，在 Linux aarch64 的独立 Xvfb 上启动 Iced 实窗。使用 Python 3.12.3、预构建的 Auto CLI 和 release 版 auto-ui-tool。每组独立复制 spec、stylekit 和测试，包含 tree_bridge.at，分开设置数据目录、临时目录、端口、缓存和 X11 显示。用例执行中未启动编译。本文不涉及 Windows、Rust 生成模式、分离模式或完整的旧 APE 套件。

证据目录为 `plan-artifacts/edit-039/work/regression.vo2iUJ/`，下文路径均相对于此目录。初次复测各组使用相同的开发中源文件快照，各自的 `sources.sha256` 记录详情。修正 MCP 组合键后重新构建工具，再跑 M7 和 M6 语言检查。M6 的 `m6_postrelease/` 另以与候选 `b233f54` 对应的源码复测，校验过 `pac.at` 和整个 `src/`。旧套件启动的是源码实窗，不能代替解压后发行程序的离线验证。

| 工具 | SHA-256 |
|---|---|
| Auto CLI | `512929fb0ebb3f7c09e0521e41bb3be993ace87861ef2d2a0830fdf5fc1f5b52` |
| 初始 auto-ui-tool | `a347577c9e812780e628c9238978e3e6d5d84c00dd79a945c9320b7e6332ad5e` |
| 复测 auto-ui-tool | `49df1580f075883a849104ce8bc1dfb4fefdca29d761a5b7e0448f2c7286200c` |

## 结果

以下命令均在 `specs/auto-edit/tests` 下使用 `python3 -u -B`，附加 `--render av --topology merged --project <spec> --artifacts <独立目录>`。耗时取日志中的整次命令墙钟时间，保留了测试内启动、清理和等待。括号内单项时间来自测试本身。

| 脚本及过滤项 | 结果 | 墙钟 | 证据 |
|---|---|---:|---|
| `m5_document_safety.py --suite core` | 5/6，V-10 失败 | 342.486 s | `m5_document_safety/first/run.log` |
| `m5_document_safety.py --suite core --only V-10` | 复测仍失败 | 201.807 s | `m5_document_safety/run.log` |
| `m6_find_replace.py --suite core` | 6/6 | 104.112 s | `m6_find_replace/artifacts/core_av_merged_20261228-103605.json` |
| `m6_daily_editing.py --suite core` | V-02、V-04 失败，V-06 中止，余下未跑 | 725.716 s | `m6_daily_editing/run.log`、`m6-diagnostics.txt` |
| `m6_daily_editing.py --suite baseline --cases find_and_language` | V-01b 的 18 个路由匹配，单项 51.282 s | 51.691 s | `m6_postrelease/artifacts/baseline_av_merged_20261228-104426.json` |
| `m6_daily_editing.py --suite full --cases v09_manual` | V-09-full 的 6 项检查均匹配，单项 114.150 s | 114.542 s | `m6_postrelease/artifacts/full_av_merged_20261228-104518.json` |
| `m7_command_palette.py --suite core` | 1/5，仅 V-07 通过 | 285.095 s | `m7_command_palette/artifacts/m7_core_av_merged_20261228-104136.json` |

M6 的两个定向检查覆盖既有流程，更新了语言断言。它们的完整执行均超过单项 10 秒，表中只报告功能结果，不作为新增测试耗时达标的依据。V-01b 先打开及查找，再分别验证默认目录和空的隔离插件目录。默认目录中 JSON、Python、Rust、TOML、Markdown、Auto、JavaScript、TypeScript 由 APG 解析，JavaScript 命中 TypeScript 包。未知扩展名和显式隔离根下的九个文件均为纯文本。V-09-full 按顺序检查会话恢复 Markdown、手选 JSON、另存为 .py 保留 JSON、切自动后使用 Python、另存为 .toml 切 TOML、切换到 .txt 恢复纯文本。断言核对当前标题、语言标签、编辑器配置、绘制来源、插件 ID 和代次。

## 失败与重试

- M5 的 C-EMPTY、V-02、V-05、V-07、V-09 通过。V-10 初次出现 WGPU 无效 surface。第二次在 POSIX 设置仅写权限，测试自身无法读取，见 `m5_document_safety/second/run.log`（92.080 s）。恢复文件权限改为读写后，V-10a 仍失败。标记只读后保存未被拒绝，文件内容变成 `beta beta`，标签数由 1 变为 0。V-10b 执行退出后进程以 0 退出，未能完成预期的保留文档检查。
- M6 查找替换首次隔离副本缺少 `tests/fixtures/find/find_basic.txt`，5/6，耗时 113.234 s。补齐夹具后完整重跑，首次日志保存在 `m6_find_replace/first/`。日常编辑的 `autoui_host_diag`、`autoui_code_editor_input` 在当前工具返回 Unknown tool。V-02、V-04 未通过，确认缺探针后中止 V-06，V-08/09 组合用例和 V-11 未覆盖。定向 V-09-full 不能替代该组合用例。
- M6 V-01b 在较早副本亦匹配（`m6_039/run.log`，52.066 s）。V-09-full 首次启动遇到 WGPU 无效 surface，渲染器以 101 退出，确认已无子进程后中止轮询（289.355 s），见 `m6_039_saveas/window-logs/`，随后换独立 X11 显示并以候选源码复测。
- M7 首轮因 MCP 将 Ctrl+Shift+P 送成 Ctrl+P，V-01、V-02 进入快速打开。首轮结果 1/5，250.620 s，日志在 `m7_command_palette/first/`。修复键位转发后，两例均进入命令模式，随后分别在执行换行命令、拒绝伪造的禁用命令时超时。V-03 的旧编辑输入探针不可用。V-05 查询 needle 时后端超过 1,000,000 条指令预算，见 `m7_command_palette/window-logs/`。未放宽全局预算。
- 对候选源码执行 `tools.bench.bench._detector_selftest()` 和 `check_full_read(Path("specs/auto-edit"))`，故意引入违规的自检命中，正式扫描违规数 0，唯一允许项为 `editor_store.at:2614 (EolConvert)`。命令用时 0.081 s，证据在 `../full-read-final.log`。
