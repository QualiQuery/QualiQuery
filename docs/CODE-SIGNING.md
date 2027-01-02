# 验证 QualiQuery 下载文件

[下载 0.1.7](https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.7) · [13 个附件的 SHA256](releases/v0.1.7.sha256) · [发行说明](RELEASE-NOTES-0.1.7.md)

Windows 安装器与便携版程序尚无 Authenticode 发布者签名。系统可能显示「未知发布者」。如下载来源不明、校验值不符或验签失败，请停止安装。

## Verify a download

下载目标文件和对应的 Sigstore 证明，放在同一个目录。打开 PowerShell，运行下方相应命令。核对便携包时将第二条命令中的 wheel 文件名替换为 `QualiQuery-0.1.7-portable-windows-x64.zip`。验签失败请停止安装。

Download the matching bundle alongside the file. Run the corresponding [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) command below. For the portable ZIP, replace the wheel filename in the second command. Stop if verification fails. Windows may display an unknown publisher.

| 文件 / File | 证明 / Bundle | 构建 / Build |
| --- | --- | --- |
| NSIS、MSI、.exe.sig、latest*.json、SHA256SUMS.txt | [desktop-release](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-v0.1.7-desktop-release.sigstore.json) | [Windows](https://github.com/QualiQuery/QualiQuery/actions/runs/53256324436) |
| 便携 ZIP、wheel、HTML | [ci](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-v0.1.7-ci.sigstore.json) | [CI](https://github.com/QualiQuery/QualiQuery/actions/runs/53256273262) |

```powershell
gh attestation verify QualiQuery_0.1.7_x64-setup.exe --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.7-desktop-release.sigstore.json --source-digest 1bcfa5066f750046ccbe5ffaefc8ed7e585d05f4 --signer-workflow QualiQuery/QualiQuery/.github/workflows/desktop-release.yml --deny-self-hosted-runners
gh attestation verify qualiquery-0.1.7-py3-none-any.whl --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.7-ci.sigstore.json --source-digest 1bcfa5066f750046ccbe5ffaefc8ed7e585d05f4 --signer-workflow QualiQuery/QualiQuery/.github/workflows/ci.yml --deny-self-hosted-runners
```

两份证明共覆盖 10 个构建产物。另有两份证明文件及单独生成的 `SHA256SUMS-portable.txt`，共 13 个附件。可用 `Get-FileHash .\QualiQuery_0.1.7_x64-setup.exe -Algorithm SHA256` 核对安装器。手动比对哈希时请从可信页面获取参考值。

| 0.1.7 文件 | SHA256 |
| --- | --- |
| Windows x64 安装器 | `af3c7645e6fc4013b0d37316085137a8bb0712f6379dea4694f9460f95b9a25a` |
| 便携 ZIP | `455e40a11c4faeeb1d1742ae589d8ebee84cac22b550ba0d17e4bb0268454d26` |
| Python wheel | `8045b9802f16cba128a402d4bcf4c0a0f2a86f77c279154c801683431d562b22` |

## 0.1.6 历史验证 / Earlier release

[下载 0.1.6](https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.6) · [13 个附件的 SHA256](releases/v0.1.6.sha256) · [发行说明](RELEASE-NOTES-0.1.6.md)

Windows 安装器与便携版程序尚无 Authenticode 发布者签名。系统可能显示「未知发布者」。如下载来源不明、校验值不符或验签失败，请停止安装。

### Verify 0.1.6

下载目标文件和对应的 Sigstore 证明，放在同一个目录。打开 PowerShell，运行下方相应命令。核对便携包时将第二条命令中的 wheel 文件名替换为 `QualiQuery-0.1.6-portable-windows-x64.zip`。验签失败请停止安装。

Download the matching bundle alongside the file. Run the corresponding [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) command below. For the portable ZIP, replace the wheel filename in the second command. Stop if verification fails. Windows may display an unknown publisher.

| 文件 / File | 证明 / Bundle | 构建 / Build |
| --- | --- | --- |
| NSIS、MSI、.exe.sig、latest*.json、SHA256SUMS.txt | [desktop-release](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery-v0.1.6-desktop-release.sigstore.json) | [Windows](https://github.com/QualiQuery/QualiQuery/actions/runs/53110009773) |
| 便携 ZIP、wheel、HTML | [ci](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery-v0.1.6-ci.sigstore.json) | [CI](https://github.com/QualiQuery/QualiQuery/actions/runs/53109947598) |

```powershell
gh attestation verify QualiQuery_0.1.6_x64-setup.exe --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.6-desktop-release.sigstore.json --source-digest c746643f477f1e0bc51fba752a04f5fc6ea47dba --signer-workflow QualiQuery/QualiQuery/.github/workflows/desktop-release.yml --deny-self-hosted-runners
gh attestation verify qualiquery-0.1.6-py3-none-any.whl --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.6-ci.sigstore.json --source-digest c746643f477f1e0bc51fba752a04f5fc6ea47dba --signer-workflow QualiQuery/QualiQuery/.github/workflows/ci.yml --deny-self-hosted-runners
```

两份证明共覆盖 10 个构建产物。另有两份证明文件及单独生成的 `SHA256SUMS-portable.txt`，共 13 个附件。可用 `Get-FileHash .\QualiQuery_0.1.6_x64-setup.exe -Algorithm SHA256` 核对安装器。手动比对哈希时请从可信页面获取参考值。

| 0.1.6 文件 | SHA256 |
| --- | --- |
| Windows x64 安装器 | `5ecbbce3db13cc937bfe34e4cb98f2ce5742ed0908d7dcb17f50e503ad25abab` |
| 便携 ZIP | `54c91744712e2076cda713e8df03b8c7c69e1ac8cd14ae6c4911305ee968dcf8` |
| Python wheel | `72dbc5a101aa8c67531f24271250e4a76862f5bd5724fc3b34b2dfa982110f59` |

## 0.1.5 历史验证 / Earlier release

[下载 0.1.5](https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.5) · [完整 SHA256 清单](releases/v0.1.5.sha256) · [工作流记录](https://github.com/QualiQuery/QualiQuery/actions/runs/53098199707)

Download your file and the [Sigstore bundle](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-v0.1.5.sigstore.json) into the same directory. Use [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) in that directory. Replace the first filename with the portable ZIP, wheel or another name from the [manifest](releases/v0.1.5.sha256) as needed. Stop if verification fails.

把要验证的文件和上面的证明文件放进同一目录，在该目录打开 PowerShell。下例使用已登录的 GitHub CLI。验证其他附件时只替换第一行的安装器文件名。

```powershell
gh attestation verify QualiQuery_0.1.5_x64-setup.exe `
  --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.5.sigstore.json `
  --signer-workflow QualiQuery/QualiQuery/.github/workflows/attest-release.yml `
  --source-ref refs/heads/main --source-digest ec954440f6ab03965a17706c0fa76ce9d2b2e128 `
  --deny-self-hosted-runners `
  --predicate-type https://github.com/QualiQuery/QualiQuery/attestations/release-checksums/v1
```

The statement covers the 11 original v0.1.5 assets, including portable r2. It confirms that the downloaded bytes matched the checksums reviewed in the specified commit. The commit identifies the verification workflow. The original packages were built separately. Windows may still show an unknown publisher.

如果没有 GitHub CLI，可以用 PowerShell 比对下列 SHA256。手动比对只检查下载内容，请从可信的仓库页面获取参考值。

```powershell
Get-FileHash .\QualiQuery_0.1.5_x64-setup.exe -Algorithm SHA256
```

| 0.1.5 文件 | SHA256 |
| --- | --- |
| Windows x64 安装器 | `3703bb843906ab560c37fc2e9af24d2370f771221a67de694e518254d1acc7d0` |
| 便携 ZIP r2 | `b4784fc104f05c8a630307dfdd65c8d44bf60338f338c91c0c0711779c63f7de` |
| Python wheel | `3086b6670a15860bc91326d89518b02b1735dc7db2c8d5ccafbc1c8e2c4a43a6` |

## 各项验证覆盖什么

- **0.1.5 的 GitHub 与 Sigstore 证明**。工作流从已发布版本重新下载 11 个附件，对照仓库清单和两份 Release 校验文件，签署比对结果。证明文件本身是第 12 个附件。命令中的提交号固定了执行核验的工作流版本。该声明没有追溯证明原始构建环境。
- **Tauri 自动更新**。客户端用内嵌公钥验证安装器的 minisign 签名。生成清单时也会核对文件内容、公钥标识和可信注释中的版本。签名覆盖安装器及可信注释，清单中的下载地址和发布说明另行检查。详见[更新机制](UPDATE.md)。
- **Windows Authenticode**。Windows 使用可受信任的代码签名证书识别发布者。GitHub 证明、Git 提交签名和 `.exe.sig` 均不会改变 Windows 显示的发布者。
- **0.1.6 构建**。主分支 CI 对通过测试的 wheel、便携 ZIP 和演示 HTML 生成构建来源证明。手动 desktop-release 工作流单独处理安装包。验证时选择相应的工作流和实际构建提交，使用 GitHub CLI 默认的构建来源类型。相同版本号的不同构建可能有不同哈希。

## 维护者接入 Windows 证书

签名机需要 Windows SDK 的 [SignTool](https://learn.microsoft.com/windows/win32/seccrypto/signtool)、可用的 RFC 3161 时间戳服务、当前用户证书库中有效且有私钥的受信代码签名证书。确保 `signtool.exe` 在 PATH 中，另按[更新签名配置](UPDATE.md)提供原 Tauri 密钥。请勿将私钥、口令或证书包放入仓库。

```powershell
Get-ChildItem Cert:\CurrentUser\My -CodeSigningCert |
  Select-Object Subject, Thumbprint, NotAfter, HasPrivateKey
.\scripts\desktop-build.ps1 -Bundles nsis `
  -AuthenticodeThumbprint $env:QQ_SIGNING_THUMBPRINT `
  -TimestampUrl $env:QQ_TIMESTAMP_URL
python scripts/check_desktop_bundle.py
```

用证书指纹选择签名证书，文件与时间戳摘要使用 SHA256。构建先签署冻结的服务程序，再由 Tauri 签署桌面主程序和安装器，最后生成更新签名。启用证书参数后，缺少有效签名、时间戳或匹配证书时构建会失败。脚本还检查 NSIS 卸载器的签名命令。发布前应在独立系统里实际检查安装后的主程序、服务程序与卸载程序。

```powershell
Get-AuthenticodeSignature -LiteralPath $installer |
  Format-List Status, StatusMessage, SignerCertificate, TimeStamperCertificate
signtool verify /pa /all /v /tw $installer
```

不带证书参数的托管构建只使用更新签名。独立便携版不走桌面签名脚本。已发布的安装包保持原字节，启用证书后应发布新版本。
