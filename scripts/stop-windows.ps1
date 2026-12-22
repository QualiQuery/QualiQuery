[CmdletBinding()]
param()
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$pidFile = Join-Path $root 'data\qualiquery.pid'
$ids = @()
if (Test-Path $pidFile) {
  try { $ids += [int](Get-Content $pidFile -Raw).Trim() } catch {}
}
try {
  $ids += @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object { $_.CommandLine -like "*$root*qualiquery.main*" } | Select-Object -ExpandProperty ProcessId)
} catch {}
$ids = @($ids | Sort-Object -Unique)
foreach($id in $ids) {
  $p = Get-Process -Id $id -ErrorAction SilentlyContinue
  if ($p) { Stop-Process -Id $id -Force -ErrorAction SilentlyContinue; Write-Host "已停止 QualiQuery（PID $id）" }
}
if (-not $ids) { Write-Host '没有发现运行中的 QualiQuery。' }
Remove-Item $pidFile -Force -ErrorAction SilentlyContinue