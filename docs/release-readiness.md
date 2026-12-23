# 发行前验收记录

最后更新：2026-12-23 23:10（Asia/Shanghai）
当前版本：**0.1.1**

## 已通过（本机实测，v0.1.1）

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 后端测试 | **351 passed**（`pytest -q`，约 15–32 s） | 2026-12-23 重跑；新增 `tests/test_update_config.py` 12 项 |
| Python lint | **All checks passed** | `ruff check src tests scripts/make-latest-json.py` |
| 前端生产构建 | exit 0 | `pnpm --dir apps/web build`（`vue-tsc --noEmit && vite build`，4180 modules） |
| 能力矩阵与代码一致 | ✅ 重新生成后与 `docs/CAPABILITY.md` 逐字节相同 | `scripts/capability_matrix.py .tmp/CAP-012.md`；9 部门 / 21 口径 / 22 渠道行；20/21 口径可用，20 自动、17 实时 |
| Rust 桌面壳 | release 编译通过 | `cargo check --release` + NSIS 打包（updater 2.14.1 / process 2.4.0） |
| 更新包签名 | 文件签名 / trusted comment 验证通过；篡改 1 字节被拒 | 独立 Ed25519 校验：`FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK` |
| 安装包 | **27,378,268 B / 26.11 MiB**，SHA256 `E8804C72…D52138` | `apps/desktop/src-tauri/target/release/bundle/nsis/QualiQuery_0.1.1_x64-setup.exe`（2026-12-23 23:08） |
| SHA256SUMS | 与安装包、三个 updater 清单的 `sha256` 一致 | `SHA256SUMS.txt` + `dist/update/latest*.json` |
| 打包后 sidecar | `/api/health` → `version=0.1.1, sources=12`；`/api/config` 的 `editable` 含 `update`，默认值正确；PUT 可改并可回读；非法 mirror → 400；`/` → 200 | 用独立空 `QUALIQUERY_HOME` 冒烟（`.tmp/smoke-packaged-011.py`） |
| updater 清单 | 3 个文件：`latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json` | `scripts/make-latest-json.py --version 0.1.1`，见 `docs/UPDATE.md` |
| 自动更新源码 | `update` 配置分组 + Rust `desktop_update_*` 命令 + 设置页「更新」tab + 启动静默检查 | `src/qualiquery/core/config.py`、`apps/desktop/src-tauri/src/update.rs`、`apps/web/src/components/settings/UpdateSection.vue` |

2026-12-23 的 v0.1.0 基线复跑为 **339 passed**（与当时 PACKAGING 记录一致）；v0.1.1 为 **351 passed**。
两次计数差 12 正是新增的 `tests/test_update_config.py`。

## 外部评审（2026-12-21 / 22 交付，针对 0.1.0 基线）

| 评审 | 文档 | 状态 |
| --- | --- | --- |
| 小白用户 | `docs/reviews/novice.md` | 已交付，P0 项已修（skipped、口径计数、非精确匹配、打印/PDF、零结果态） |
| AI 应用开发者 | `docs/reviews/mcp-dx.md` | 已交付，修复见 CHANGELOG 0.1.0 |
| 专业尽调用户 | `docs/reviews/professional.md` | 已交付；状态诚实化、来源与依据等已落地 |
| 开源开发者 | `docs/reviews/developer.md` | 已交付；CI/打包/文档等已处理 |

四份评审是**当时基线**的记录，不代表当前状态；以本页与 `docs/CAPABILITY.md` 为准。

## 未完成 / 风险（不要写成已完成）

1. **安装包未在干净 Windows 虚拟机上做过安装 → 升级 → 卸载验收**。本机只验证了产物、签名与打包后 sidecar 的行为；清单在 `docs/INSTALL-CHECKLIST.md`。
2. **自动更新的真实「旧版 → 新版」链路尚未端到端验证**：v0.1.0 没有更新器，用户需手动装一次 v0.1.1；从 v0.1.1 自动升到下一版的 NSIS `/UPDATE` 流程要等下一版 Release 实测。本机已做的是签名、清单、配置与冻结 sidecar 的冒烟。
3. **安装包没有 Windows Authenticode 代码签名**：SmartScreen 可能仍提示；updater 的 minisign 签名只保证包来自本项目且未被改动。
4. **软著口径未接入**（源站维护中）；**增值电信**需人工过码，聚合中默认跳过；药监、海关、专利三个口径需要浏览器内核，安装包与 Docker 不内置。
5. **源站随时可能改版**：本次未重跑真实 `/api/entity`；上次 0.1.0 实测见 `docs/PACKAGING.md` §6。
6. Docker 镜像、MCP 冒烟为 0.1.0 基线记录，本轮未重建/重测。
7. 当前 0.1.1 改动在开发仓未提交，尚未同步到 `E:\QualiQuery-release`，也未发布到 GitHub。
