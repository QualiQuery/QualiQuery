# 0.1.7 发布与复验

[发行说明](RELEASE-NOTES-0.1.7.md) · [本地验证](release-readiness.md) · [安装验收](INSTALL-CHECKLIST.md)

1. 在发布仓核对版本，运行 CI。执行 `pnpm --dir apps/web build` 和 `pnpm --dir apps/web demo:build`，用 `python scripts/build_wheel.py` 构建包含界面的 wheel。
2. 运行 `scripts/desktop-build.ps1 -Bundles nsis` 和 `python scripts/check_desktop_bundle.py`。使用原更新密钥签名，按下文检查三个更新清单。便携包另用 `scripts/build_portable.py` 构建。
3. 核对安装器、签名、便携 ZIP、wheel 和离线演示的 SHA256。先上传 GitHub 草稿并核对文件，再向 PyPI 发布同一个 wheel，发布 GitHub Release，最后运行 `publish-mcp-registry`。
4. 从公开入口复验更新清单、PyPI 哈希、演示和注册条目，区分客户端验签与系统发布者签名。

## 主分支发布流程

- 参照[下载验证与 Windows 证书接入](CODE-SIGNING.md)区分 Windows 证书、Tauri 更新签名和 GitHub 证明。更新密钥由发布环境注入，校验和必须在所有文件签名完成后生成。
- `desktop-release` 的 main 运行生成独立构建产物。使用新版本标签时，先准备同名 GitHub 草稿。工作流检查版本号、校验和、安装与升级，随后只向草稿追加新文件。若草稿不存在或附件重名，请先核查发布状态。
- 发布前按[安装验收清单](INSTALL-CHECKLIST.md)核对实际二进制。CI 构建的 wheel、便携包和安装器可以按实际提交验证来源。手动替换或重新签名后的文件需分别验证。
- [0.1.7 校验清单](releases/v0.1.7.sha256)覆盖 13 个附件。请用[下载验证指南](CODE-SIGNING.md)中的提交和工作流核对两份证明。
- [0.1.6 校验清单](releases/v0.1.6.sha256)包含全部 13 个附件。对照标签提交分别验证 CI 与 desktop-release 的证明，核对 PyPI wheel 的字节和 MCP Registry 的启动参数。
- [原始 0.1.5 校验清单](releases/v0.1.5.sha256)固定了当时公开的 11 份附件，另附一份签名证明。原有安装器、校验文件和标签保留原样。出现问题时请发布新版本并说明影响。

---

# 历史操作清单（0.1.4）

> 状态（2026-12-26）：**v0.1.4 已发布**——PyPI `qualiquery==0.1.4`、GitHub Release `v0.1.4`（安装包 + .sig + 三份 latest 清单 + SHA256SUMS）。
> 下面记录旧版本的发布过程。新版本请按上面的流程执行。
> 首次自动更新的机制、签名与镜像见 [`UPDATE.md`](UPDATE.md)；安装包实测见 [`PACKAGING.md`](PACKAGING.md) §11。

---

## 0. 为什么有两个仓库

| 目录 | 用途 |
| --- | --- |
| `E:\QualiQuery` | 开发仓库，完整开发历史（历史里有 PyInstaller 大产物，`.git` 约 400 MB）；**不要直接推送** |
| `E:\QualiQuery-release` | **对外发布唯一的入口**；`origin=https://github.com/QualiQuery/QualiQuery.git`，干净线性历史（v0.1.0 时 4 个提交 / 321 文件 / `.git` 4.2 MB） |

- 开发仓 HEAD 是 `7ecdacc`（v0.1.0 发布内容）；公开仓 `main` 是 `80b8d79`（同样的树内容，重新提交的干净历史）。**二者 hash 不同、不会自动同步**。
- 每次改动只能通过 `git -C E:\QualiQuery-release` 提交并推送。不要把开发仓的 `.git`、历史或本地 `v0.1.0` tag（指向旧构建 `5fa1daf`）带去发布。
- 发布仓库文件行尾是 LF（开发仓部分文件是 CRLF），同步时按内容归一化，避免整文件行尾噪音。
- `.gitignore` 排除 `config.yml`、`data/`、`.probe/`、`logs/`、`target/`、`node_modules/`、`dist/`、`*.sig` 之外的私钥等——不要 `git add -f` 这些。

## 1. 发布前验证（2026-12-23 已做）

在开发仓，使用 Python 3.11（`E:\ProgramData\Miniconda3\envs\qualiquery\python.exe`；PATH 上的 `python` 是 3.9，**不能用**）：

```powershell
$py = 'E:\ProgramData\Miniconda3\envs\qualiquery\python.exe'
& $py -m pytest -q                 # 437 passed
& $py -m ruff check src tests scripts/make-latest-json.py   # All checks passed
pnpm --dir apps/web build          # vue-tsc + vite build, exit 0
& $py scripts\capability_matrix.py .tmp\CAP-012.md   # 与 docs/CAPABILITY.md 逐字节一致
```

