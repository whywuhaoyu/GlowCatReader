# 在 Windows 构建光猫阅读 GlowCat Reader

使用 Windows x64、PowerShell 7、Git、Python 3.12 x64、Node.js 22（含 npm）、Rust stable 的 `x86_64-pc-windows-msvc` 工具链。安装 Visual Studio Build Tools 的「使用 C++ 的桌面开发」和 Windows SDK。运行桌面端需要 Microsoft Edge WebView2 Runtime，浏览器回归测试另需 Microsoft Edge。

## 1. 准备干净的源码和环境

首次构建会下载依赖。请在同一个 PowerShell 7 窗口依次执行。下列命令构建当前 `main`。若要复现正式版本，请在克隆后、安装依赖前检出对应标签，例如 `git switch --detach v0.2.10`。

```powershell
$ErrorActionPreference = 'Stop'
git clone https://github.com/whywuhaoyu/GlowCatReader.git
if ($LASTEXITCODE) { throw '克隆失败' }
Set-Location GlowCatReader
py -3.12 -m venv .venv
if ($LASTEXITCODE) { throw '创建虚拟环境失败' }
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install -r requirements-lock.txt
if ($LASTEXITCODE) { throw '安装 Python 依赖失败' }
& $python -m pip check
if ($LASTEXITCODE) { throw 'Python 依赖检查失败' }
$env:PYTHONUTF8 = "1"
$env:PYTHONPATH = "$PWD\backend"
$env:CARGO_TARGET_DIR = "$PWD\build\cargo"
```

`scripts/demo.py` 和 `examples/media` 提供 6 本在读、6 本想读的书，一部示例漫画和两部写作样稿。项目首页的书房、封面工坊、阅读页和写作页都用这套示例拍摄。正式程序第一次打开为空库。

## 2. 验证并构建

```powershell
& $python -m unittest discover -s tests -v
if ($LASTEXITCODE) { throw 'Python 测试失败' }
cargo test --manifest-path desktop/Cargo.toml --locked --release
if ($LASTEXITCODE) { throw 'Rust 测试失败' }
$lines = & ./scripts/build.ps1 -Python $python
$lines
$line = $lines | Where-Object { $_ -like 'PACKAGE=*' } | Select-Object -Last 1
if (-not $line) { throw '未取得构建目录，请先检查上方的错误' }
$stage = $line.Substring(8)
```

脚本按锁文件安装前端依赖，执行 TypeScript 检查和 Vite 构建，再构建 Rust 窗口、打包 Python 服务、复制许可证。`$stage` 是完整程序目录。只复制 `GlowCatReader.exe` 会导致本机服务无法启动。机器已缓存依赖时，可给 `build.ps1` 加 `-Offline`，此选项只约束 npm 和 Cargo。

## 3. 从空库到真实窗口

先正常退出正在使用的光猫阅读。下列脚本按顺序执行，使用项目 `build` 下的全新目录。桌面窗口检查会拒绝已有的阅读进程或后台服务，以免唤起其他书库。

```powershell
$run = Join-Path "$PWD\build" ([guid]::NewGuid().ToString("N"))
& $python scripts/smoke.py $stage "$run\check"
if ($LASTEXITCODE) { throw '成品服务或浏览器检查失败' }

foreach ($scale in @('1', '1.25', '1.5')) {
    & $python scripts/native_platform_smoke.py $stage "$run\native-$scale" --scale $scale
    if ($LASTEXITCODE) { throw "原生窗口检查失败，缩放 $scale" }
}
```

`smoke.py` 用成品服务检查空库、示例库、阅读和恢复，再正常退出。`native_platform_smoke.py` 用独立 Windows 桌面检查 WebView2 缩放、书页边线、两个离线模拟官网的遮挡和点击归属、返回及关闭。它不改变系统 DPI。另可按[封面工坊验收](docs/封面工坊验收.md)验证装帧。

### 手动打开示例书库

```powershell
& $python scripts/demo.py "$run\demo"
if ($LASTEXITCODE) { throw '创建示例库失败' }
$priorData = $env:INKDESK_DATA
try {
    $env:INKDESK_DATA = "$run\demo"
    $app = Start-Process -FilePath "$stage\GlowCatReader.exe" -WorkingDirectory $stage -PassThru -Wait
    if ($app.ExitCode) { throw "桌面程序退出码 $($app.ExitCode)" }
} finally {
    $env:INKDESK_DATA = $priorData
}
```

从最近页继续阅读，切换主题并核对书页边线。在漫画中跳页、缩放和返回。在写作中保存正文、预览旧稿并放入编辑器。检查文件选择器、最小窗口和退出后的服务状态。关闭演示窗口后，终端恢复之前的数据目录设置。

