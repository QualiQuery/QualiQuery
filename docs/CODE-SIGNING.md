# 验证 QualiQuery 下载文件

[下载 0.1.5](https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.5) · [完整 SHA256 清单](releases/v0.1.5.sha256) · [工作流记录](https://github.com/QualiQuery/QualiQuery/actions/runs/53098199707)

Windows 安装器与便携版程序尚无 Authenticode 发布者签名。系统可能显示「未知发布者」。如下载来源不明、校验值不符或验签失败，请停止安装。

## Verify a download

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

- **GitHub 与 Sigstore**。工作流从已发布版本重新下载 11 个附件，对照仓库清单和两份 Release 校验文件，签署比对结果。证明文件本身是第 12 个附件。命令中的提交号固定了执行核验的工作流版本。该声明没有追溯证明原始构建环境。
- **Tauri 自动更新**。客户端用内嵌公钥验证安装器的 minisign 签名。生成清单时也会核对文件内容、公钥标识和可信注释中的版本。签名覆盖安装器及可信注释，清单中的下载地址和发布说明另行检查。详见[更新机制](UPDATE.md)。
- **Windows Authenticode**。Windows 使用可受信任的代码签名证书识别发布者。GitHub 证明、Git 提交签名和 `.exe.sig` 均不会改变 Windows 显示的发布者。
- **后续构建**。主分支 CI 对通过测试的 wheel、便携 ZIP 和演示 HTML 生成构建来源证明。手动 desktop-release 工作流单独处理安装包。验证时选择相应的工作流和实际构建提交，使用 GitHub CLI 默认的构建来源类型。相同版本号的不同构建可能有不同哈希。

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

不带证书参数的托管构建只使用更新签名。独立便携版不走桌面签名脚本。现有 0.1.5 安装包保持原字节，启用证书后应发布新版本。
