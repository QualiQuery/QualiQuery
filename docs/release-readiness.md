# 发行前验收记录

最后更新：2026-12-26 22:55（Asia/Shanghai）
当前版本：**0.1.4**

## 已通过（本机实测，v0.1.4）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 后端测试 | **437 passed**（`pytest -q`，约 48 s） | 2026-12-26 重跑；`tests/test_mcp_install.py` 86 项 + `tests/test_update_config.py` 12 项 |
| Python lint | **All checks passed** | `ruff check src tests scripts/make-latest-json.py` |
| 前端生产构建 | exit 0 | `pnpm --dir apps/web build`（`vue-tsc --noEmit && vite build`） |
| 能力矩阵与代码一致 | ✅ 重新生成后与 `docs/CAPABILITY.md` 逐字节相同 | 9 部门 / 21 口径 / 22 渠道行；20/21 口径可用，20 自动、17 实时 |
| Rust 桌面壳 | release 编译 / NSIS 打包通过 | updater 2.14.1 / process 2.4.0 |
| 安装包 | **33,041,276 B / 31.51 MiB**，SHA256 `C5259D62…FBFE2` | `apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.4_x64-setup.exe`（2026-12-26 22:39） |
| 更新包签名 | 文件签名 / trusted comment 验证通过；篡改 1 字节被拒 | 独立 Ed25519 校验：`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK` |
| SHA256SUMS | 与安装包、三个 updater 清单的 `sha256` 一致 | `SHA256SUMS.txt` + `dist/update/latest*.json` |
| 打包后 sidecar | `/api/health` → `version=0.1.4, sources=12`；`/api/config` 的 `editable` 含 `update`，默认值正确；PUT 可改并可回读；非法 mirror → 400；`/` → 200 | 独立空 `QUALIQUERY_HOME` 冒烟（`.tmp/smoke_packaged_014.py`） |
| updater 清单 | 3 个文件：`latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`，指向 `v0.1.4` | `scripts/make-latest-json.py --version 0.1.4`，见 `docs/UPDATE.md` |
| PyPI | **`qualiquery==0.1.4` 已发布**；wheel 241,497 B / sdist 283,042 B；`uvx --from "qualiquery[mcp]==0.1.4" qualiquery version` → 0.1.4 | `upload.pypi.org` 上传 exit 0；PyPI JSON 200；`uvx` 实跑 |
| 自动更新源码 | `update` 配置分组 + Rust `desktop_update_*` 命令 + 设置页「更新」tab + 启动静默检查 | `src/qualiquery/core/config.py`、`apps/desktop/src-tauri/src/update.rs`、`apps/web/src/components/settings/UpdateSection.vue` |
| MCP + Skill 接入源码 | `.agents/skills/qualiquery/SKILL.md`（Agent Skill）+ `qualiquery mcp-install`（9 客户端，JSON/TOML/DSH 连接器，备份/幂等/可撤销） | `src/qualiquery/mcp_install.py`、`src/qualiquery/main.py`、`tests/test_mcp_install.py` |
| DSH 接入 | `--client dsh` 按 DSH `ConfigEditor.insert` 格式写 `- insert:` 内的 `mcp-server-qualiquery` 行到 profile `cordis.patch.yml`；不生成/安装插件 bundle；修复 0.1.3 直写顶层行被 Loader 忽略的 bug | 迁移真实 profile 后 `Config.listConfigs` 出现 `include:mcp-server-qualiquery`（schema），当前 DSH 会话实际出现 MCP server `qualiquery`；`tests/test_mcp_install.py` 86 项（共享 insert、legacy 迁移、卸载、多匹配拒绝） |
| MCP Registry | **0.1.3 已发布**：workflow `51957397831` success；API 返回 `io.github.QualiQuery/qualiquery` 0.1.3，`status=active`/`isLatest=true`。0.1.4 由同一 workflow 重新提交 | `publish-mcp-registry.yml`；`registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery` |
| MCP 既有契约 | `tests/test_mcp.py` **12 passed**；stdio 冒烟握手列出 5 个只读工具 | 2026-12-26 重跑；`scripts/mcp_smoke.py` |
| Skill 被发现 | DSH 会话的 skill catalog 出现 `qualiquery`；`npx skills add ./ --skill qualiquery --list` 与远端 `npx skills add QualiQuery/QualiQuery --skill qualiquery --list` 都找到 1 个 | 本机运行（skills CLI 1.12.1） |
| MCP 证据字段 | `quali_entity` 的 `records[]` 保留 `status_basis` / `related` / `match_kind` / `observed_at` / `confidence`，只剥 `payload` | `tests/test_mcp.py::test_quali_entity_runs_in_process` |
| 安装器测试 | 9 客户端 user scope / supported project scope、DSH profile patch、dry-run、备份、幂等、损坏文件不覆盖、用户字段保留、symlink 防护、卸载、detect、CLI parser | `tests/test_mcp_install.py`（86 项） |
| CI | push 后 GitHub Actions `ci` 通过（v0.1.1 run 51947060613；v0.1.2 run 51952657295；v0.1.3 run 51957377951 / docs run 51957586471） | v0.1.4 的 run 见 GitHub Actions |

