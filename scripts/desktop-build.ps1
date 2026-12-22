# Build the optional Tauri desktop installer.
[CmdletBinding()]
param([switch]$SkipPythonBuild, [switch]$SkipWebInstall, [string]$Bundles = "")
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$desktop = Join-Path $root 'apps\desktop'
$target = 'x86_64-pc-windows-msvc'
function Need([string]$name) {
  $command = Get-Command $name -ErrorAction SilentlyContinue
  if (-not $command) { throw "缺少 $name。请先安装 Rust stable / Node.js / pnpm。" }
  return $command.Source
}
$pnpm = Need 'pnpm'
$null = Need 'cargo'
$null = Need 'rustc'
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python) -and $env:QUALIQUERY_PYTHON) { $python = $env:QUALIQUERY_PYTHON }
if (-not (Test-Path $python)) {
  # 退回 PATH 上的 python（GitHub Actions 走这条）；原先写死本机 conda 路径，
  # 导致 desktop-release workflow 在 CI 上必然失败。
  $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
  if ($pythonCmd) { $python = $pythonCmd.Source }
}
if (-not (Test-Path $python)) { throw '找不到 Python。请先运行 scripts\install-windows.ps1。' }
$runtimeRoot = Split-Path (Split-Path $python -Parent) -Parent
if (Test-Path (Join-Path $runtimeRoot 'DLLs')) {
  $env:PATH = $runtimeRoot + ';' + (Join-Path $runtimeRoot 'DLLs') + ';' + (Join-Path $runtimeRoot 'Library\bin') + ';' + $env:PATH
}
if (-not $SkipWebInstall) {
  & $pnpm --dir (Join-Path $root 'apps\web') install --frozen-lockfile
  if ($LASTEXITCODE -ne 0) { throw '安装 Web 前端依赖失败。' }
}
& $pnpm --dir (Join-Path $root 'apps\web') run build
if ($LASTEXITCODE -ne 0) { throw '构建 Web 前端失败。' }
$webDist = Join-Path $root 'apps\web\dist'
if (-not (Test-Path (Join-Path $webDist 'index.html'))) { throw '前端 dist 构建失败。' }
if (-not $SkipPythonBuild) {
  & $python -m pip install -e $root
  if ($LASTEXITCODE -ne 0) { throw '安装 QualiQuery Python 依赖失败。' }
  & $python -m pip install pyinstaller
  if ($LASTEXITCODE -ne 0) { throw '安装 PyInstaller 失败。' }
  # 体积相关的排除项与「不内嵌 web-dist」都在 spec 里，参数只传达输出位置，
  # 免得这一行再变回几百字符的 --exclude-module 串。见 docs/PACKAGING.md。
  $spec = Join-Path $root 'scripts\qualiquery-server.spec'
  & $python -m PyInstaller $spec --clean --noconfirm
  if ($LASTEXITCODE -ne 0) { throw '构建 Python sidecar 失败。' }
  $bin = Join-Path $desktop 'src-tauri\binaries'
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  Copy-Item (Join-Path $root 'dist\qualiquery-server.exe') (Join-Path $bin "qualiquery-server-$target.exe") -Force
}
$resource = Join-Path $desktop 'web-dist'
if (Test-Path $resource) { Remove-Item $resource -Recurse -Force }
Copy-Item $webDist $resource -Recurse -Force
Push-Location $desktop
try {
  if (-not $SkipWebInstall) {
    & $pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw '桌面前端依赖安装失败。' }
  }
  if ([string]::IsNullOrWhiteSpace($Bundles)) {
    & $pnpm build
  } else {
    & $pnpm exec tauri build --bundles $Bundles
  }
  if ($LASTEXITCODE -ne 0) { throw 'Tauri 安装包构建失败。' }
} finally { Pop-Location }
Write-Host '桌面构建完成：apps\desktop\src-tauri\target\release\bundle'
