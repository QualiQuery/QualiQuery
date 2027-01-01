# Build the optional Tauri desktop installer.
[CmdletBinding()]
param(
  [switch]$SkipPythonBuild,
  [switch]$SkipPythonInstall,
  [switch]$SkipWebInstall,
  [switch]$UnsignedPreview,
  [string]$Bundles = ""
)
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
# `$python` 可能是 venv 的 python（base 是 conda 环境）。PyInstaller 靠 PATH 找
# OpenSSL 等非 Python DLL；只加 venv 自己的目录会漏掉 conda 的 Library\bin，
# 打出来的 sidecar 启动时报 `_ssl` DLL load failed。所以把 base_prefix 也加进去。
$basePrefix = (& $python -c "import sys; print(sys.base_prefix)" | Select-Object -Last 1)
$basePrefix = if ($basePrefix) { $basePrefix.Trim() } else { '' }
foreach ($pyRoot in @($runtimeRoot, $basePrefix)) {
  if (-not $pyRoot) { continue }
  foreach ($subDir in @('', 'DLLs', 'Library\bin')) {
    $candidateDir = if ($subDir) { Join-Path $pyRoot $subDir } else { $pyRoot }
    if (Test-Path -LiteralPath $candidateDir -PathType Container) {
      $env:PATH = $candidateDir + ';' + $env:PATH
    }
  }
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
  if (-not $SkipPythonInstall) {
    & $python -m pip install -e "${root}[desktop,mcp]"
    if ($LASTEXITCODE -ne 0) { throw '安装 QualiQuery 桌面与 MCP 依赖失败。' }
  }
  # 体积相关的排除项与「不内嵌 web-dist」都在 spec 里，参数只传达输出位置，
  # 免得这一行再变回几百字符的 --exclude-module 串。见 docs/PACKAGING.md。
  $spec = Join-Path $root 'scripts\qualiquery-server.spec'
  & $python -m PyInstaller $spec --clean --noconfirm --distpath (Join-Path $root 'dist') --workpath (Join-Path $root 'build')
  if ($LASTEXITCODE -ne 0) { throw '构建 Python sidecar 失败。' }
  $bin = Join-Path $desktop 'src-tauri\binaries'
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
  $sidecar = Join-Path $root 'dist\qualiquery-server.exe'
  # 用隔离目录启动冻结产物，检查真实的 stdio 握手和只读工具清单。
  & $python (Join-Path $root 'scripts\mcp_smoke.py') --sidecar $sidecar
  if ($LASTEXITCODE -ne 0) { throw '打包后的 sidecar 未通过 MCP 握手或工具清单检查。' }
  Copy-Item $sidecar (Join-Path $bin "qualiquery-server-$target.exe") -Force
}
$resource = Join-Path $desktop 'web-dist'
if (Test-Path $resource) { Remove-Item $resource -Recurse -Force }
Copy-Item $webDist $resource -Recurse -Force
$previousTargetDir = $env:CARGO_TARGET_DIR
Push-Location $desktop
try {
  if (-not $SkipWebInstall) {
    & $pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw '桌面前端依赖安装失败。' }
  }
  $buildArgs = @('exec', 'tauri', 'build')
  if (-not [string]::IsNullOrWhiteSpace($Bundles)) { $buildArgs += @('--bundles', $Bundles) }
  if ($UnsignedPreview) {
    # Never modify the checked-in updater config or mix preview output with signed release files.
    $previewDir = Join-Path $root 'dist\desktop-preview'
    New-Item -ItemType Directory -Path $previewDir -Force | Out-Null
    $previewConfig = Join-Path $previewDir 'preview.json'
    [IO.File]::WriteAllText($previewConfig, '{"bundle":{"createUpdaterArtifacts":false}}')
    $buildArgs += @('--config', $previewConfig)
    $env:CARGO_TARGET_DIR = Join-Path $previewDir 'target'
    Write-Warning '本地预览不生成更新签名，禁止将预览包用于发布。'
  }
  & $pnpm @buildArgs
  if ($LASTEXITCODE -ne 0) { throw 'Tauri 安装包构建失败。' }
} finally {
  $env:CARGO_TARGET_DIR = $previousTargetDir
  Pop-Location
}
if ($UnsignedPreview) {
  Write-Host '本地预览构建完成：dist\desktop-preview\target\release\bundle'
} else {
  Write-Host '桌面构建完成：apps\desktop\src-tauri\target\release\bundle'
}
