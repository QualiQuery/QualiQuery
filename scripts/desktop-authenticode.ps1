# Windows SDK SignTool and Tauri both select from CurrentUser\My by SHA-1
# certificate ID. The actual file and RFC 3161 timestamp digests use SHA-256.
function New-AuthenticodeConfig([string]$Thumbprint, [string]$TimestampUrl) {
  if ($Thumbprint -notmatch '\A[0-9A-Fa-f]{40}\z') {
    throw 'Provide -AuthenticodeThumbprint as exactly 40 hex digits.'
  }
  # NSIS embeds the signing command in its generated script. Allow simple
  # HTTPS endpoints only, without credentials, quoting or shell metacharacters.
  if ($TimestampUrl -notmatch '\Ahttps://[a-z0-9.-]+(:[0-9]+)?(/[a-z0-9._~/-]*)?\z' -or
      -not [Uri]::IsWellFormedUriString($TimestampUrl, [UriKind]::Absolute)) {
    throw 'Provide -TimestampUrl as an HTTPS RFC 3161 endpoint without credentials or query parameters.'
  }
  return @{ bundle = @{ windows = @{
    certificateThumbprint = $Thumbprint.ToUpperInvariant()
    digestAlgorithm = 'sha256'
    timestampUrl = $TimestampUrl
    tsp = $true
  } } }
}

function Assert-AuthenticodeSignature([string]$Path, [string]$Thumbprint) {
  $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
  if ($signature.Status -ne 'Valid' -or $signature.SignatureType -ne 'Authenticode' -or
      $signature.SignerCertificate.Thumbprint -ne $Thumbprint -or
      -not $signature.TimeStamperCertificate) {
    throw "Expected a valid, timestamped Authenticode signature by $Thumbprint on $Path (status $($signature.Status))."
  }
}

function Assert-AuthenticodeBundle([string]$Profile, [string]$Sidecar, [string]$Version,
                                   [string[]]$Targets, [string]$Thumbprint, [datetime]$Started) {
  $main = Join-Path $Profile 'qualiquery-desktop.exe'
  foreach ($file in @($main, $Sidecar, (Join-Path $Profile 'qualiquery-server.exe'))) {
    Assert-AuthenticodeSignature $file $Thumbprint
  }
  if ($Targets -contains 'nsis') {
    $script = Get-Content -LiteralPath (Join-Path $Profile 'nsis\x64\installer.nsi') -Encoding UTF8
    if ($script -notcontains ('!define MAINBINARYSRCPATH "' + $main + '"') -or
        $script.Trim() -notcontains 'File "${MAINBINARYSRCPATH}"' -or
        $script.Trim() -notcontains ('File /a "/oname=qualiquery-server.exe" "' + $Sidecar + '"')) {
      throw 'NSIS did not reference the verified desktop and sidecar paths.'
    }
    # The uninstaller only exists inside the NSIS payload. Require its signing
    # step in the generated script, including the selected certificate.
    $command = $script -match '^!define UNINSTALLERSIGNCOMMAND\s+'
    if (-not ($command -like "*$Thumbprint*") -or
        -not ($script -match '^\s*!uninstfinalize\s+.*UNINSTALLERSIGNCOMMAND')) {
      throw 'Missing NSIS uninstaller signing command for the selected certificate.'
    }
  }
  $installers = @{
    nsis = "bundle\nsis\QualiQuery_$($Version)_x64-setup.exe"
    msi = "bundle\msi\QualiQuery_$($Version)_x64_zh-CN.msi"
  }
  foreach ($targetName in $Targets) {
    $installer = Get-Item -LiteralPath (Join-Path $Profile $installers[$targetName]) -ErrorAction Stop
    if ($installer.LastWriteTimeUtc -lt $Started) { throw "Stale installer $installer" }
    Assert-AuthenticodeSignature $installer.FullName $Thumbprint
    if ($targetName -eq 'nsis') {
      # The updater manifest uses this exact file. Never reuse an older .sig
      # if Tauri skipped updater signing or the installer was modified later.
      $sig = Get-Item -LiteralPath ($installer.FullName + '.sig') -ErrorAction Stop
      if ($sig.PSIsContainer -or $sig.Length -eq 0 -or $sig.LastWriteTimeUtc -lt $installer.LastWriteTimeUtc) {
        throw "Stale or empty NSIS updater signature $sig"
      }
    }
  }
}