> 本机 `pytest` 与 Vite 在受限沙箱里会因临时目录/子进程 EPERM 出错；用正常权限执行。不要用错误计数当基线。

**打包（仅 NSIS）：**

```powershell
# 先把 conda 的 DLL 目录放进 PATH，再让 conda Python 安装 PyInstaller 后构建 sidecar
# （详见 PACKAGING.md §10「踩坑记录」；否则 _ssl 缺 libssl/libcrypto，启动即失败）
$env:PATH = 'E:\ProgramData\Miniconda3\envs\qualiquery;E:\ProgramData\Miniconda3\envs\qualiquery\DLLs;E:\ProgramData\Miniconda3\envs\qualiquery\Library\bin;' + $env:PATH
& $py -m PyInstaller scripts\qualiquery-server.spec --clean --noconfirm
# 用 conda 环境重建后，复制到 Tauri externalBin 与 target 对应位置，再执行：
#   scripts\desktop-build.ps1 -SkipPythonBuild -SkipWebInstall -Bundles nsis
# 设置 TAURI_SIGNING_PRIVATE_KEY=<仓库外私钥路径>；RUSTUP_HOME/CARGO_HOME 按本机实际。
```

**打包后必验（不可只看构建 exit 0）：**

- `dist\qualiquery-server.exe` 或 `target\release\qualiquery-server.exe` 用独立空 `QUALIQUERY_HOME` 启动 `--help` / `/api/health`，确认返回 `version=0.1.4`；见 `PACKAGING.md` §10。
- `SHA256SUMS.txt` 的哈希 = 安装包实际哈希；`dist\update\latest*.json` 的 `sha256` 与其一致；`.sig` 与 `make-latest-json.py` 产出一致。
- 安装包 fail-safe：**签名、清单、配置接口通过 ≠ 安装/升级/卸载已验收**（见 §6）。

## 2. 同步到发布仓并提交

工作区外的 `HANDOFF-DSH-20261223.md`、本机私有目录、tmp 构建垃圾不要同步。应当同步的是开发仓 `git status` 里除 `HANDOFF-DSH-20261223.md` 与 `pip-build-*` 之外的所有改动和新增文件（v0.1.4 共 47 个路径，以 `git status` 为准）：

- 版本号：`pyproject.toml`、`src/qualiquery/__init__.py`、`server.json`、`apps/web/package.json`、`apps/desktop/package.json`、`apps/desktop/src-tauri/tauri.conf.json`、`Cargo.toml`、`Cargo.lock`
- 更新器：`apps/desktop/src-tauri/src/main.rs`、`src/update.rs`、`capabilities/default.json`、`scripts/desktop-build.ps1`、`apps/web/src/components/settings/UpdateSection.vue`、`apps/web/src/utils/desktopUpdate.ts`、`apps/web/src/pages/SettingsPage.vue`、`apps/web/src/layouts/DefaultLayout.vue`、`apps/web/src/utils/config.ts`、`apps/web/package.json` + `pnpm-lock.yaml`
- 后端：`src/qualiquery/core/config.py`、`src/qualiquery/api/routes_meta.py`、`config.example.yml`
- MCP + Skill：`.agents/skills/qualiquery/SKILL.md`、`src/qualiquery/skills/qualiquery/SKILL.md`、`src/qualiquery/mcp_install.py`、`tests/test_mcp_install.py`、`integrations/mcp-registry/server.json`、`src/qualiquery/main.py`、`src/qualiquery/mcp_server.py`、`tests/test_mcp.py`、`pyproject.toml`
- 脚本/测试：`scripts/make-latest-json.py`、`tests/test_update_config.py`、`scripts/README.md`
- 文档：`README.md`、`README.en.md`、`CHANGELOG.md`、`docs/UPDATE.md`、`docs/RELEASE-NOTES-0.1.4.md`、`docs/PACKAGING.md`、`docs/PUBLISH.md`、`docs/release-readiness.md`、`docs/LAUNCH.md`、`docs/INSTALL-CHECKLIST.md`、`docs/DESIGN.md`、`docs/MCP.md`、`server.json`、`SHA256SUMS.txt`、`.github/workflows/desktop-release.yml`、`apps/desktop/README.md`

同步后在发布仓复核：

```powershell
git -C E:\QualiQuery-release status --short
# 不应出现 config.yml / data / .probe / target / node_modules / *.key / *.bak
git -C E:\QualiQuery-release diff --stat
git -C E:\QualiQuery-release diff --check
```

提交并打 tag（**仅在检查通过后**）：