2026-12-23 的 v0.1.0 基线复跑为 **339 passed**；v0.1.1 为 **412 passed**；v0.1.2 为 **428 passed**；v0.1.3 为 **428 passed**；v0.1.4 为 **437 passed**（新增 12 项更新器 + 86 项 MCP 接入测试）。

## 外部评审（2026-12-21 / 22 交付，针对 0.1.0 基线）

| 评审 | 文档 | 状态 |
| --- | --- | --- |
| 小白用户 | `docs/reviews/novice.md` | 已交付，P0 项已修 |
| AI 应用开发者 | `docs/reviews/mcp-dx.md` | 已交付，修复见 CHANGELOG 0.1.0 |
| 专业尽调用户 | `docs/reviews/professional.md` | 已交付；状态诚实化等已落地 |
| 开源开发者 | `docs/reviews/developer.md` | 已交付；CI/打包/文档等已处理 |

四份评审是**当时基线**的记录，不代表当前状态；以本页与 `docs/CAPABILITY.md` 为准。

## 未完成 / 风险（不要写成已完成）

1. **安装包未在干净 Windows 虚拟机上做过安装 → 升级 → 卸载验收**。本机只验证产物、签名、打包后 sidecar 与 NSIS `/UPDATE` 文件替换；见 `docs/INSTALL-CHECKLIST.md`。
2. **真实 Windows 客户端「应用内自动更新」未完成端到端验收**：
   - 已通过：独立验签（`.exe.sig`）；updater 三清单/校验和/URL；在测试安装目录对 0.1.2 基线执行已发布 0.1.3 安装包 `/S /UPDATE` → rc 0，文件真实更新（server 25,001,343→30,734,883 B，desktop 时间戳/ uninstall 更新）。
   - 未通过：应用 UI 的 检查→下载→调用 `update.install()`→自动重启。本机自动化工具会话/Explorer/计划任务启动任何 QualiQuery 桌面 exe（含 0.1.0 备份与 0.1.3 构建）都在 Tauri setup `Failed to setup app: 拒绝访问。 (os error 5)`；Explorer/CUA 还触发 Windows「无法验证发布者」。需要可在交互桌面正常启动的客户端会话与 Authenticode 签名后再补测。
   - 工具会话中 `C:` 用户目录的静默安装/注册表写入未生效（安装到 `E:` 自定义目录 + 手填 HKCU Uninstall 记录模拟已安装）；因此默认路径安装的结果未在本轮验证。
3. **安装包没有 Windows Authenticode 代码签名**：SmartScreen 会提示「未知发布者」；updater 的 minisign 签名只保证包来自本项目且未被改动。用户已提出「数字签名有空弄一下」，但需要受信任的 Authenticode 证书（目前无私钥/证书）；
   自签名不会被 Windows 默认识别，不能解决 SmartScreen。本轮未做。
4. **DSH 连接器**：0.1.4 的 `insert:` 包装已通过真实 profile + DSH 配置 watcher 热加载验证：`Config.listConfigs` 出现 `include:mcp-server-qualiquery`（schema），当前 DSH 会话实际出现 MCP server `qualiquery` 与 5 个 `quali_*` 工具。旧的 `...\QualiQuery\dsh-bundle\qualiquery-dsh` 插件目录不再使用、未自动删（已移到 `.tmp` 备份的旧安装目录含它）。未重启 DSH 验证是热加载而非完整重启。
5. 没有在真实 Claude Code / Codex / Cursor / VS Code 等 GUI 里逐个点击安装按钮验收（配置写入、临时 HOME、stdio、PyPI/uvx 与 skill discovery 已验）。
6. **软件著作权**未接入；**增值电信**需人工过码；药监、海关、专利三个口径需浏览器内核（安装包与 Docker 不内置）。Docker 镜像本轮未重建。真实政府站查询在 v0.1.3/0.1.4 未重跑；沿用 v0.1.0 时记录。
7. **MCP Registry**：0.1.3 已发布成功（workflow 51957397831，API active/isLatest）；0.1.4 的 server.json/PyPI 0.1.4 已准备好并触发同一 workflow（发布状态以 Actions 与 API 为准）。
8. 开发仓未提交路径多（含 `.tmp` 外的新文件）；发布仓提交/tag/push 的是面向用户的 alpha 变更；以发布仓 git log 为准。
