# QualiQuery 0.1.5 · 离线报告与快照对照

[下载 Windows 安装包](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery_0.1.5_x64-setup.exe) · [便携 ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-0.1.5-portable-windows-x64-r2.zip) · [离线演示](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-demo.html) · [SHA256](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/SHA256SUMS.txt)

**便携版请选 r2。** 旧版 ZIP 在部分 Windows 系统将启动日志重定向到文件时可能因字符编码而退出。r2 修复了此问题。[核对 r2 校验和](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/SHA256SUMS-portable-r2.txt)。安装器与 Python 包无需更换。

**安装前验签。** [下载 Sigstore 证明](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-v0.1.5.sigstore.json)，按[验签说明](https://github.com/QualiQuery/QualiQuery/blob/main/docs/CODE-SIGNING.md)核对安装器、便携 ZIP 或 wheel。GitHub 工作流已核对原始 11 个附件的 SHA256。Windows 仍可能显示未知发布者。

**先试一份虚构报告。** 打开演示，选择「只看待复核」，展开生成式 AI 备案。产品名里有「青岚」，登记主体却是另一家公司。报告会保留这条记录，并把它排除在青岚的已核验数量之外。演示可断网使用。

- 查询前选择资质类别，预览将访问的机构与跳过原因。分页未取全、来源失败和未命中分别显示。
- 查询后可导出单文件网页，断网阅读或打印为 PDF。报告包含主体、证号和来源，分享前请检查内容。
- 开启历史后可按主体、查询范围和证号比较两次结果。证据不足的项目会单列，旧版摘要无法还原为完整快照。

## 安装与升级

- Windows x64 用户可下载安装器。0.1.4 用户也可在设置中检查更新。更新器使用原公钥验签，安装器没有 Windows Authenticode 发布者签名。从 0.1.4 原地升级后再卸载，旧版网页资源可能留在安装目录的 `_up_\web-dist`。如果希望避免残留，可先备份数据、卸载旧版并保留个人数据，再安装 0.1.5。
- 便携预览版需完整解压后运行 `QualiQuery.exe`。它在本机浏览器打开界面，无自动更新，请勿分享 `portable-data`。
- Python 3.11+ 用户可执行 `python -m pip install "qualiquery[mcp,xlsx]==0.1.5"`，然后运行 `qualiquery serve`。安装包已包含网页资源。
- DeepSeek Harness 重新执行 `mcp-install` 后会从 stdio 迁移到本机 HTTP，需要保持主服务运行。先用 `qualiquery mcp-install --client dsh --dry-run` 预览。其他客户端默认仍使用 stdio。

来源可用性取决于地区、浏览器依赖及上游状态。未命中不能证明企业没有资质。[查询范围](https://github.com/QualiQuery/QualiQuery/blob/v0.1.5/docs/CAPABILITY.md)

## English

[Download the offline demo](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-demo.html) and switch to English. Filter the fictional report to review a filing whose product name matches but whose registered owner differs. This release adds category selection, printable offline reports and certificate-level snapshot comparisons. Use the [r2 portable ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.5/QualiQuery-0.1.5-portable-windows-x64-r2.zip) for redirected output on Windows. The Python wheel includes the Web UI. The Windows installer has an updater signature and no Authenticode signature.

[Verify the 11 original downloads](https://github.com/QualiQuery/QualiQuery/blob/main/docs/CODE-SIGNING.md#verify-a-download) using the signed checksum statement. An in-place upgrade from 0.1.4 may leave old Web assets after uninstall. To avoid this, back up your data and uninstall 0.1.4 before installing 0.1.5. Keep your personal data when prompted.
