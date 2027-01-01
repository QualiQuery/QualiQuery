"""Exercise Windows signing policy without a certificate or timestamp service."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SHELL = shutil.which("pwsh")
pytestmark = pytest.mark.skipif(
    not SHELL or os.name != "nt", reason="Requires Windows and PowerShell 7 (pwsh)"
)
THUMBPRINT = "0" * 40
URL = "https://tsa.invalid/rfc3161"


def run_ps(command: str) -> subprocess.CompletedProcess[str]:
    preamble = "$ErrorActionPreference='Stop'\n[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)\n"
    return subprocess.run(
        [SHELL, "-NoProfile", "-NonInteractive", "-Command", preamble + command],
        cwd=ROOT,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=20,
        env={**os.environ, "NO_COLOR": "1"},
    )


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (f"-TimestampUrl {URL}", "40 hex digits"),
        (f"-AuthenticodeThumbprint {THUMBPRINT}", "HTTPS"),
        (f"-AuthenticodeThumbprint {THUMBPRINT} -TimestampUrl http://tsa.invalid", "HTTPS"),
        (f"-AuthenticodeThumbprint {THUMBPRINT} -TimestampUrl https://user@tsa.invalid", "HTTPS"),
        (f"-AuthenticodeThumbprint {THUMBPRINT} -TimestampUrl {URL} -UnsignedPreview", "UnsignedPreview"),
        (f"-AuthenticodeThumbprint {THUMBPRINT} -TimestampUrl {URL}", "code-signing"),
    ],
)
def test_fail_before_build(args: str, error: str) -> None:
    result = run_ps(f"./scripts/desktop-build.ps1 {args}")
    assert result.returncode != 0
    assert error in result.stderr, result.stderr


def test_tauri_overlay() -> None:
    result = run_ps(
        f". ./scripts/desktop-authenticode.ps1\nNew-AuthenticodeConfig {THUMBPRINT} {URL} | ConvertTo-Json -Depth 5"
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["bundle"] == {
        "windows": {
            "certificateThumbprint": THUMBPRINT,
            "digestAlgorithm": "sha256",
            "timestampUrl": URL,
            "tsp": True,
        }
    }


def test_verify_signature_policy() -> None:
    result = run_ps(
        """
        . ./scripts/desktop-authenticode.ps1
        function Get-AuthenticodeSignature {
          [pscustomobject]@{
            Status = $status
            SignatureType = $kind
            SignerCertificate = @{ Thumbprint = $signer }
            TimeStamperCertificate = $timestamp
          }
        }
        $status, $kind, $signer, $timestamp = 'Valid', 'Authenticode', 'expected', 'tsa'
        Assert-AuthenticodeSignature file.exe expected
        foreach ($change in @('status', 'kind', 'signer', 'timestamp')) {
          $saved = Get-Variable -Name $change -ValueOnly
          Set-Variable -Name $change -Value $null
          $rejected = $false
          try { Assert-AuthenticodeSignature file.exe expected } catch { $rejected = $true }
          if (-not $rejected) { throw "Accepted missing $change" }
          Set-Variable -Name $change -Value $saved
        }
        """
    )
    assert result.returncode == 0, result.stderr


def test_nsis_rejects_stale_output_and_wrong_inputs(tmp_path: Path) -> None:
    folder = tmp_path / "nsis/x64"
    folder.mkdir(parents=True)
    output = tmp_path / "bundle/nsis/QualiQuery_1_x64-setup.exe"
    output.parent.mkdir(parents=True)
    output.touch()
    signature = output.with_suffix(".exe.sig")
    signature.write_bytes(b"test signature")
    script = folder / "installer.nsi"
    script.write_text(
        f'!define MAINBINARYSRCPATH "{tmp_path / "qualiquery-desktop.exe"}"\n'
        '  File "${MAINBINARYSRCPATH}"\n'
        '!define UNINSTALLERSIGNCOMMAND "signtool sign /sha1 expected"\n'
        "  !uninstfinalize '${UNINSTALLERSIGNCOMMAND}'\n"
        '  File /a "/oname=qualiquery-server.exe" "sidecar.exe"\n',
        encoding="utf-8",
    )
    profile = str(tmp_path).replace("'", "''")
    result = run_ps(
        f"""
        . ./scripts/desktop-authenticode.ps1
        function Assert-AuthenticodeSignature($Path, $Thumbprint) {{ Write-Output $Path }}
        $dir = '{profile}'
        Assert-AuthenticodeBundle $dir sidecar.exe 1 nsis expected ([datetime]::MinValue)
        try {{
          Assert-AuthenticodeBundle $dir sidecar.exe 1 nsis expected ([datetime]::MaxValue)
          throw 'Accepted stale output'
        }} catch {{ if ($_ -notlike '*Stale installer*') {{ throw }} }}
        try {{
          Assert-AuthenticodeBundle $dir other.exe 1 nsis expected ([datetime]::MinValue)
          throw 'Accepted wrong sidecar'
        }} catch {{ if ($_ -notlike '*NSIS did not reference*') {{ throw }} }}
        try {{
          Assert-AuthenticodeBundle $dir sidecar.exe 1 nsis another ([datetime]::MinValue)
          throw 'Accepted wrong uninstaller certificate'
        }} catch {{ if ($_ -notlike '*Missing NSIS uninstaller*') {{ throw }} }}
        exit 0
        """
    )
    assert result.returncode == 0, result.stderr
    assert [Path(line).name for line in result.stdout.splitlines()][:4] == [
        "qualiquery-desktop.exe",
        "sidecar.exe",
        "qualiquery-server.exe",
        output.name,
    ]

    os.utime(signature, (1_000_000_000, 1_000_000_000))
    result = run_ps(
        f"""
        . ./scripts/desktop-authenticode.ps1
        function Assert-AuthenticodeSignature($Path, $Thumbprint) {{}}
        Assert-AuthenticodeBundle '{profile}' sidecar.exe 1 nsis expected ([datetime]::MinValue)
        """
    )
    assert result.returncode != 0
    assert "Stale or empty NSIS updater signature" in result.stderr
