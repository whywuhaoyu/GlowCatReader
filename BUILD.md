# 在 Windows 构建光猫阅读 GlowCat Reader

使用 Windows x64、PowerShell 7、Git、Python 3.12 x64、Node.js 22（含 npm）、Rust stable 的 `x86_64-pc-windows-msvc` 工具链。安装 Visual Studio Build Tools 的「使用 C++ 的桌面开发」和 Windows SDK。运行桌面端需要 Microsoft Edge WebView2 Runtime，浏览器回归测试另需 Microsoft Edge。

## 1. 准备干净的源码和环境

首次构建会下载依赖。在仓库根目录的同一个 PowerShell 窗口执行下面的命令。

```powershell
git clone https://github.com/whywuhaoyu/GlowCatReader.git
Set-Location GlowCatReader
py -3.12 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -r requirements-lock.txt
& $python -m pip check
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = "$PWD\backend"
$env:CARGO_TARGET_DIR = "$PWD\build\cargo"
```

演示内容来自 `scripts/demo.py` 和 `examples/media`，包括 6 本在读、6 本想读的书，一部示例漫画和两部写作样稿。主页演示的分类和分组在临时书库里另行整理。首次运行的正式书架为空，本地库与本机模型不参与构建。

## 2. 验证并构建

```powershell
& $python -m unittest discover -s tests -v
cargo test --manifest-path desktop/Cargo.toml --locked --release
$lines = & ./scripts/build.ps1 -Python $python
$lines
$line = $lines | Where-Object { $_ -like 'PACKAGE=*' } | Select-Object -Last 1
if (-not $line) { throw '未取得构建目录，请先检查上方的错误' }
$stage = $line.Substring(8)
```

脚本按锁文件安装前端依赖，执行 TypeScript 检查和 Vite 构建，再构建 Rust 窗口、打包 Python 服务、复制许可证。`$stage` 是完整程序目录。只复制 `GlowCatReader.exe` 会导致本机服务无法启动。机器已缓存依赖时，可给 `build.ps1` 加 `-Offline`，此选项只约束 npm 和 Cargo。

## 3. 从空库到真实窗口

```powershell
$run = Join-Path "$PWD\build" ([guid]::NewGuid().ToString("N"))
& $python scripts/smoke.py $stage "$run\check"
& $python scripts/demo.py "$run\demo"
$env:INKDESK_DATA = "$run\demo"
& "$stage\GlowCatReader.exe"
```

`smoke.py` 会先启动打包后的服务，核对产品、版本、进程和空库，再用单独的演示库在 Edge 中操作页面。最后两行用于人工检查桌面窗口。请先正常退出已打开的光猫阅读，同一标识的第二个进程会唤起原窗口。环境变量只在当前终端及子进程生效。再次测试时重新生成 `$run`。

从最近打开小说，切换黑夜和护眼主题，确认书页边线与排版选项联动。再打开漫画，编辑章节并从历史中恢复。另外检查外部文件选择、最小窗口和退出后的服务状态。浏览器回归不覆盖这些系统交互。

桌面端验收还应检查两个不同官网的标签切换、隔离和浏览器回退，分别试读一部公开小说与漫画。用 [静态规则示例](docs/网络阅读.md#导入示例)核对导入和检测，再用隔离目录检查备份恢复、重开和停用来源后的离线阅读。常规 CI 不使用网站账号，也不依赖外部内容源可用性。

## 4. 生成发行附件

生成安装程序时需另装 NSIS 3 并指定 makensis.exe 的路径。省略 --makensis 时只打包便携版和对应的清单、校验文件。

```powershell
git status --short
& $python scripts/package.py $stage "$run\release" --makensis (Get-Command makensis.exe).Source
Get-FileHash "$run\release\*.zip" -Algorithm SHA256
```

从目标提交的干净检出构建，核对版本、源码提交和测试结果后再打包。产物为 Windows x64 安装程序、ZIP 便携包、逐文件清单和 SHA-256 校验文件，文件名均带产品名和版本。安装程序使用已复核的 ZIP 内容。可用 /S /D=绝对路径 静默安装到空目录，静默模式不写开始菜单。打包器逐项复读 ZIP 检查摘要。发行目录中不要放本机 `.env`、数据库、缓存或用户资料。

常规升级前先退出光猫。安装程序先读取当前用户开始菜单的“光猫阅读”快捷方式，缺失时查找同名任务栏快捷方式。确认目标是本机固定磁盘上的 `GlowCatReader.exe` 且配套后端存在后，显示并锁定原目录，点击“安装”即可原位更新，保留原快捷方式。若已有快捷方式无法识别、目录不可用或安装不完整，安装程序会停止并提示检查。请保持主程序路径固定，避免给每个版本创建目录或重新固定任务栏图标。首次安装或两个快捷方式都不存在时默认使用 `%LOCALAPPDATA%\Programs\GlowCatReader`。显式 `/D=` 优先，指向其他目录会另装一份。

## 5. 本地构建与升级检查

- 已发布的 0.2.1 安装器仍需手动选回旧目录。上节的快捷方式检测适用于当前源码构建的安装器。在旧版快捷方式属性里核对目标，将安装位置选为包含 `GlowCatReader.exe` 和 `backend` 的原目录。
- 完整构建会在程序目录旁保存 `GlowCatReader.build.json`。它记录构建起止提交、工作树、跳过步骤和全部文件摘要。正式打包要求构建起止和当前检出均为同一干净提交，且未跳过前端或桌面构建。仅用于开发的目录不能补写记录充当发行来源。
- 安装器将文件先解压并在目标同卷暂存。切换时先移走旧入口，最后发布新入口。占用或权限错误时先退出应用、检查空间及权限，再在原位置重试。若中途断电，用**同一个安装包**在原目录继续，保留 `.glowcat-upgrade-v1` 供恢复。安装不会清理未列入此次清单的其他文件。
- 本机始终使用新建的独立桌面。Windows CI 仅在 GitHub 托管的独占虚拟机有交互会话时，使用该作业的默认桌面执行 `scripts/native_platform_smoke.py`，检查 WebView2 三档缩放、两个离线网页的可见性和点击归属、返回书架与退出。`scripts/installer_smoke.py` 在全新子目录核对静默新装、升级、占用、断点恢复和拒绝不完整目录。交互安装、真实快捷方式及系统 DPI 仍需另用一次性 Windows 用户验证。无交互桌面时此项明确跳过，不能记作通过。发布前必须在交互式 Windows 桌面对同一提交生成的发行包完成上述原生检查。

## 排查

| 现象 | 检查方法 |
| --- | --- |
| 找不到链接器或 Windows 头文件 | 核对 MSVC x64、C++ 工作负载及 Windows SDK，并重新打开终端 |
| 依赖安装失败 | 核对 Python 版本、处理器架构、锁文件和下载来源。离线缓存缺项时先完成一次正常安装 |
| 测试提示目录已存在 | 为本轮验证创建新的 `$run`，保留之前的结果 |
| 启动后界面为空 | 检查 WebView2、完整的 `backend` 目录、数据目录写权限和本机日志 |
| 发行扫描报错 | 按报错文件核对来源和摘要，不要关闭扫描或把整个目录加入例外 |

参见 [Windows CI](.github/workflows/ci.yml)、[贡献约定](CONTRIBUTING.md)和[第三方声明](docs/third-party/README.md)。
