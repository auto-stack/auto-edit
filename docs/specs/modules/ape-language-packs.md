# AutoEdit 的 APE 语言包

## 语言和来源

独立程序把签名清单和 23 个包嵌入可执行文件。AutoParser 从 Auto 语言定义构建语法和查询，APE 负责包校验、授权与激活。内置包只含资源且不申请权限。首次使用时按需安装，初始高亮无需联网或启动外部进程。

| 语法 | 匹配方式 |
|---|---|
| Auto | 普通 .at，使用 auto-file-mode |
| AutoUI | .au、front 目录中的 .at，以及前 8 KiB 出现可识别 UI 声明的 .at，使用 age-package |
| Auto 配置 | pac.at 优先，另识别 .autoconfig，使用 config-document 与 auto-config |
| Python、C、C++、Rust、Go、Java、Lua、Shell | .py .pyi .c .h .cpp .cc .cxx .hpp .hh .hxx .rs .go .java .lua .sh .bash |
| TypeScript 和 JavaScript | 同一套语法，分别显示 TypeScript（.ts .tsx）和 JavaScript（.js .jsx） |
| Markdown、AutoDown、HTML、CSS | .md .markdown .ad .html .htm .css |
| JSON、TOML、YAML、SQL | .json .toml .yaml .yml .sql |
| Dockerfile、PyMini、TsMini | Dockerfile、Dockerfile.*、.dockerfile .pym .tsm |

所有包提供高亮和折叠。20 包含 OUT1，15 包含 SYM1，3 包含 INJ1。语法着色不依赖 LSP。能力差异以清单为准。构建、验证与自检命令见[便携版说明](../../../tools/portable/README.md)。

## 目录与操作

Linux 默认目录为 `$XDG_DATA_HOME/AutoEdit/ape/hosts/autoedit`，未设置时使用 `~/.local/share` 下的相同相对目录。Windows 以本地应用数据目录为根。程序不把打开的工程当作信任根。显式设置 `AUTO_APE_ROOT` 会隔离内置语言包，适合验证特定宿主配置。

在 PLUGINS 区打开「语言包市场」。本地侧载需填写已签名 .apepkg 的路径。远端目录由管理员在宿主目录的 `remote_sources.json` 配置，每个源包含标识、优先级、URL、根密钥标识和公钥。来源根与包发布者信任分别校验。默认无远端源，只有用户点击刷新或安装才访问网络。公开地址使用 HTTPS，HTTP 限回环测试。

- 安装或更新使用当前选中源、发布版本和摘要。目录签名、有效期、版本水位、来源绑定和资源校验必须通过。下载限制为 256 KiB。离线或校验失败时保留已激活版本。
- 在已安装列表中，可停用、重新启用、回滚到上一版本。内置覆盖包支持恢复随附版本。独立扩展包可以卸载。停用状态跨重启保留。恢复内置资源和批准权限是不同操作。
- 语法包本身不获得进程权限。外部语言服务还需用户在当前工作区显式启用。详见[服务生命周期](ape-auto-lang-dev.md)。
- 启动时不自动下载更新。当前宿主最多安装 32 个包，23 个内置包全部激活后剩余 9 个位置由其他扩展共享。

## 验证

工作树内的 `specs/auto-edit/tests` 提供语言矩阵、文档边界、外部服务和市场实窗脚本。使用独立数据目录和本地签名夹具。报告应分别列出构建、测试时间与未通过项。可见字形采样与进程记录须和对应程序摘要一起保留。
