# AutoEdit 的本地 TOML 高亮包

`plugin.at` 声明 `editor.syntax/v1` 贡献，`syntax.json` 提供首期的全词字面量规则。用 `auto-ape` 构建并安装，随后启动原生 AutoEdit。目录可选择任意本地位置。

```powershell
auto-ape pack plugins/toml/plugin.at plugins/toml/syntax.json D:/ape-toml-v1
$env:AUTO_APE_ROOT = 'D:/ape-local'
auto-ape install $env:AUTO_APE_ROOT D:/ape-toml-v1
auto run -r vm
```

在第二个终端用相同的安装目录运行 `auto-ape status ROOT` 查看索引。更新包后用 `auto-ape update ROOT PACKAGE`，用 `auto-ape rollback ROOT autoedit.toml` 切回前版，或用 `auto-ape uninstall ROOT autoedit.toml` 卸载。打开的文档会重着色。

`highlight.at` 是源码和 ABC 对拍夹具。构建 `auto-ape` 时启用 `av`，构建 `auto-ui-tool` 时启用 `ape-av`。在打包声明中将 `payload` 改成 `source` 可以直接封装此源码。发布 ABC 时先用 `auto-ape compile SOURCE OUTPUT` 生成字节码，再将 `payload` 改成 `abc` 并打包该字节码。两者在同一宿主入口运行。
