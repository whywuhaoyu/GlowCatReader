[CmdletBinding()]
param(
    [string]$Python = "python",
    [string]$Output = "",
    [switch]$SkipFrontend,
    [switch]$SkipDesktop,
    [switch]$Offline
)
$ErrorActionPreference = "Stop"
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot ".."))
if (-not $Output) { $Output = Join-Path $root "build" }
$Output = [IO.Path]::GetFullPath($Output)
$Python = (Get-Command $Python -ErrorAction Stop).Source
$app = "GlowCatReader"
$server = "glowcatreader-server"
$work = Join-Path $Output ([Guid]::NewGuid().ToString("N"))
$stage = Join-Path $work $app
$null = [IO.Directory]::CreateDirectory($stage)
$previousTarget = $env:CARGO_TARGET_DIR
$previousFlags = $env:RUSTFLAGS
$previousEncoded = $env:CARGO_ENCODED_RUSTFLAGS
$oldPythonUTF8 = $env:PYTHONUTF8

function Assert-DeskBuildStep([string]$Name) {
    if ($LASTEXITCODE -ne 0) { throw "$Name 失败，退出码 $LASTEXITCODE" }
}

Push-Location -LiteralPath $root
try {
    $env:PYTHONUTF8 = "1"
    $recordFlags = @("$root/scripts/build_record.py", $stage, "begin")
    if ($SkipFrontend -or $SkipDesktop) { $recordFlags += "--skipped" }
    & $Python @recordFlags
    Assert-DeskBuildStep '记录构建来源'
    if (-not $SkipFrontend) {
        Push-Location -LiteralPath (Join-Path $root 'frontend')
        try {
            $flags = @('ci', '--no-fund', '--no-audit', '--ignore-scripts')
            if ($Offline) { $flags += '--offline' }
            & npm.cmd @flags
            Assert-DeskBuildStep '安装前端依赖'
            & npm.cmd run build
            Assert-DeskBuildStep '构建界面'
        } finally { Pop-Location }
    }
    if (-not $env:CARGO_TARGET_DIR) { $env:CARGO_TARGET_DIR = Join-Path $Output 'cargo' }
    if (-not $SkipDesktop) {
        # 使用 Cargo 的分隔形式，以兼容本机目录名中的空格。
        $remap = @()
        if ($previousEncoded) { $remap += $previousEncoded.Split([char]31) }
        elseif ($previousFlags) { $remap += $previousFlags.Trim() -split '\s+' }
        $remap += "--remap-path-prefix=$env:USERPROFILE=USER"
        if ($env:CARGO_HOME) { $remap += "--remap-path-prefix=$env:CARGO_HOME=CARGO" }
        $remap += "--remap-path-prefix=$root=PROJECT"
        $remap += "--remap-path-prefix=$Output=BUILD"
        $remap += "--remap-path-prefix=$env:CARGO_TARGET_DIR=TARGET"
        $env:CARGO_ENCODED_RUSTFLAGS = $remap -join [char]31
        $flags = @('build', '--manifest-path', 'desktop/Cargo.toml', '--locked', '--release')
        if ($Offline) { $flags += '--offline' }
        & cargo @flags
        Assert-DeskBuildStep '构建桌面程序'
    }
    $exe = Join-Path $env:CARGO_TARGET_DIR "release/glowcatreader.exe"
    if (-not (Test-Path -LiteralPath $exe -PathType Leaf)) { throw "找不到桌面程序" }
    $front = Join-Path $root 'frontend/dist'
    if (-not (Test-Path -LiteralPath "$front/index.html" -PathType Leaf)) { throw "尚未构建界面" }
    $flags = @(
        '--onedir', '--noupx', '--name', $server,
        '--distpath', "$work/python-dist", '--workpath', "$work/python-work", '--specpath', $work,
        '--paths', "$root/backend", '--add-data', "$front;inkdesk/web",
        '--add-data', "$root/desktop/platforms.json;inkdesk",
        '--collect-all', 'pypdfium2', '--collect-all', 'pypdfium2_raw',
        '--hidden-import', 'uvicorn.logging', '--hidden-import', 'uvicorn.loops.auto',
        '--hidden-import', 'uvicorn.protocols.http.auto', '--hidden-import', 'uvicorn.protocols.websockets.auto',
        '--hidden-import', 'uvicorn.lifespan.on'
    )
    $flags += @('--collect-all', 'lxml', '--hidden-import', 'cssselect')
    & $Python -m PyInstaller @flags "$root/backend/server.py"
    Assert-DeskBuildStep '打包本机服务'
    Copy-Item -LiteralPath $exe -Destination "$stage/$app.exe"
    Copy-Item -LiteralPath "$work/python-dist/$server" -Destination "$stage/backend" -Recurse
    Copy-Item -LiteralPath "$root/LICENSE" -Destination "$stage/LICENSE"
    if (Test-Path -LiteralPath "$root/docs/third-party") {
        Copy-Item -LiteralPath "$root/docs/third-party" -Destination "$stage/third-party" -Recurse
    }
    & $Python "$root/scripts/build_record.py" $stage finish
    Assert-DeskBuildStep '核对程序目录'
    Write-Output "PACKAGE=$stage"
} finally {
    $env:CARGO_TARGET_DIR = $previousTarget
    $env:CARGO_ENCODED_RUSTFLAGS = $previousEncoded
    $env:PYTHONUTF8 = $oldPythonUTF8
    Pop-Location
}
