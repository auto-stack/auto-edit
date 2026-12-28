# AutoEdit Windows 桌面发布

在 Rust MSVC 和 Windows SDK 构建机上从仓库根目录运行

```powershell
$env:CARGO_TARGET_DIR = "D:/build/edit/target"
python tools/portable/native/build.py --stack D:/autostack --out D:/build/edit/writer --cache-writer
python tools/portable/native/prepare_program.py D:/build/edit/writer/auto-edit-av-prep.exe D:/build/edit/program
python tools/portable/native/build.py --stack D:/autostack --out D:/build/edit/final --prepared-cache D:/build/edit/program
```

使用同一组 AutoUI 和 AutoLang 源码。构建脚本读取 `specs/auto-edit/pac.at` 的版本与应用模块，链接带 `ace-bridge` 的 AutoUI 运行时，生成 `auto-edit.exe`。发布只取该文件，保留构建用 Git 提交和摘要。不要再取旧版 portable 目录或浏览器产物。

EXE 以内嵌的 AV 模块启动原生 Iced 窗口，文件后端在同一进程工作。启动时为相对导入展开本次运行需要的模块，正常退出时清除私有临时目录。无需 Auto SDK、Rust、Node、WebView 或浏览器。用户数据和工作区独立于临时目录。可通过首个参数打开文件或指定工作区。

默认用 Iced 的 tiny-skia 原生软件渲染。预编译步骤借用桌面测试客户端（Python requests），通过实际文件加载、命令面板、双栏编辑与保存生成受检 AV 程序。预热构建单独使用分批写入，避免大型事件超过 SDK 单批暂存上限。最终 EXE 链接标准运行时，只嵌入编译结果和模块，不包含测试文件、日志或原机器的绝对路径清单。每次发布使用新目录，检查预热日志没有缓存写入失败，最终解压后应命中 Tick 和 ActSave。

验收从空目录运行，检查窗口归属、打开文本、编辑保存、重新打开、命令面板和双栏。若无法启动或核心流程失效，停止发布。