```powershell
git -C E:\QualiQuery-release add -A
git -C E:\QualiQuery-release commit -m "release: QualiQuery 0.1.4 — 桌面自动更新与 GitHub 镜像回退"
git -C E:\QualiQuery-release tag -a v0.1.4 -m "QualiQuery 0.1.4"
git -C E:\QualiQuery-release push origin main
git -C E:\QualiQuery-release push origin v0.1.4
```

## 3. 打 Release 并上传资产

GitHub → Releases → **Draft a new release** → 选择已有 tag `v0.1.4`，标题 `QualiQuery 0.1.4`，正文复制 [`RELEASE-NOTES-0.1.4.md`](RELEASE-NOTES-0.1.4.md)。上传 assets：

| 文件 | 来源 | 必需 |
| --- | --- | --- |
| `QualiQuery_0.1.4_x64-setup.exe` | `apps/desktop/src-tauri/target/release/bundle/nsis/` | 是 |
| `QualiQuery_0.1.4_x64-setup.exe.sig` | 同目录 | 是（updater 验签） |
| `latest.json` | `dist/update/` | 是（直连清单） |
| `latest-ghproxy-net.json` | `dist/update/` | 是（ghproxy.net 专属清单） |
| `latest-gh-proxy-com.json` | `dist/update/` | 是（gh-proxy.com 专属清单） |
| `SHA256SUMS.txt` | 仓库根 | 是 |

勾选 **Set as the latest release** → Publish。**不要覆盖 / 删除 v0.1.0 的 Release 与资产**。三条 `latest*.json` 与 `.sig`、安装包必须出自同一次构建；发布前用 `scripts/make-latest-json.py --version 0.1.4` 重新生成并比对。

发布后验证：

1. 浏览器打开 `https://github.com/QualiQuery/QualiQuery/releases/latest/download/latest.json`，确认 `version=0.1.4` 且 `platforms.windows-x86_64-nsis` 有 `url/signature`；
2. 打开直连 URL、两个镜像 URL，核对下载到的文件 SHA256 = `C5259D62…FBFE2`（镜像结果随网络波动，可用客户端「探测可用更新源」复测）；
3. 在 v0.1.4 客户端的「设置 → 更新」点检查更新，应提示已是最新；`/api/health` 的 version 应为 0.1.4；
4. 安装 v0.1.0 的旧客户端仍指向旧版本，不自动升级（v0.1.0 没有更新器），发布说明要明确请用户手动安装一次 v0.1.4。

## 4. 仓库设置（v0.1.0 已做，保留）

- Issues / Discussions 已开；Topics：`china` `gov-data` `compliance` `fastapi` `vue` `mcp` `due-diligence` `osint`；Social preview：`docs/brand/social-preview.png`。
- 分支保护：要求 CI 通过再合并；`ci.yml` 会跑 pytest 3.11/3.12、ruff、前端构建、能力矩阵一致性。

## 5. 发布帖（比代码更影响传播）

`docs/LAUNCH.md` 有骨架。第一屏先给结论：一句话（输入公司名/域名 → 带时间戳与证据链的资质矩阵）、硬数字（9 部门 / 21 口径 / 22 渠道行；20/21 口径可用；v0.1.4 安装包 31.51 MiB；437 测试）、一张真实结果图；再讲边界与更新器（v0.1.1 起可应用内更新，当前 0.1.4，含 GitHub 加速镜像回退）。不要写未测过的数字或把“已实现更新器”写成“已完成全套升级验收”。

发布顺序建议：GitHub Release → 即刻/知乎 → V2EX → 少数派（可选）。

## 6. 发布后 72 小时

盯三类 issue：某口径查不到（先跑 `scripts/field_coverage.py` / 看是否源站改版）；Windows 装不上或杀软报错（未 Authenticode 签名，给 SHA256）；是否支持某省（roadmap，指 `docs/DESIGN.md`）。

## 7. 仍未做（诚实清单）

- 干净 Windows 虚拟机的「安装 → 升级 → 卸载」验收未做，见 [`INSTALL-CHECKLIST.md`](INSTALL-CHECKLIST.md)。
- v0.1.4 自动更新只验证了签名、清单、配置与冻结 sidecar；真实旧版→新版的 NSIS `/UPDATE` 自动升级待下一版发布实测（v0.1.0 没有更新器，不能作为起点）。v0.1.4 还要在 Windows 上实测“检查更新 → 下载 → 安装”。
- 安装包未做 Windows Authenticode 代码签名，SmartScreen 提示可能仍在。
- 三个口径需浏览器内核（源码 `pip install -e ".[browser]"` 可用；安装包与 Docker 不内置）。
- 软著未接入；增值电信实时查询需人工 7 位码。
- v0.1.1 已发布并保留；v0.1.4 与 PyPI 0.1.4 同样已发布。若此页与 GitHub/PyPI 实际显示不一致，以线上为准。
