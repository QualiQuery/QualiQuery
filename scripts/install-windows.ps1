# QualiQuery Windows source installer.
# This script is intentionally conservative: it does not download system software.
[CmdletBinding()]
param(
  [switch]$SkipFrontend,
  [switch]$SkipPython,
  [switch]$NoStart,
  [switch]$NoOpen,
  [switch]$UseSystemPython
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$web = Join-Path $root 'apps\web'
$venv = Join-Path $root '.venv'
$logs = Join-Path $root 'logs'
New-Item -ItemType Directory -Force -Path $logs | Out-Null
function Step([string]$text) { Write-Host "`n==> $text" -ForegroundColor Cyan }
function Fail([string]$text) { throw "QualiQuery 安装失败：$text" }
function Invoke-Checked([string]$file, [string[]]$arguments) {
  & $file @arguments
  if ($LASTEXITCODE -ne 0) { Fail "命令失败（$LASTEXITCODE）：$file $($arguments -join ' ')" }
}
function Find-CommandPath([string]$name) {
  $cmd = Get-Command $name -ErrorAction SilentlyContinue
  if ($cmd) { return $cmd.Source }
  return $null
}
function Get-PythonCandidate {
  $candidates = @()
  if ($env:QUALIQUERY_PYTHON) { $candidates += $env:QUALIQUERY_PYTHON }
  $candidates += 'E:\ProgramData\Miniconda3\envs\qualiquery\python.exe'
  if (-not $UseSystemPython) { $candidates += 'E:\ProgramData\Miniconda3\python.exe' }
  $py = Find-CommandPath 'py'
  if ($py) { $candidates += @{ File=$py; Args=@('-3.11') } }
  $python = Find-CommandPath 'python'
  if ($python) { $candidates += $python }
  foreach ($candidate in $candidates) {
    if ($candidate -is [hashtable]) {
      try { & $candidate.File @($candidate.Args) -c 'import sys; print(sys.executable)' 2>$null | Out-Null; if ($LASTEXITCODE -eq 0) { return @{ File=$candidate.File; Args=$candidate.Args } } } catch {}
    } elseif (Test-Path $candidate) {
      try { & $candidate --version 2>$null | Out-Null; if ($LASTEXITCODE -eq 0) { return @{ File=$candidate; Args=@() } } } catch {}
    }
  }
  return $null
}
Step '检查 Python'
$pythonSpec = Get-PythonCandidate
if (-not $pythonSpec) { Fail '找不到 Python 3.11+。请安装 Python 3.11/3.12，或设置 QUALIQUERY_PYTHON 环境变量后重试。' }
$basePython = $pythonSpec.File
$baseArgs = @($pythonSpec.Args)
$versionText = (& $basePython @baseArgs --version 2>&1 | Out-String).Trim()
Write-Host "使用：$versionText ($basePython)"
if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
  Step '创建项目隔离环境 .venv'
  Invoke-Checked $basePython ($baseArgs + @('-m','venv',$venv))
}
$venvPython = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $venvPython)) { Fail '虚拟环境创建失败，未找到 .venv\Scripts\python.exe' }
if (-not $SkipPython) {
  Step '安装 Python 依赖'
  Invoke-Checked $venvPython @('-m','pip','install','--upgrade','pip')
  Invoke-Checked $venvPython @('-m','pip','install','-e',$root)
}
if (-not $SkipFrontend) {
  Step '检查 Node.js 与 pnpm'
  $node = Find-CommandPath 'node'
  if (-not $node) { Fail '找不到 Node.js 18+。请先安装 Node.js LTS 后重试。' }
  $nodeVersion = (& $node --version 2>&1 | Out-String).Trim()
  $nodeMajor = [int](($nodeVersion -replace '^v','').Split('.')[0])
  if ($nodeMajor -lt 18) { Fail "Node.js 版本过低（$nodeMajor），需要 18+。" }
  $pnpm = Find-CommandPath 'pnpm'
  if (-not $pnpm) {
    $corepack = Find-CommandPath 'corepack'
    if ($corepack) { try { Invoke-Checked $corepack @('enable'); $pnpm = Find-CommandPath 'pnpm' } catch { Write-Warning 'Corepack 启用失败。' } }
  }
  if (-not $pnpm) { Fail '找不到 pnpm。请安装 pnpm 10+ 后重试。' }
  Step '安装前端依赖并构建生产包'
  Push-Location $web
  try {
    Invoke-Checked $pnpm @('install','--frozen-lockfile')
    Invoke-Checked $pnpm @('run','build')
  } finally { Pop-Location }
}
Step '写入安装完成标记'
$marker = @{ installed_at = (Get-Date).ToUniversalTime().ToString('o'); python = $venvPython; root = $root } | ConvertTo-Json
Set-Content -LiteralPath (Join-Path $root '.qualiquery-installed.json') -Value $marker -Encoding UTF8
Write-Host '安装完成。'
if (-not $NoStart) {
  & (Join-Path $PSScriptRoot 'start-windows.bat')
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