桌面端验收还应检查两个不同官网的标签切换、隔离和浏览器回退，分别试读一部公开小说与漫画。用 [静态规则示例](docs/网络阅读.md#导入示例)核对导入和检测，再用隔离目录检查备份恢复、重开和停用来源后的离线阅读。常规 CI 不使用网站账号，也不依赖外部内容源可用性。

## 4. 生成发行附件

要生成安装程序，请先安装 NSIS 3 并让 PowerShell 能找到 `makensis.exe`。只制作便携包时可省略 `--makensis` 和路径，跳过下面的安装器检查。

```powershell
git status --short
& $python scripts/package.py $stage "$run\release" --makensis (Get-Command makensis.exe).Source
if ($LASTEXITCODE) { throw '打包失败' }
$release = Join-Path $run 'release'
$sums = @(Get-ChildItem -LiteralPath $release -Filter '*-SHA256SUMS.txt')
if ($sums.Count -ne 1) { throw '需要唯一的校验文件' }
foreach ($line in Get-Content -LiteralPath $sums[0].FullName) {
    if ($line -notmatch '^([0-9a-f]{64})  ([A-Za-z0-9._-]+)$') { throw '校验行格式异常' }
    $file = Join-Path $release $Matches[2]
    if ((Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash -ne $Matches[1]) { throw "摘要不符 $file" }
}
```

生成安装器后，运行静默新装、就地升级、占用和断点恢复检查。不要把正式安装目录作为测试目录。

```powershell
$manifest = @(Get-ChildItem -LiteralPath $release -Filter '*-manifest.json')
if ($manifest.Count -ne 1) { throw '需要唯一的发行清单' }
& $python scripts/installer_smoke.py $manifest[0].FullName "$run\setup-test"
if ($LASTEXITCODE) { throw '安装器检查失败' }
```

从目标提交的干净检出构建，核对版本、源码提交和测试结果后再打包。产物为 Windows x64 安装程序、ZIP 便携包、逐文件清单和 SHA-256 校验文件，文件名均带产品名和版本。安装程序使用已复核的 ZIP 内容。可用 /S /D=绝对路径 静默安装到空目录，静默模式不写开始菜单。打包器逐项复读 ZIP 检查摘要。发行目录中不要放本机 `.env`、数据库、缓存或用户资料。

常规升级前先退出光猫。安装程序先读取当前用户开始菜单的“光猫阅读”快捷方式，缺失时查找同名任务栏快捷方式。确认目标是本机固定磁盘上的 `GlowCatReader.exe` 且配套后端存在后，显示并锁定原目录，点击“安装”即可原位更新，保留原快捷方式。若已有快捷方式无法识别、目录不可用或安装不完整，安装程序会停止并提示检查。请保持主程序路径固定，避免给每个版本创建目录或重新固定任务栏图标。首次安装或两个快捷方式都不存在时默认使用 `%LOCALAPPDATA%\Programs\GlowCatReader`。显式 `/D=` 优先，指向其他目录会另装一份。

## 5. 本地构建与升级检查

- 使用当前安装包时，先从旧版快捷方式属性核对包含 `GlowCatReader.exe` 和 `backend` 的目录。历史 v0.2.1 安装器需要手动选择原目录。
- 完整构建会在程序目录旁保存 `GlowCatReader.build.json`。它记录构建起止提交、工作树、跳过步骤和全部文件摘要。正式打包要求构建起止和当前检出均为同一干净提交，且未跳过前端或桌面构建。仅用于开发的目录不能补写记录充当发行来源。
- 安装器将文件先解压并在目标同卷暂存。切换时先移走旧入口，最后发布新入口。占用或权限错误时先退出应用、检查空间及权限，再在原位置重试。若中途断电，用**同一个安装包**在原目录继续，保留 `.glowcat-upgrade-v1` 供恢复。安装不会清理未列入此次清单的其他文件。
- 本机原生脚本默认使用独立桌面。`--hosted-desktop` 只用于 GitHub 托管的独占 Windows 虚拟机。交互安装、真实快捷方式及系统 DPI 仍需另行验证。发布前请在交互式 Windows 环境中核对同一提交生成的发行包。

## 排查

| 现象 | 检查方法 |
| --- | --- |
| 找不到链接器或 Windows 头文件 | 核对 MSVC x64、C++ 工作负载及 Windows SDK，并重新打开终端 |
| 依赖安装失败 | 核对 Python 版本、处理器架构、锁文件和下载来源。离线缓存缺项时先完成一次正常安装 |
| 测试提示目录已存在 | 新建 `$run`，不要复用旧书库或已生成的发行目录 |
| 启动后界面为空 | 检查 WebView2、完整的 `backend` 目录、数据目录写权限和本机日志 |
| 发行扫描报错 | 按报错文件核对来源和摘要，不要关闭扫描或把整个目录加入例外 |

参见 [Windows CI](.github/workflows/ci.yml)、[贡献约定](CONTRIBUTING.md)和[第三方声明](docs/third-party/README.md)。
