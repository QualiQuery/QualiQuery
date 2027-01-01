# QualiQuery 0.1.6 · 让 AI 先说明会查什么，再核对证据

[Windows x64 安装器](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery_0.1.6_x64-setup.exe) · [便携 ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery-0.1.6-portable-windows-x64.zip) · [虚构报告](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.6/QualiQuery-demo.html) · [PyPI](https://pypi.org/project/qualiquery/0.1.6/) · [九种客户端接入指南](https://github.com/QualiQuery/QualiQuery/blob/v0.1.6/docs/MCP.md)

## 从离线自检开始

在装有 uv 的电脑上运行以下命令。首次运行需要下载依赖。自检通过后会报告 7 个工具、9 个部门、16 个类别和 12 个来源。自检不查询真实企业。

```bash
uvx --from "qualiquery[mcp]==0.1.6" qualiquery mcp-doctor --json
```

要为 Codex 长期配置 stdio 和 Skill，请在 Python 3.11+ 虚拟环境中运行以下命令。先预览变更，再执行最后一行。桌面版也可以打开「设置 → MCP」，复制当前本机 HTTP 地址对应的命令或配置。

```bash
python -m pip install "qualiquery[mcp]==0.1.6"
qualiquery mcp-install --client codex --dry-run
qualiquery mcp-install --client codex
```

重开会话后，试试这句话。

> 请先调用 quali_demo，解释虚构报告中为什么只有一条已核验有效。再用 quali_plan 预览 example.com 的算法和生成式 AI 备案查询范围，列出主办单位解析步骤。停在预览，不要查真实来源。

## 升级须知

- 新增 `quali_audit` 提示模板、`qualiquery://guide` 判读指南和 MCP 原生结构化结果。兼容的 JSON 文本与结构化结果内容相同，请勿重复计数。
- `quali_query` 和 `quali_batch` 默认精简记录。需要原始业务字段时传 `include_payload=true`。单项查询支持 ICP 备案、网信办和本地索引分页。指定无效来源会明确报错。
- `quali_entity` 默认本机聚合。若已设置 `QUALIQUERY_API_URL`，从本版起会把查询发往指定 API。升级前请核对地址。远端失败不会切回本机。真实查询可能向相应公开来源发送查询词，并留下本机缓存和历史。
- 结果区分未命中、未取到、部分返回与未查询。仅匹配产品名、证号状态冲突或缺少状态依据的记录不能直接计为有效。
- Windows x64 安装器修复了从 0.1.4 升级后的旧网页资源残留。已在托管 Windows 环境验证 NSIS 全新安装、原地升级、已安装 MCP 和卸载。MSI 已核对构建来源，未实测安装卸载。便携版完整解压后运行 `QualiQuery.exe`，请勿分享 `portable-data`。

## 下载验证

安装器已用 Tauri 更新密钥签名。安装器和便携版没有 Windows Authenticode 发布者签名，系统可能提示未知发布者。

- 安装器 SHA256 为 `5ecbbce3db13cc937bfe34e4cb98f2ce5742ed0908d7dcb17f50e503ad25abab`。
- 便携 ZIP SHA256 为 `54c91744712e2076cda713e8df03b8c7c69e1ac8cd14ae6c4911305ee968dcf8`。
- Python wheel SHA256 为 `72dbc5a101aa8c67531f24271250e4a76862f5bd5724fc3b34b2dfa982110f59`。

使用 GitHub CLI 对照构建提交验证附件。将文件与相应签名证明放在同一目录。安装器与 MSI 使用 desktop-release 证明，便携 ZIP 和 wheel 使用 ci 证明。

```powershell
gh attestation verify QualiQuery_0.1.6_x64-setup.exe --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.6-desktop-release.sigstore.json --source-digest c746643f477f1e0bc51fba752a04f5fc6ea47dba --signer-workflow QualiQuery/QualiQuery/.github/workflows/desktop-release.yml --deny-self-hosted-runners
gh attestation verify qualiquery-0.1.6-py3-none-any.whl --repo QualiQuery/QualiQuery --bundle QualiQuery-v0.1.6-ci.sigstore.json --source-digest c746643f477f1e0bc51fba752a04f5fc6ea47dba --signer-workflow QualiQuery/QualiQuery/.github/workflows/ci.yml --deny-self-hosted-runners
```

## English

Run the offline diagnostic above, then ask your assistant to call `quali_demo` and explain which fictional record has evidence of validity. Use `quali_plan` to preview coverage without contacting data sources. The seven tools now support structured results. Set `include_payload=true` on single and batch lookups if you depend on raw fields. An explicit `QUALIQUERY_API_URL` now routes entity checks to that service. Verify downloads against the signed build provenance above. The Windows packages have no Authenticode publisher signature.
