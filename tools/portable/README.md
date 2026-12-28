# AutoEdit 桌面构建

在同一父目录检出 AutoEdit、AutoUI、AutoLang、AutoParser、AutoWeb 和 AutoDown。构建机需要 Python 3.10+、Rust 工具链及当前平台的 AutoUI 图形依赖。以下命令从 AutoEdit 仓库根目录执行。

## 开发与发布

使用 `python -B tools/portable/build_portable.py --debug` 构建开发版。产物是 Linux 的 `dist/debug/auto-edit` 或 Windows 的 `dist/debug/auto-edit.exe`。支持打开单个文件或工作区目录。无参数时沿用工作区与会话恢复逻辑。运行 `auto-edit --self-check` 可离线检查必需组件和 23 个语言包的摘要。

构建脚本会先准备 AutoParser、APE，再验证语言包。可传 `--parser` 和 `--ape` 复用预编译工具。默认签名使用本次构建专用的临时开发密钥。要复现发布基线，传入托管在仓库外的密钥和发布者名称，或用 `--language-dist` 指向已经签名的目录。脚本会重新验签再嵌入。

```sh
python -B tools/portable/build_portable.py --publisher "$PUBLISHER" --sign-key "$SIGN_KEY"
```

发布版位于 `dist/portable`。保留 50 MiB 单个程序体积检查，超限会保留候选和报告并返回非零状态。首次启动直接运行内置的受检 AV 前后端。程序在私有临时目录中还原原始组件的相对路径，正常退出时清理。语言包直接嵌入程序，无需配置插件路径、安装 Auto CLI 或外部语言服务器。旧版生成 Rust 工程入口为 `--legacy-rust --regen`，仅供独立排查生成器兼容性。

## 验证与本地 AutoPacs 归档

只读测试需要预制的程序和同源基线。将 `AUTOEDIT_TEST_BINARY` 指向程序，`AUTOEDIT_LANGUAGE_DIST` 指向对应目录（默认 `tools/portable/build/language-packs`），运行 `python -B tools/portable/test_embedded_catalog.py`。

AutoPacs 从 `scripts/build-portable-inputs.mjs` 调用构建链。打包阶段只取单个程序，再由 AutoPacs 加入发行清单并验证 ZIP。以下命令要求本机已准备 AutoPacs 的 `pacs-packager`、版本标签与同版本候选，输出目录应当尚未创建。自定义语言目录需同时传给打包命令。

```sh
node scripts/package-portable.mjs --output-dir "$OUT" --commit "$(git rev-parse HEAD)" \
    --tag "$TAG" --packager "$PACS_PACKAGER" --pacs-root ../auto-pacs
```

打包命令仅生成本地候选。解压后在干净的配置目录执行程序自检和 `specs/auto-edit/tests/ape_language_packs_e2e.py --suite release --binary <解压后的程序> --artifacts <新目录>`，检查实际启动、文档绘制与子进程。
