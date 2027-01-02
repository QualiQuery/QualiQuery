# Run only on a disposable GitHub-hosted Windows VM. The workflow verifies both downloads.
[CmdletBinding()]
param(
    [Parameter(Mandatory)][string]$PreviousInstaller,
    [Parameter(Mandatory)][string]$Installer,
    [string]$Version = '0.1.5',
    [switch]$CleanReinstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted' -or
    $env:RUNNER_OS -ne 'Windows' -or !$IsWindows -or ![Environment]::Is64BitProcess -or
    [string]::IsNullOrWhiteSpace($env:GITHUB_RUN_ID) -or [string]::IsNullOrWhiteSpace($env:RUNNER_TEMP)) {
    throw 'This installer test requires 64-bit pwsh on a disposable GitHub-hosted Windows runner.'
}

$runnerTemp = Get-Item -LiteralPath $env:RUNNER_TEMP
if (!$runnerTemp.PSIsContainer -or $runnerTemp.LinkType -or !$runnerTemp.Parent) {
    throw 'Expected a dedicated RUNNER_TEMP directory.'
}
$uninstallKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\QualiQuery'
$productKey = 'HKCU:\Software\qualiquery\QualiQuery'
$appFolders = @(
    (Join-Path $env:LOCALAPPDATA 'io.qualiquery.desktop'),
    (Join-Path $env:APPDATA 'io.qualiquery.desktop'),
    (Join-Path $env:LOCALAPPDATA 'QualiQuery')
)
$oldExe = (Get-Item -LiteralPath $PreviousInstaller).FullName
$newExe = (Get-Item -LiteralPath $Installer).FullName
if ($oldExe -eq $newExe -or $oldExe -notlike '*.exe' -or $newExe -notlike '*.exe') {
    throw 'Supply two distinct NSIS installer executables.'
}
$python = (Get-Command python -CommandType Application | Select-Object -First 1).Source
$mcpCheck = (Get-Item -LiteralPath (Join-Path $PSScriptRoot 'mcp_smoke.py')).FullName
$work = Join-Path $runnerTemp.FullName ("qq-install-" + [guid]::NewGuid().ToString('N'))

function Assert-CleanRunner {
    foreach ($path in @($uninstallKey, $productKey) + $appFolders) {
        if (Test-Path -LiteralPath $path) { throw "Unexpected existing or residual QualiQuery data at $path" }
    }
}

function Invoke-TestProcess {
    param([string]$File, [string]$Arguments, [int]$Seconds = 180)

    $info = [System.Diagnostics.ProcessStartInfo]::new()
    $info.FileName = $File
    $info.Arguments = $Arguments
    $info.WorkingDirectory = $work
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.WindowStyle = [System.Diagnostics.ProcessWindowStyle]::Hidden
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.Environment['QUALIQUERY_HOME'] = $work
    $info.Environment['PYTHONIOENCODING'] = 'utf-8'
    $process = [System.Diagnostics.Process]::Start($info)
    try {
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        if (!$process.WaitForExit($Seconds * 1000)) {
            $process.Kill($true)
            throw "Timed out after $Seconds seconds running $File"
        }
        if (!$stdout.Wait(10000) -or !$stderr.Wait(10000)) { throw "Open output handles after $File exited" }
        if ($process.ExitCode -ne 0) {
            throw "$File exited with $($process.ExitCode). $($stderr.Result) $($stdout.Result)"
        }
        return $stdout.Result.Trim()
    } finally {
        $process.Dispose()
    }
}

