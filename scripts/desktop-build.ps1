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
  # 冻结后先冒烟 `--help`（会导入 uvicorn → ssl）。只看 PyInstaller exit 0 不够：
  # 2026-12-23 曾因缺 libssl-3-x64.dll 打出启动即崩的包。用独立的空 TEMP，避免旧 _MEI 目录干扰。
  & $python -c "import os, subprocess, sys, tempfile; d = tempfile.mkdtemp(prefix='qq-build-smoke-'); e = dict(os.environ); e['TEMP'] = d; e['TMP'] = d; r = subprocess.run([sys.argv[1], '--help'], env=e, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True, timeout=120); print(r.stderr[-600:] if r.returncode else 'sidecar --help OK'); sys.exit(r.returncode)" (Join-Path $root 'dist\qualiquery-server.exe')
  if ($LASTEXITCODE -ne 0) { throw '打包后的 sidecar 无法启动（常见原因：缺 libssl/libcrypto；见 docs/PACKAGING.md §10）' }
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
