# 发行前验收记录

最后更新：2026-12-26 21:10（Asia/Shanghai）
当前版本：**0.1.2**

## 已通过（本机实测，v0.1.2）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 后端测试 | **428 passed**（`pytest -q`，约 48 s） | 2026-12-26 重跑；`tests/test_mcp_install.py` 77 项 + `tests/test_update_config.py` 12 项 |
| Python lint | **All checks passed** | `ruff check src tests scripts/make-latest-json.py` |
| 前端生产构建 | exit 0 | `pnpm --dir apps/web build`（`vue-tsc --noEmit && vite build`） |
| 能力矩阵与代码一致 | ✅ 重新生成后与 `docs/CAPABILITY.md` 逐字节相同 | 9 部门 / 21 口径 / 22 渠道行；20/21 口径可用，20 自动、17 实时 |
| Rust 桌面壳 | release 编译 / NSIS 打包通过 | updater 2.14.1 / process 2.4.0 |
| 安装包 | **27,427,269 B / 26.16 MiB**，SHA256 `8345F936…AA508F` | `apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.2_x64-setup.exe`（2026-12-26 20:57） |
| 更新包签名 | 文件签名 / trusted comment 验证通过；篡改 1 字节被拒 | 独立 Ed25519 校验：`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK` |
| SHA256SUMS | 与安装包、三个 updater 清单的 `sha256` 一致 | `SHA256SUMS.txt` + `dist/update/latest*.json` |
| 打包后 sidecar | `/api/health` → `version=0.1.2, sources=12`；`/api/config` 的 `editable` 含 `update`，默认值正确；PUT 可改并可回读；非法 mirror → 400；`/` → 200 | 独立空 `QUALIQUERY_HOME` 冒烟（`.tmp/smoke_packaged_012.py`） |
| updater 清单 | 3 个文件：`latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json`，指向 `v0.1.2` | `scripts/make-latest-json.py --version 0.1.2`，见 `docs/UPDATE.md` |
| PyPI | **`qualiquery==0.1.2` 已发布**；wheel 240,550 B / sdist 280,346 B；`uvx --from "qualiquery[mcp]==0.1.2" qualiquery version` → 0.1.2 | `upload.pypi.org` 上传 exit 0；PyPI JSON 200；`uvx` 实跑 |
| 自动更新源码 | `update` 配置分组 + Rust `desktop_update_*` 命令 + 设置页「更新」tab + 启动静默检查 | `src/qualiquery/core/config.py`、`apps/desktop/src-tauri/src/update.rs`、`apps/web/src/components/settings/UpdateSection.vue` |
| MCP + Skill 接入源码 | `.agents/skills/qualiquery/SKILL.md`（Agent Skill）+ `qualiquery mcp-install`（9 客户端，JSON/TOML/DSH 连接器，备份/幂等/可撤销） | `src/qualiquery/mcp_install.py`、`src/qualiquery/main.py`、`tests/test_mcp_install.py` |
| DSH 接入 | `--client dsh` 写官方连接器行 `mcp-server-qualiquery`（`@deepseek-ai/dsh-mcp-manager/server`）到 profile `cordis.patch.yml`；不再生成/安装插件 bundle | `tests/test_mcp_install.py` DSH 用例；不改 profile 的 package.json/bundles |
| MCP 既有契约 | `tests/test_mcp.py` **12 passed**；stdio 冒烟握手列出 5 个只读工具 | 2026-12-26 重跑；`scripts/mcp_smoke.py` |
| Skill 被发现 | DSH 会话的 skill catalog 出现 `qualiquery`；`npx skills add ./ --skill qualiquery --list` 与远端 `npx skills add QualiQuery/QualiQuery --skill qualiquery --list` 都找到 1 个 | 本机运行（skills CLI 1.12.1） |
| MCP 证据字段 | `quali_entity` 的 `records[]` 保留 `status_basis` / `related` / `match_kind` / `observed_at` / `confidence`，只剥 `payload` | `tests/test_mcp.py::test_quali_entity_runs_in_process` |
| 安装器测试 | 9 客户端 user scope / supported project scope、DSH profile patch、dry-run、备份、幂等、损坏文件不覆盖、用户字段保留、symlink 防护、卸载、detect、CLI parser | `tests/test_mcp_install.py`（77 项） |
| CI | push 后 GitHub Actions `ci` 通过（v0.1.1：run 51947060613） | v0.1.2 的 run 见 GitHub Actions |

2026-12-23 的 v0.1.0 基线复跑为 **339 passed**；v0.1.1 为 **412 passed**；v0.1.2 为 **428 passed**（新增 12 项更新器 + 77 项 MCP 接入测试）。

## 外部评审（2026-12-21 / 22 交付，针对 0.1.0 基线）

| 评审 | 文档 | 状态 |
| --- | --- | --- |
| 小白用户 | `docs/reviews/novice.md` | 已交付，P0 项已修 |
| AI 应用开发者 | `docs/reviews/mcp-dx.md` | 已交付，修复见 CHANGELOG 0.1.0 |
| 专业尽调用户 | `docs/reviews/professional.md` | 已交付；状态诚实化等已落地 |
| 开源开发者 | `docs/reviews/developer.md` | 已交付；CI/打包/文档等已处理 |

四份评审是**当时基线**的记录，不代表当前状态；以本页与 `docs/CAPABILITY.md` 为准。

## 未完成 / 风险（不要写成已完成）

1. **安装包未在干净 Windows 虚拟机上做过安装 → 升级 → 卸载验收**。本机只验证产物、签名与打包后 sidecar；见 `docs/INSTALL-CHECKLIST.md`。
2. **真实的应用内自动升级尚未端到端验证**：0.1.1 首次带更新器。0.1.2 的清单/包已就绪，但「0.1.1 → 0.1.2」在真实 Windows 客户端的检查→下载→安装→重启流程未实测；0.1.0 没有更新器，需手动装一次。
3. **安装包没有 Windows Authenticode 代码签名**：SmartScreen 可能提示；updater 的 minisign 签名只保证包来自本项目且未被改动。
4. **DSH 连接器行写入后需重启 DSH / 新开会话才生效**：本次验证了写文件、幂等、卸载、备份与格式；未在重启后的 DSH 会话里现场确认 5 个工具（当前会话在写入前启动）。旧版 `...\\QualiQuery\\dsh-bundle\\qualiquery-dsh` 目录不再使用，未自动删。
5. 没有在真实 Claude Code / Codex / Cursor / VS Code 等 GUI 里逐个点击安装按钮验收（配置写入、临时 HOME、stdio、PyPI/uvx 与 skill discovery 已验）。
6. **软件著作权**未接入；**增值电信**需人工过码；药监、海关、专利三个口径需浏览器内核（安装包与 Docker 不内置）。Docker 镜像本轮未重建。
7. **MCP Registry**：`integrations/mcp-registry/server.json` 与 README 的 `mcp-name` 标记已备好，PyPI 0.1.2 也已发布，但尚未执行 `mcp-publisher validate/login github/publish`，不能称为已上 Registry。
8. 真实政府站查询没有在 v0.1.2 重跑；沿用 v0.1.0 时的实测记录。源站随时可能改版。
9. 开发仓有 47+ 个未提交路径；发布仓已提交并打 tag/push 的是 v0.1.2 对应的变更（以发布仓 git log 为准）。