function Assert-Installation {
    param([string]$Directory, [string]$Version)

    $registration = Get-ItemProperty -LiteralPath $uninstallKey
    $uninstaller = Join-Path $Directory 'uninstall.exe'
    if ($registration.DisplayVersion -ne $Version -or $registration.InstallLocation.Trim('"') -ne $Directory -or
        $registration.UninstallString.Trim('"') -ne $uninstaller -or
        (Get-Item -LiteralPath $productKey).GetValue('') -ne $Directory) {
        throw "Incorrect per-user NSIS registration for $Version in $Directory"
    }
    $sidecar = Join-Path $Directory 'qualiquery-server.exe'
    foreach ($file in @($uninstaller, $sidecar, (Join-Path $Directory 'qualiquery-desktop.exe'))) {
        if (!(Test-Path -LiteralPath $file -PathType Leaf) -or !(Get-Item -LiteralPath $file).Length) {
            throw "Missing or empty installed file $file"
        }
    }

    # 0.1.4 mapped ../web-dist into _up_. The replacement must contain the new direct mapping.
    $web = Join-Path $Directory $(if ($Version -eq '0.1.4') { '_up_\web-dist' } else { 'web-dist' })
    $html = Get-Content -LiteralPath (Join-Path $web 'index.html') -Raw -Encoding utf8
    $assets = [regex]::Matches($html, '(?:src|href)="/(assets/[^"]+)"') | ForEach-Object { $_.Groups[1].Value }
    if (!($assets -like '*.js')) { throw "Missing bundled Web entry script for $Version" }
    foreach ($asset in $assets) {
        if (!(Get-Item -LiteralPath (Join-Path $web $asset)).Length) { throw "Empty asset $asset" }
    }
    $actual = Invoke-TestProcess $sidecar 'version' 90
    if ($actual -ne $Version) { throw "Expected sidecar $Version, got '$actual'" }
    if ($Version -ne '0.1.4') {
        $arguments = '"{0}" --sidecar "{1}"' -f $mcpCheck, $sidecar
        if ($Version -eq '0.1.5') { $arguments += ' --legacy-015' }
        if (Test-Path -LiteralPath (Join-Path $Directory 'qualiquery-runtime') -PathType Container) {
            $arguments += ' --check-no-temp'
        }
        $result = Invoke-TestProcess $python $arguments 330
        if ($result -notmatch 'MCP OK') { throw "Installed sidecar did not pass MCP checks. $result" }
        Write-Host $result
    }
    Write-Host "Verified $Version registration, installed sidecar and Web assets at $Directory"
}

function Uninstall-TestBuild {
    param([string]$Directory)

    # Run a copy outside the install directory. NSIS _?= keeps the actual uninstaller synchronous
    # and lets it remove the original uninstall.exe. _?= must be last and unquoted, like /D=.
    $copy = Join-Path $work 'uninstall-copy.exe'
    Copy-Item -LiteralPath (Join-Path $Directory 'uninstall.exe') -Destination $copy
    try {
        Invoke-TestProcess $copy "/S /DELETEAPPDATA _?=$Directory"
    } finally {
        Remove-Item -LiteralPath $copy
    }
    Assert-CleanRunner
    if (Test-Path -LiteralPath $Directory) {
        $leftovers = Get-ChildItem -LiteralPath $Directory -Force -Recurse | Select-Object -First 15 -ExpandProperty FullName
        throw "Uninstall left $Directory behind. Remaining paths: $($leftovers -join ', ')"
    }
    Write-Host "Uninstall verified at $Directory"
}

Assert-CleanRunner
New-Item -ItemType Directory -Path $work | Out-Null
$upgrade = Join-Path $work 'upgrade'
$fresh = Join-Path $work 'fresh'

# /NS skips shortcut creation. Never pass /R (launch the desktop app).
Invoke-TestProcess $newExe "/S /NS /D=$fresh"
Assert-Installation $fresh $Version
Uninstall-TestBuild $fresh

Invoke-TestProcess $oldExe "/S /NS /D=$upgrade"
Assert-Installation $upgrade '0.1.4'
if ($CleanReinstall) {
    # The original 0.1.5 installer retained the previous version's _up_ assets.
    Uninstall-TestBuild $upgrade
    Invoke-TestProcess $newExe "/S /NS /D=$upgrade"
} else {
    $legacy = Join-Path $upgrade '_up_\web-dist'
    $note = Join-Path $legacy 'assets\user-note.txt'
    Set-Content -LiteralPath $note -Value 'keep' -NoNewline
    Invoke-TestProcess $newExe "/S /NS /UPDATE /D=$upgrade"
    if ((Get-Content -LiteralPath $note -Raw) -ne 'keep') { throw 'Upgrade touched an unrelated file' }
    $remaining = @(Get-ChildItem -LiteralPath $legacy -File -Recurse -Force)
    if ($remaining.Count -ne 1) { throw "Upgrade retained $($remaining.Count - 1) legacy Web files" }
    Write-Host 'Upgrade removed only the legacy Web assets and preserved the user file.'
    Remove-Item -LiteralPath $note
    # The sentinel kept these directories nonempty. Remove only empty test directories.
    foreach ($path in @((Split-Path $note), $legacy, (Split-Path $legacy))) {
        [IO.Directory]::Delete($path, $false)
    }
}
Assert-Installation $upgrade $Version
Uninstall-TestBuild $upgrade
Write-Host "Verified NSIS on the hosted runner. Clean reinstall: $CleanReinstall"
