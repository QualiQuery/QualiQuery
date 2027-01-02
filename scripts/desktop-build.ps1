# Build the optional Tauri desktop installer.
[CmdletBinding()]
param(
  [switch]$SkipPythonBuild,
  [switch]$SkipPythonInstall,
  [switch]$SkipWebInstall,
  [switch]$UnsignedPreview,
  [string]$Bundles = "",
  [string]$AuthenticodeThumbprint,
  [string]$TimestampUrl
)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$desktop = Join-Path $root 'apps\desktop'
$target = 'x86_64-pc-windows-msvc'
$authenticode = $PSBoundParameters.ContainsKey('AuthenticodeThumbprint') -or $PSBoundParameters.ContainsKey('TimestampUrl')
$tauriDir = Join-Path $desktop 'src-tauri'
$bundledSidecar = Join-Path $tauriDir "binaries\qualiquery-server-$target.exe"
if ($authenticode) {
  . (Join-Path $PSScriptRoot 'desktop-authenticode.ps1')
  if ($UnsignedPreview) { throw 'Authenticode cannot be combined with -UnsignedPreview.' }
  $config = New-AuthenticodeConfig $AuthenticodeThumbprint $TimestampUrl
  $manifest = Get-Content -Raw -Encoding UTF8 -LiteralPath (Join-Path $tauriDir 'tauri.conf.json') | ConvertFrom-Json
  $targets = if ($Bundles) { $Bundles.Split(',') } else { $manifest.bundle.targets }
  foreach ($bundle in $targets) {
    if ($bundle -notin @('nsis', 'msi')) { throw 'Authenticode supports only nsis and msi.' }
  }
  $cert = Get-Item -LiteralPath "Cert:\CurrentUser\My\$AuthenticodeThumbprint" -CodeSigningCert -ErrorAction SilentlyContinue
  $now = Get-Date
  if (-not $cert.HasPrivateKey -or $now -lt $cert.NotBefore -or $now -gt $cert.NotAfter) {
    throw 'A current code-signing certificate with a private key is required in Cert:\CurrentUser\My.'
  }
  $signTool = (Get-Command signtool.exe -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
  if ($SkipPythonBuild) { Assert-AuthenticodeSignature $bundledSidecar $AuthenticodeThumbprint }
}
$sidecar = Join-Path $root 'dist\qualiquery-server\qualiquery-server.exe'
$runtime = Join-Path $root 'dist\qualiquery-server\qualiquery-runtime'
if ($SkipPythonBuild) {
  if (!(Test-Path -LiteralPath $sidecar -PathType Leaf) -or
      !(Test-Path -LiteralPath $bundledSidecar -PathType Leaf) -or
      !(Test-Path -LiteralPath (Join-Path $runtime 'base_library.zip') -PathType Leaf) -or
      (Get-FileHash -LiteralPath $sidecar).Hash -ne (Get-FileHash -LiteralPath $bundledSidecar).Hash) {
    throw 'Missing or mismatched desktop runtime and sidecar. Rebuild without -SkipPythonBuild.'
  }
}
function Need([string]$name) {
  $command = Get-Command $name -ErrorAction SilentlyContinue
  if (-not $command) { throw "Missing $name. Install stable Rust, Node.js and pnpm first." }
  return $command.Source
}
$pnpm = Need 'pnpm'
$null = Need 'cargo'
$null = Need 'rustc'
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path $python) -and $env:QUALIQUERY_PYTHON) { $python = $env:QUALIQUERY_PYTHON }
if (-not (Test-Path $python)) {
  # GitHub Actions provides Python on PATH.
  $pythonCmd = Get-Command python -ErrorAction SilentlyContinue
  if ($pythonCmd) { $python = $pythonCmd.Source }
}
if (-not (Test-Path $python)) { throw 'Python was not found. Run scripts\install-windows.ps1 first.' }
$runtimeRoot = Split-Path (Split-Path $python -Parent) -Parent
# PyInstaller searches PATH for OpenSSL and other DLLs. A venv based on
# Conda also needs Library\bin from its base Python to load _ssl.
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
  if ($LASTEXITCODE -ne 0) { throw 'Failed to install Web UI dependencies.' }
}
& $pnpm --dir (Join-Path $root 'apps\web') run build
if ($LASTEXITCODE -ne 0) { throw 'Failed to build the Web UI.' }
$webDist = Join-Path $root 'apps\web\dist'
if (-not (Test-Path (Join-Path $webDist 'index.html'))) { throw 'The Web UI build did not produce index.html.' }
if (-not $SkipPythonBuild) {
  if (-not $SkipPythonInstall) {
    & $python -m pip install -e "${root}[desktop,mcp]"
    if ($LASTEXITCODE -ne 0) { throw 'Failed to install QualiQuery desktop and MCP dependencies.' }
  }
  # The spec excludes unused modules and web-dist to keep the sidecar small.
  # See docs/PACKAGING.md for the full packaging process.
  $spec = Join-Path $root 'scripts\qualiquery-server.spec'
  & $python -m PyInstaller $spec --clean --noconfirm --distpath (Join-Path $root 'dist') --workpath (Join-Path $root 'build')
  if ($LASTEXITCODE -ne 0) { throw 'Failed to build the Python sidecar.' }
  $bin = Join-Path $desktop 'src-tauri\binaries'
  New-Item -ItemType Directory -Force -Path $bin | Out-Null
}
# Test reused builds too. A single-file bootloader cannot run without a writable TEMP.
& $python (Join-Path $root 'scripts\mcp_smoke.py') --sidecar $sidecar --check-no-temp
if ($LASTEXITCODE -ne 0) { throw 'The frozen sidecar failed its startup or MCP check.' }
if (-not $SkipPythonBuild) {
  if ($authenticode) {
    & $signTool sign /sha1 $AuthenticodeThumbprint /fd SHA256 /tr $TimestampUrl /td SHA256 $sidecar
    if ($LASTEXITCODE -ne 0) { throw 'SignTool failed to sign and timestamp the sidecar.' }
    Assert-AuthenticodeSignature $sidecar $AuthenticodeThumbprint
  }
  Copy-Item $sidecar $bundledSidecar -Force
}
$resource = Join-Path $desktop 'web-dist'
if (Test-Path $resource) { Remove-Item $resource -Recurse -Force }
Copy-Item $webDist $resource -Recurse -Force
$previousTargetDir = $env:CARGO_TARGET_DIR
Push-Location $desktop
try {
  if (-not $SkipWebInstall) {
    & $pnpm install --frozen-lockfile
    if ($LASTEXITCODE -ne 0) { throw 'Failed to install desktop UI dependencies.' }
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
    Write-Warning 'Preview builds have no updater signature. Do not publish these installers.'
  }
  if ($authenticode) {
    # Let Tauri sign the shell and installers before creating updater .sig files.
    $signConfig = Join-Path $root 'dist\desktop-authenticode.json'
    New-Item -ItemType Directory -Force -Path (Split-Path $signConfig) | Out-Null
    [IO.File]::WriteAllText($signConfig, ($config | ConvertTo-Json -Depth 5))
    $buildArgs += @('--config', $signConfig)
    $env:CARGO_TARGET_DIR = Join-Path $tauriDir 'target'
    $started = [datetime]::UtcNow
  }
  & $pnpm @buildArgs
  if ($LASTEXITCODE -ne 0) { throw 'Failed to build the Tauri installer.' }
  if ($authenticode) {
    $profileDir = Join-Path $env:CARGO_TARGET_DIR 'release'
    Assert-AuthenticodeBundle $profileDir $bundledSidecar $manifest.version $targets $AuthenticodeThumbprint $started
  }
} finally {
  $env:CARGO_TARGET_DIR = $previousTargetDir
  Pop-Location
}
if ($UnsignedPreview) {
  Write-Host 'Preview installers are in dist\desktop-preview\target\release\bundle'
} else {
  Write-Host 'Desktop installers are in apps\desktop\src-tauri\target\release\bundle'
}
