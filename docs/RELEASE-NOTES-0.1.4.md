# QualiQuery 0.1.4

> **DSH 连接器修复**：`mcp-install --client dsh` 现在按 DSH `ConfigEditor.insert` 规定的格式写入 `- insert:` patch 项；此前 0.1.3 直接写顶层 `- id: mcp-server-qualiquery` 会被 DSH Loader 当不存在 row 的 override 而忽略。0.1.4 同时重建桌面安装包并更新 PyPI / MCP Registry 到 0.1.4。

发布日期：2026-12-26

## 升级与校验

| 项 | 值 |
| --- | --- |
| Windows 安装包 | `QualiQuery_0.1.4_x64-setup.exe` · **33,041,276 B / 31.51 MiB** |
| SHA256 | `C5259D628657B4E70B4B09EA01F96040D28434F37BCA78811D7F811C4F9FBFE2` |
| 更新签名 | `QualiQuery_0.1.4_x64-setup.exe.sig`（Tauri updater minisign） |
| 更新清单 | `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`（版本 0.1.4，URL 指向 `v0.1.4`） |
| PyPI | `qualiquery==0.1.4`（wheel 241,497 B / sdist 283,042 B）；MCP 用 `qualiquery[mcp]==0.1.4` |
| MCP Registry | `io.github.QualiQuery/qualiquery` 0.1.4（GitHub Actions OIDC 发布） |
| 桌面 sidecar | `qualiquery-server.exe` · 30,738,464 B（内嵌 mcp extra 与 CLI） |

```powershell
Get-FileHash .\QualiQuery_0.1.4_x64-setup.exe -Algorithm SHA256
# 应等于上面的 SHA256
```

## 修复：DSH 官方 MCP Connector 行格式

DSH 0.3.0-rc.5 的 `ConfigEditor.insert` 对新 row 写的是：

```yaml
- insert:
  - id: mcp-server-qualiquery
    name: '@deepseek-ai/dsh-mcp-manager/server'
    config:
      serverName: qualiquery
      transport: stdio
      command: '<qualiquery.exe 或 sidecar exe 的绝对路径>'
      args: ['mcp']
      env: { QUALIQUERY_HOME: '<数据目录>', PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }
      cwd: '<数据目录>'
      toolCallTimeoutMs: 190000
```

- 0.1.3 直接写顶层 `- id: mcp-server-qualiquery` 只能覆盖已有 row，不会加载新 row；所以 DSH 重启后没有 qualiquery 工具。
- 0.1.4 `mcp-install --client dsh` 写 `- insert:` 包装；更新只替换该 inner row，保留共享 `insert:` 列表中的其它 rows、其它顶层块和注释；旧版直接行在下次安装时迁移；`--uninstall` 两种位置都支持；多个匹配报错不写；仍备份/幂等。
- **本机实际验证**：用修复后的安装器迁移真实 profile 后，DSH 配置 watcher 热加载，`Config.listConfigs` 出现 `include:mcp-server-qualiquery`（status `schema`），当前 DSH 会话随后实际出现 MCP server `qualiquery`（5 个 `quali_*` 工具）。无需插件、未改 `dsh.profile.bundles`。
- 测试：`tests/test_mcp_install.py` **86 项**；全量 **437 passed**。

## 安装包 / PyPI / Registry

- `QualiQuery_0.1.4_x64-setup.exe`：33,041,276 B / 31.51 MiB（比 0.1.3 的 33,036,746 B 多 4,530 B）；sidecar 30,738,464 B（+3,581 B）。`.exe.sig` 独立验签三通过；三份 updater 清单 `--version 0.1.4 --pub-date 2026-12-26T14:45:00Z`；`SHA256SUMS.txt` 一致。
- `qualiquery==0.1.4` 已上传 PyPI（wheel 241,497 B / sdist 283,042 B）。
- `integrations/mcp-registry/server.json` 更新为 0.1.4；`.github/workflows/publish-mcp-registry.yml` 再次 `publish-mcp-registry`（结果见 Actions）。

## 真实 Windows 客户端更新实测（部分）

在 Windows 上把已发布 **0.1.2 NSIS 安装包**装到测试目录 `E:\QualiQuery\.tmp\real-update-test`，并写入 HKCU Uninstall 记录模拟已安装用户；再运行已发布的 **0.1.3** 安装包：

```
QualiQuery_0.1.3_x64-setup.exe /S /UPDATE
```

- 返回码 **0**；`qualiquery-server.exe` 从 0.1.2 的 25,001,343 B 变为 0.1.3 的 30,734,883 B；`qualiquery-desktop.exe` 时间戳变为 0.1.3 构建时间；`uninstall.exe` 更新。**真实 NSIS `/UPDATE` 替换阶段成功。**
- 未完成：应用 UI 内「检查更新 → 下载 → 验签 → 调用 update.install() → 自动重启」的全链路。本机通过自动化工具会话/Explorer/计划任务启动任何 `qualiquery-desktop.exe`（包括备份的 0.1.0 与 0.1.3 构建）都在 Tauri setup 报 `Failed to setup app: 拒绝访问。 (os error 5)`；Windows 同时会为未签名 exe 弹「无法验证发布者」。所以不能把「真实客户端自动更新」写成已端到端通过；需要 Authenticode 签名与可正常交互启动的桌面会话后补测。

## 仍然未做

- 干净 Windows VM 的安装/卸载；真实客户端 UI 完整更新链路（见上）；安装包 Authenticode 代码签名（当前无受信任证书；SmartScreen 提示依旧；updater 的 minisign 签名不是代码签名）。
- 真实 Claude Code / Codex / Cursor / VS Code GUI 逐一点击安装按钮；Docker 镜像本轮未重建；真实政府站查询本轮未重跑；MCP Registry 的 0.1.4 可能会比 PyPI 晚几秒生效。

详见 [MCP.md](MCP.md)、[UPDATE.md](UPDATE.md)、[PACKAGING.md](PACKAGING.md) §13、[CAPABILITY.md](CAPABILITY.md)。
