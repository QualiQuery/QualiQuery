# QualiQuery 0.1.1

> **AI 一键接入（MCP + Skill）** + 桌面端**自动更新**：`qualiquery mcp-install` 把 MCP 与 Skill 一次写入
> Claude Code / Codex / Cursor / VS Code / DSH 等客户端；设置里检查、下载、验签、重启安装，GitHub 直连不通时自动回退加速镜像。

更新日期：2026-12-26（v0.1.1 待发布）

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

## 新增：AI 一键接入（MCP + Skill）

- **Agent Skill**：新增 `.agents/skills/qualiquery/SKILL.md`（Agent Skills 规范，包内 `src/qualiquery/skills/qualiquery/SKILL.md` 为 wheel 打包副本，测试保证一致）。它告诉模型何时触发、先用 `quali_entity`、如何路由到 `quali_query` / `quali_batch`、怎样读 `ok=false` / `records_count=0` / `status_basis` / `related` / `skipped` / `truncated`，以及各 `error.kind` 的处理方式。
- **`qualiquery mcp-install`**：一条命令自动探测本机已安装的 AI 客户端，把 MCP 配置 + Skill 一次写入：
  - 支持 `claude-code`、`codex`、`cursor`、`vscode`、`cline`、`claude-desktop`、`windsurf`、`gemini`、`dsh`；
  - `--list-clients` / `--client` / `--all` / `--scope user|project` / `--dry-run` / `--json` / `--data-dir` / `--no-skill` / `--uninstall` / `--force`；
  - 改前备份 `<配置>.qualiquery.bak`，原子写入，幂等；损坏/不认识的配置不覆盖，只报错；
  - 每个 MCP 条目写 absolute `qualiquery.exe` / `python -m qualiquery.main` 启动命令与 `QUALIQUERY_HOME`。
- **DSH（DeepSeek Harness）**：`qualiquery mcp-install --client dsh` 写出 Skill 并生成一个可一次安装的本地 bundle（`@deepseek-ai/dsh-mcp-client` stdio + Host skill 插件），在 DSH「插件 → 添加插件」选该目录即可；**不改 profile**。工具名预期 `mcp__qualiquery__quali_entity` 等。
- **一键发现 / 按钮**：README 与 `docs/MCP.md` 加了 Cursor、VS Code 的 Git 直装安装链接（指向 `v0.1.1` tag，推 tag 后生效）以及 `npx skills add ... --skill qualiquery` 的 Skill-only 安装法；支持 `uv tool install "qualiquery[mcp] @ git+..."`。**尚未上传 PyPI / 尚未发布 MCP Registry**，`integrations/mcp-registry/server.json` 是官方 schema 的草稿。
- **修复 `quali_entity` 的 MCP 证据字段**：此前瘦身 `payload` 时误把 `status_basis` / `related` / `match_kind` / `observed_at` / `confidence` 也剥掉了。现在保留，模型可以正确解释「命中 vs 有效」和模糊主体；回归测试在 `tests/test_mcp.py`。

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
- 统一文档数字：测试 **412 passed**、安装包 **26.11 MiB**、9 部门 / 21 口径 / 22 渠道行（20/21 口径可用；全自动 20、实时 17，以 `docs/CAPABILITY.md` 为准）。
- `README.en.md`、`docs/DESIGN.md` 的状态行与过时数字修正；`docs/PACKAGING.md`、`docs/release-readiness.md`、`docs/LAUNCH.md`、`docs/INSTALL-CHECKLIST.md`、`docs/PUBLISH.md` 同步到 0.1.1（历史账本明确标为 0.1.0）。

## 验收情况（本机，2026-12-26）

| 项 | 结果 |
| --- | --- |
| 后端测试 | **412 passed**（新增 `tests/test_update_config.py` 12 项 + `tests/test_mcp_install.py` 61 项） |
| Lint | `ruff check src tests scripts/make-latest-json.py` 全绿 |
| 前端构建 | `vue-tsc --noEmit && vite build` exit 0 |
| 能力矩阵 | 脚本重算与 `docs/CAPABILITY.md` 逐字节一致 |
| 安装包签名 | `.exe.sig` 用内嵌公钥独立验证通过；trusted comment 通过；篡改 1 字节被拒 |
| 打包后 sidecar | `/api/health` → `version=0.1.1, sources=12`；`/api/config` 的 `update` 可读写，非法值返回 400 |
| MCP stdio | 握手 5 个只读工具；`quali_entity` 进程内聚合；`tests/test_mcp.py` 12 passed |
| MCP + Skill 安装 | 9 客户端 user scope 写入/幂等/卸载/损坏不覆盖/TOML 保留/dry-run 均在临时目录验证；DSH bundle 4 文件解析通过；DSH 会话已发现 `qualiquery` Skill；`npx skills add ./ --skill qualiquery --list` 找到它 |

**没有验证、别当成已完成**：

- 尚未在干净 Windows 虚拟机上做「安装 → 升级 → 卸载」验收；
- 真实的「旧版 → 新版」应用内自动升级要等下一版 Release 才能实测（0.1.0 没有更新器）；
- 安装包没有 Windows Authenticode 代码签名，SmartScreen 可能提示；updater 的 minisign 签名不是代码签名；
- 本次未重跑真实政府站查询；未重建 Docker 镜像；未把 `--client dsh` 生成的 bundle 真正安装进 DSH profile（需一次 UI 确认/`plugin_manager install_bundle`）；未在真实 Claude Code / Codex / Cursor / VS Code 等客户端逐个点按钮验收。
- **本 v0.1.1 安装包是 2026-12-23 构建的，不含后来的 `mcp-install` 代码与 Skill**；MCP 依赖是 optional extra，桌面安装包不内置 MCP。要从安装包用 `mcp-install` 需重新打包。

## 已知边界（未变）

- **不绕过付费墙/登录墙/实名，不接第三方打码**；增值电信实时查询需人工输入 7 位码（聚合默认跳过）。
- **软著**因源站维护未接入（`softcopy_pending` 占位）。
- 药监 NMPA、海关、专利三个口径需浏览器内核：一键安装包与 Docker 降级为「未取到」；源码安装 `pip install -e ".[browser]"` 后可用。
- 覆盖不均：发放名单只含部级发证；广电名录只含在京中央单位；食品生产仅甘肃；食品经营仅重庆；海关/广电为快照。**查不到 ≠ 没有资质**。
- 主体聚合按统一社会信用代码优先，否则名称哈希；名称哈希不保证同一企业。
- ICP 与药监列表无有效期 → `status=unknown`、`status_basis=hit`；`valid_by_basis.verified` 才是有依据的有效。

详见 [UPDATE.md](UPDATE.md)、[PACKAGING.md](PACKAGING.md) §10、[CAPABILITY.md](CAPABILITY.md)。
