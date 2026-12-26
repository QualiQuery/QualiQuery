# QualiQuery 0.1.3

> **桌面安装包内嵌 MCP server / CLI**：装好桌面版后，`qualiquery-server.exe` 本身就是完整的 QualiQuery MCP server，也能执行 `mcp-install`。同时 PyPI 0.1.3 与 MCP 官方 Registry 条目跟进。

> **后续修正（0.1.4）**：0.1.3 的 DSH 连接器行写成了顶层直接 `- id:`，DSH Loader 会忽略；0.1.4 改为顶层 `- insert:` 包装并已在真实 DSH 中加载成功。请使用 0.1.4。

发布日期：2026-12-26

## 升级与校验

| 项 | 值 |
| --- | --- |
| Windows 安装包 | `QualiQuery_0.1.3_x64-setup.exe` · **33,036,746 B / 31.51 MiB** |
| SHA256 | `D29A27516039384100015067EF1ED24D7606B15CDCC0A9EE5966DE2BA5B52464` |
| 更新签名 | `QualiQuery_0.1.3_x64-setup.exe.sig`（Tauri updater minisign） |
| 更新清单 | `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`（版本 0.1.3，URL 指向 `v0.1.3`） |
| PyPI | `qualiquery==0.1.3`（wheel 240,677 B / sdist 280,455 B）；MCP 请用 `qualiquery[mcp]==0.1.3` |
| 桌面 sidecar | `qualiquery-server.exe` · 30,734,883 B（内嵌 `mcp`、`mcp-install`、5 个只读工具与包内 `SKILL.md`） |

0.1.1 / 0.1.2 客户端可通过内置更新器升级到 0.1.3；0.1.0 没有更新器，需要手动安装一次新版。

```powershell
Get-FileHash .\QualiQuery_0.1.3_x64-setup.exe -Algorithm SHA256
# 应等于上面的 SHA256
```

## 新增：桌面安装包内嵌 MCP

- 桌面安装目录里的 `qualiquery-server.exe` 一物两用：
  - Tauri 壳启动它（`--host 127.0.0.1 --port 17823`）时照旧作为本地 FastAPI sidecar 跑网页与桌面 UI；
  - 从命令行给子命令时作为 QualiQuery CLI：`mcp`、`mcp-http`、`mcp-install`、`version`、`sources` 等。
- 安装包内无需再安装 Python 或 `[mcp]` extra 即可：
  ```powershell
  $qq = "$env:LOCALAPPDATA\QualiQuery\qualiquery-server.exe"
  & $qq version                  # 0.1.3
  & $qq mcp-install --client cursor    # 写入的 command 就是 $qq，args=["mcp"]
  ```
- 冻结 sidecar 实测：`mcp` stdio 握手成功，`tools/list` 返回 5 个只读工具（`quali_entity`、`quali_query`、`quali_batch`、`quali_institutions`、`quali_sources`，`readOnlyHint` 全为 true，serverInfo.version=0.1.3）。
- `mcp-install` 在冻结环境生成 `command=<sidecar exe 绝对路径>`、`args=["mcp"]`；从 PyPI/源码环境运行仍使用 `qualiquery.exe mcp`（或 Python `-m qualiquery.main mcp`）。
- 代价：sidecar 增加 **5,733,540 B**（内嵌 `mcp` 及其依赖）；安装包从 26.16 MiB 增至 **31.51 MiB**，不再满足 ≤30 MB 目标，但仍低于最早 44.6 MiB。

## 新增：MCP 官方 Registry

- 清单：`integrations/mcp-registry/server.json`（`io.github.QualiQuery/qualiquery`，版本 0.1.3，PyPI `qualiquery==0.1.3`，uvx `--from "qualiquery[mcp]==0.1.3"`，stdio）。
- 新增 `.github/workflows/publish-mcp-registry.yml`：下载并校验官方 `mcp-publisher v1.8.43`，`validate` → `login github-oidc` → `publish --skip-existing`。
- **已发布成功**（2026-12-26 21:55 +08，workflow run `51957397831`）：`✓ Successfully published` → `✓ Server io.github.QualiQuery/qualiquery version 0.1.3`；官方 API 返回 `status=active`、`isLatest=true`。
- 查询：[registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery)。

## 修正 / 延续 0.1.2

- DSH 走官方 MCP Connector（`mcp-server-qualiquery` 行写入 profile `cordis.patch.yml`），不生成插件 bundle；`--uninstall` 可移除。
- `mcp-install` 保留已有 `qualiquery` 条目的额外字段、JSON/TOML 额外字段与 env，备份/幂等/损坏不覆盖；安全审查发现的问题已在 0.1.2 修复。

## 验收（本机，2026-12-26）

| 项 | 结果 |
| --- | --- |
| 全量测试 | **428 passed**；Ruff All checks passed；能力矩阵与源码一致 |
| 安装包签名 | `FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK` |
| 打包后 sidecar（HTTP） | `/api/health` → `version=0.1.3, sources=12`；update 配置默认/读写/非法值 400 通过；`/` 200 |
| 打包后 sidecar（CLI） | `version` → 0.1.3；`mcp-install --list-clients --json` exit 0；`--scope project` 写出的 command 为 sidecar exe + args `["mcp"]` |
| 打包后 sidecar（MCP） | stdio 握手 + tools/list 5 工具 + 版本 0.1.3（独立空 `QUALIQUERY_HOME`） |
| PyPI | 0.1.3 已上传；`https://pypi.org/pypi/qualiquery/0.1.3/json` HTTP 200，两文件大小匹配 |
| MCP Registry | workflow `51957397831` success；官方 API 返回 `io.github.QualiQuery/qualiquery` 0.1.3，`status=active`、`isLatest=true` |
| 真实客户端更新 | 见下方「更新实测」 |

### 更新实测

> 2026-12-26 实测（部分）：对已安装的 0.1.2 测试副本执行已发布的 0.1.3 安装包 `/S /UPDATE` → rc 0，文件真实更新为 0.1.3（server 30,734,883 B，desktop/uninstall 时间戳更新）。应用 UI 全链路未能验证：本机自动化工具会话/Explorer/计划任务启动任何 `qualiquery-desktop.exe` 均在 Tauri setup 报 `Failed to setup app: 拒绝访问 (os error 5)`，且未签名 exe 触发 Windows「无法验证发布者」；因此不能称为端到端通过。详见 0.1.4 Release notes / `docs/PACKAGING.md` §13。

**仍未验证/未做**：

- 干净 Windows VM 的安装/卸载；
- 真实客户端 0.1.1→0.1.2/0.1.3 的完整应用内自动更新（完成实测后更新本节）；
- 真实 GUI 客户端逐个点安装按钮；
- DSH 连接器行在本机重启后的加载诊断（当前 DSH 重启后工具列表尚未显示 qualiquery 的 MCP 工具，需进一步排查）。

## 已知边界（未变）

- 只走公开查询入口；不绕过登录/付费墙/实名；不接第三方打码。
- 增值电信实时查询需人工输入 7 位码；软著未接入；药监 NMPA、海关、专利需要浏览器内核。
- 覆盖不均：食品生产仅甘肃、食品经营仅重庆、广电名录仅在京中央单位；查不到 ≠ 没有资质。
- 安装包无 Windows Authenticode 代码签名；Docker 镜像本轮未重建；真实政府站查询本轮未重跑。

详见 [MCP.md](MCP.md)、[UPDATE.md](UPDATE.md)、[PACKAGING.md](PACKAGING.md) §12、[CAPABILITY.md](CAPABILITY.md)。
