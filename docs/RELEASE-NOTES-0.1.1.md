# QualiQuery 0.1.1

> 桌面端**自动更新**来了：设置里检查、下载、验签、重启安装；GitHub 直连不通时自动回退到实测可用的加速镜像。

发布日期：2026-12-23

## 升级与校验

| 项 | 值 |
| --- | --- |
| Windows 安装包 | `QualiQuery_0.1.1_x64-setup.exe` · **27,378,268 B / 26.11 MiB** |
| SHA256 | `E8804C7252F2CC8E38AB6635EA58D66B9EA0185F769FD24CF2175DD251D52138` |
| 更新签名 | 同目录 `QualiQuery_0.1.1_x64-setup.exe.sig`（Tauri updater / minisign） |
| 更新清单 | `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json` |

> **v0.1.0 没有更新器**：已有 0.1.0 的用户请手动下载并安装一次 0.1.1；从 0.1.1 起才能在应用内自动升级到后续版本。

```powershell
Get-FileHash .\QualiQuery_0.1.1_x64-setup.exe -Algorithm SHA256
# 应等于上面的 SHA256
```

## 新增：桌面端自动更新

- **设置 → 更新** tab（仅桌面客户端显示）：当前版本、更新通道与更新源；**检查更新 → 下载更新 → 立即安装并重启**；下载进度与验签状态。
- **启动自动检查**：默认开启（`update.auto_check: true`），发现新版只发通知，**不静默下载或安装**；失败不打扰。
- **换源不降级安全**：下载的安装包由 `tauri-plugin-updater` 用桌面壳内嵌公钥验证 minisign 签名；签名不符或字节被改会被拒绝。
- **更新包签名**：`createUpdaterArtifacts` 开启，Release 提供 `.exe.sig`；私钥不入库，公钥写进 `tauri.conf.json → plugins.updater.pubkey`。
- **安装前先停 sidecar**：Windows 安装器需要替换 `qualiquery-server.exe`；`on_before_exit` 会先结束后端进程，避免文件被锁。下载超时单独放宽到 10 分钟。

### GitHub 加速镜像回退

- 默认 `update.mirror: auto`：先试 **GitHub 直连**，不可达或清单无效时依次回退 **ghproxy.net → gh-proxy.com**（2026-12-23 实测可用）。
- 每个镜像有自己的清单 `latest-<slug>.json`，其中安装包 URL 也带同前缀，避免“清单取到了、附件却下载不了”。
- 「探测可用更新源」可随时复测清单可达性与延迟。
- 也可以固定某一个源（`direct` / `ghproxy.net` / `gh-proxy.com`），或填写自定义 https 清单覆盖内置源（`update.endpoint`）。

### 配置：`update` 分组

```yaml
update:
  auto_check: true
  channel: stable
  mirror: auto              # auto | direct | ghproxy.net | gh-proxy.com
  endpoint: ''              # 可选：https:// 开头的自定义更新清单
```

`GET/PUT /api/config` 可读写；非法 endpoint / mirror / channel 被 pydantic 校验拒绝。服务端（源码/Docker）不显示该 tab。

## 修复与更新

- **浏览器内核口径说清楚**：安装包与 Docker 不内置 Playwright/Chromium；需要浏览器内核的是 **三个**口径——药监局 NMPA、海关、专利（此前 Docker 段落漏了专利）。源码 `pip install -e ".[browser]"` 后可用。
- `README.md`：MCP 工具「四个」→ 五个（补上 `quali_batch`）；更新徽章/版本/测试数/安装包体积。
- `docs/MCP.md`、`server.json`：清理已删除的「企业信用信息」残留示例与 MANUAL_ONCE 说明。
- 统一文档数字：测试 **351 passed**、安装包 **26.11 MiB**、9 部门 / 21 口径 / 22 渠道行（20/21 口径可用；全自动 20、实时 17，以 `docs/CAPABILITY.md` 为准）。
- `README.en.md`、`docs/DESIGN.md` 的状态行与过时数字修正；`docs/PACKAGING.md`、`docs/release-readiness.md`、`docs/LAUNCH.md`、`docs/INSTALL-CHECKLIST.md`、`docs/PUBLISH.md` 同步到 0.1.1（历史账本明确标为 0.1.0）。

## 验收情况（本机，2026-12-23）

| 项 | 结果 |
| --- | --- |
| 后端测试 | **351 passed**（新增 `tests/test_update_config.py` 12 项） |
| Lint | `ruff check src tests scripts/make-latest-json.py` 全绿 |
| 前端构建 | `vue-tsc --noEmit && vite build` exit 0 |
| 能力矩阵 | 脚本重算与 `docs/CAPABILITY.md` 逐字节一致 |
| 安装包签名 | `.exe.sig` 用内嵌公钥独立验证通过；trusted comment 通过；篡改 1 字节被拒 |
| 打包后 sidecar | `/api/health` → `version=0.1.1, sources=12`；`/api/config` 的 `update` 可读写，非法值返回 400 |

**没有验证、别当成已完成**：

- 尚未在干净 Windows 虚拟机上做「安装 → 升级 → 卸载」验收；
- 真实的「旧版 → 新版」应用内自动升级要等下一版 Release 才能实测（0.1.0 没有更新器）；
- 安装包没有 Windows Authenticode 代码签名，SmartScreen 可能提示；updater 的 minisign 签名不是代码签名；
- 本次未重跑真实政府站查询；未重建 Docker 镜像 / 重跑 MCP 冒烟。

## 已知边界（未变）

- **不绕过付费墙/登录墙/实名，不接第三方打码**；增值电信实时查询需人工输入 7 位码（聚合默认跳过）。
- **软著**因源站维护未接入（`softcopy_pending` 占位）。
- 药监 NMPA、海关、专利三个口径需浏览器内核：一键安装包与 Docker 降级为「未取到」；源码安装 `pip install -e ".[browser]"` 后可用。
- 覆盖不均：发放名单只含部级发证；广电名录只含在京中央单位；食品生产仅甘肃；食品经营仅重庆；海关/广电为快照。**查不到 ≠ 没有资质**。
- 主体聚合按统一社会信用代码优先，否则名称哈希；名称哈希不保证同一企业。
- ICP 与药监列表无有效期 → `status=unknown`、`status_basis=hit`；`valid_by_basis.verified` 才是有依据的有效。

详见 [UPDATE.md](UPDATE.md)、[PACKAGING.md](PACKAGING.md) §10、[CAPABILITY.md](CAPABILITY.md)。
