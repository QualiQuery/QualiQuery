# 发行验收记录

## 0.1.7 发布复核

[发行说明](RELEASE-NOTES-0.1.7.md) · [13 个附件](releases/v0.1.7.sha256) · [验签](CODE-SIGNING.md) · [安装记录](INSTALL-CHECKLIST.md)

- 标签 `v0.1.7` 指向 `1bcfa5066f750046ccbe5ffaefc8ed7e585d05f4`。[CI](https://github.com/QualiQuery/QualiQuery/actions/runs/53256273262)、[Windows 构建与安装](https://github.com/QualiQuery/QualiQuery/actions/runs/53256324436)和 [MCP Registry 发布](https://github.com/QualiQuery/QualiQuery/actions/runs/53257783210)均通过。发布前本地 Python 3.11 和 3.12 各通过 647 项，Rust 通过 5 项。补充本版下载清单测试后，两套 Python 环境各通过 648 项。
- [PyPI wheel](https://pypi.org/project/qualiquery/0.1.7/) 与 CI 构建产物的 SHA256 一致。已核对 GitHub 附件哈希、两份 Sigstore 构建证明、Tauri 更新签名及三份更新清单。Windows 尚无 Authenticode 发布者签名。
- Windows 安装版和 uv 工具的 `mcp-doctor --json` 均返回 0.1.7、7 个工具、9 个部门、16 个类别、12 个来源。新建 Codex 临时会话，调用 `quali_institutions`、`quali_demo` 和 `quali_plan`，核对虚构记录中独立的主体与产品字段，以及算法备案计划的目标 `cac/algorithm`。该流程只验证离线接入。
- 本机从开发预览版升级后，手动移出与旧预览版逐字节相同的 146 个残留文件。除卸载程序外，安装目录的 284 个文件与 MSI 文件表中的路径和大小一致。用独立数据目录验证 `--browser manual`、健康检查、首页、演示页和退出后的端口释放。未实测 MSI 安装卸载或正式版原生窗口交互。

## 0.1.6 发布复核

[发行说明](RELEASE-NOTES-0.1.6.md) · [13 个附件](releases/v0.1.6.sha256) · [验签](CODE-SIGNING.md) · [安装记录](INSTALL-CHECKLIST.md)

- 标签指向 `c746643f477f1e0bc51fba752a04f5fc6ea47dba`。[CI](https://github.com/QualiQuery/QualiQuery/actions/runs/53109947598) 和 [Windows 构建](https://github.com/QualiQuery/QualiQuery/actions/runs/53110009773) 均通过。发布前本地 Python 3.11、3.12 分别通过 610 项，3.11 覆盖率 80.14%。
- 从 PyPI 下载的 wheel 与 CI 产物哈希相同，用 uvx 和缓存依赖离线启动后，自检返回 7 个工具、9 个部门、16 个类别、12 个来源。[MCP Registry 发布](https://github.com/QualiQuery/QualiQuery/actions/runs/53111416254)使用固定版本的 uvx 启动命令。
- 隔离目录中用 Codex CLI 验证配置预览、安装、重复安装、工具调用与卸载。离线演示和计划不检验真实上游可用性。Cursor 和 VS Code 的按钮参数可用自动测试解码核对，实际客户端安装需另测。
- 桌面安装器的更新签名和三份清单已核对。Windows 暂无 Authenticode 发布者签名。

## 0.1.5 发布复核

[主分支构建 6705d8d](https://github.com/QualiQuery/QualiQuery/actions/runs/53087963892)通过 Python 3.11 和 3.12、前端、能力矩阵及 Docker 持久化检查。发布仓另行重建 NSIS、便携 ZIP 和含前端的 wheel，逐文件核对 99 项 Web 资源。用客户端原公钥验证了 NSIS 更新签名。正式文件见[完整校验和](releases/v0.1.5.sha256)与[签名证明](CODE-SIGNING.md)。已验证托管 Windows 环境下的静默安装与卸载，原地升级会遗留旧版 Web 文件，详见[安装测试记录](INSTALL-CHECKLIST.md)。尚无 Authenticode 证书签名。

## 已发布的 0.1.4

[发行说明](RELEASE-NOTES-0.1.4.md)记录了 2026-12-26 发布的 Windows 安装包、PyPI 包和 MCP Registry 条目。DSH 连接器使用 stdio。该版验证过 DSH 热加载，完整重启和其他客户端逐一安装仍需单独验证。

本轮复核本地留存的 `QualiQuery_0.1.4_x64-setup.exe`，SHA256 与[当时的校验和文件](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.4/SHA256SUMS.txt)一致。用该安装包及已有更新签名在临时目录生成了直连和两个镜像的更新清单。签名校验历史见[更新文档](UPDATE.md)。这些结果只适用于该版产物。

## 开发版 0.1.5 的本地检查

2026-12-31 在 Windows 上将候选补丁应用到基于 `b8452ab` 的独立副本。Python 3.11 和 3.12 分别通过 **516 项**，3.11 语句覆盖率 **78.98%**。发布候选提交确定后须重新运行 CI，并记录提交号、执行结果和对应产物。

| 检查 | 本轮结果 | 适用范围 |
| --- | --- | --- |
| Python 3.11 / 3.12、Ruff | 通过 | 依据 `uv.lock` 导出的哈希清单安装依赖，运行后端测试和离线适配器示例。测试未查询真实企业。 |
| MCP | 通过 | 源码、新冻结的桌面后端、便携程序和 wheel 通过 stdio 初始化、五个工具枚举及机构目录调用。已安装的 wheel 在独立目录使用真实 CLI 启动，并完成 MCP HTTP 会话。 |
| Web | 通过 | Vue 类型检查和生产构建通过。Chrome 验证了中英文断网演示、筛选、导出、打印布局、移动导航、合成数据回放、证据读取与同类证号状态互换。离线 HTML 在断网及禁用脚本的浏览器中仍能阅读和生成 PDF。速查和工作台另有独立模拟测试。 |
| 含 Web 的 wheel | 通过 | `scripts/build_wheel.py` 在临时目录构建，逐文件校验 Web 资源与 Skill。独立 Python 3.11 环境通过依赖检查、stdio 握手、内置页面的 Chrome 查询和快照回放。在源码目录外启动 `qualiquery serve`，确认首页、演示、查询计划及 MCP HTTP 的五个工具均可用。 |
| Windows 便携版 | 通过 | 全量解压后，在仅保留 Windows 系统路径的环境中读取 5 行虚构 XLSX，检查 Web、MCP 和退出。ZIP 内无用户配置和数据库。逐一比对便携包、wheel 与本地构建的 99 项 Web 文件。 |
| Rust 桌面壳与 NSIS | 构建通过 | Windows MSVC、Cargo 1.100.1，独立目录重新编译 release 并生成未签名的 NSIS 预览。核对打包脚本内的 99 项 Web 资源和冻结后端。不含 MSI、安装和应用内升级测试。 |
| Docker | 部分验证 | 离线导出锁定依赖成功，包含 MCP 与 XLSX 解析依赖。本机 Docker 服务未运行，镜像构建与启动待验。 |

**公开名录抽查**。读取[广电总局公告](https://weihu.nrta.gov.cn/art/2026/1/5/art_35_72263.html)的 XLSX 附件，名录截至 2025-12-31。解析、入库、旧库副本迁移后均有 97 行。在独立本地索引按主体抽查一条，命中 1 条，已核验有效 0 条。快照保留名录截止日和采集时间。此次抽查只覆盖该附件，无法据此外推其他数据源可用率。

**快照对照**。先按同一查询词、解析主体和查询范围筛选，再列出最多 24 份其他快照。对照时按来源、类别和证号比较，缺证号时只比较分类汇总。主体待核、索引待刷新、未取全及失败的口径标为无法比较。回放读取规范化记录和原报告，原始字段按证据保留期另外保存。旧版本只存摘要的历史不能还原为快照。

### 复查命令

在独立源码副本、临时数据目录中执行，避免读写日常使用的缓存与配置。以下示例使用 PowerShell、Python 3.11、uv、Node.js 22 和 pnpm 9.15.4。

```powershell
$env:QUALIQUERY_HOME = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))).FullName
uv sync --locked --python 3.11 --extra dev --extra mcp --default-index https://pypi.org/simple
uv run --no-sync python -m pytest -q --cov=qualiquery --cov-fail-under=60
uv run --no-sync ruff check src tests examples scripts/mcp_smoke.py scripts/report_smoke.py scripts/build_wheel.py scripts/docker_smoke.py scripts/build_portable.py scripts/portable_server.py scripts/desktop_server.py scripts/bundle_ui.py scripts/workbench_smoke.py scripts/serve_smoke.py scripts/check_desktop_bundle.py
uv run --no-sync python examples/adapter_demo.py
uv run --no-sync python scripts/mcp_smoke.py
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build
pnpm --dir apps/web demo:build
python scripts/build_wheel.py
uv sync --locked --no-install-project --extra browser --extra mcp --default-index https://pypi.org/simple
uv pip install --no-deps dist/wheel/qualiquery-0.1.5-py3-none-any.whl
uv run --no-sync python -I scripts/serve_smoke.py
uv run --no-sync python -m playwright install chromium
uv run --no-sync python scripts/workbench_smoke.py
uv run --no-sync python scripts/report_smoke.py --packaged --demo apps/web/dist-demo/index.html
```

桌面开发环境已有 Rust 依赖缓存、Tauri 的 Windows 后端二进制与 Web 资源时，可在仓库根目录单独检查。若 MSVC 报临时文件写入失败，先确认 `TEMP` 与 `TMP` 指向可写目录。

```powershell
cargo check --manifest-path apps/desktop/src-tauri/Cargo.toml --locked --offline --jobs 2
uv run --no-sync python scripts/mcp_smoke.py --sidecar dist/qualiquery-server/qualiquery-server.exe --check-no-temp
```

如需从源码试打本地 NSIS，先激活已安装项目与 desktop、mcp 依赖的虚拟环境，执行 `pwsh -File scripts/desktop-build.ps1 -UnsignedPreview -SkipPythonInstall -Bundles nsis`，再运行 `python scripts/check_desktop_bundle.py --preview`。预览产物独立写到 `dist/desktop-preview`，不生成更新签名。便携版另需 xlsx 依赖，构建步骤见[脚本说明](../scripts/README.md)。

## 发布前检查清单（2026-12-31 存档）

- [ ] **版本与制品**。在同一候选提交核对 Python、Web、Tauri 和 Registry 版本。记录 CI 运行链接。用全新环境安装候选 wheel，验证 Skill、MCP 握手与缺依赖时的提示。
- [ ] **桌面安装**。重新构建 MSI、NSIS 和冻结后端，核对 SHA256、NSIS 更新签名及三个清单的下载地址。按[干净 Windows 验收清单](INSTALL-CHECKLIST.md)替换成候选版文件名和校验和，实测安装、启动、升级、卸载。
- [ ] **应用内更新**。从已安装的 0.1.4 在测试环境走完检查、下载、验签、安装、重启和版本回读。历史测试仅证明过旧版本安装器能替换文件。桌面自动化会话曾在 Tauri 初始化时报 Windows 错误 5，完整流程待交互式桌面验证。
- [ ] **签名说明**。0.1.4 未做 Windows Authenticode 签名。候选版须单独核对发布者签名与系统提示。更新器的 minisign 签名只用于更新包校验。桌面发布工作流缺少更新签名密钥时会停止。
- [ ] **真实客户端与镜像**。用独立配置验证 DSH 从 stdio 迁到 HTTP 后的首次连接、重启、端口变更与恢复。逐一核对对外推荐的客户端安装入口。构建 Docker 镜像并检查首页、健康接口和持久化。
- [ ] **真实数据源**。在允许的公开入口小范围复核目标口径，记录时间、版本、缓存或快照状态、成功和失败原因。按[能力矩阵](CAPABILITY.md)披露地域限制、人工验证、未接入口径与浏览器依赖。虚构演示和离线测试均不能证明外部来源实时可用。
