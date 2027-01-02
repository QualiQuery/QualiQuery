[CmdletBinding()]
param([switch]$Check, [switch]$Browser, [switch]$Manual)
$ErrorActionPreference = 'Stop'
$base = (Resolve-Path -LiteralPath (Join-Path $PSScriptRoot '..')).Path
$bin = Join-Path $base 'apps\desktop\src-tauri\target\release'
$server = Join-Path $bin 'qualiquery-server.exe'
$app = Join-Path $bin 'qualiquery-desktop.exe'
$version = (Get-Content -Raw -LiteralPath (Join-Path $base 'apps\desktop\src-tauri\tauri.conf.json') | ConvertFrom-Json).version
$actual = & $server version
if ($LASTEXITCODE -or $actual -ne $version) { throw 'Desktop service version check failed. Rebuild the desktop bundle.' }
if ($Check) {
    & $server mcp-doctor --json
    if ($LASTEXITCODE) { throw 'MCP check failed' }
    return
}
if (-not ($Browser -or $Manual)) {
    if ((Get-Item -LiteralPath $app).VersionInfo.ProductVersion -ne $version) { throw 'Desktop version mismatch' }
    $native = Start-Process -FilePath $app -WorkingDirectory $bin -PassThru
    if (!$native.WaitForExit(6000) -or $native.ExitCode -eq 0) { return }
    Write-Warning "Desktop startup failed ($($native.ExitCode)). Opening the local Web UI. Enter q to stop."
}
$mode = if ($Manual) { 'manual' } else { 'auto' }
& $server --browser $mode
if ($LASTEXITCODE) { throw "Browser mode stopped with exit code $LASTEXITCODE" }
