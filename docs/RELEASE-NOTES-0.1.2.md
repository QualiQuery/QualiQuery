# QualiQuery 0.1.2

> **首次上 PyPI** + **重打 Windows 安装包** + DSH 改走官方 MCP 连接器。

发布日期：2026-12-26

## 升级与校验

| 项 | 值 |
| --- | --- |
| PyPI（首次发布） | `qualiquery==0.1.2`；带 MCP 用 `qualiquery[mcp]==0.1.2` |
| Windows 安装包 | `QualiQuery_0.1.2_x64-setup.exe` · **27,427,269 B / 26.16 MiB** |
| SHA256 | `8345F936537C13155F42BCE24363EA19BE27887117DC7C5B4A64195D8AAA508F` |
| 更新签名 | 同目录 `QualiQuery_0.1.2_x64-setup.exe.sig`（minisign / Tauri updater） |
| 更新清单 | `latest.json`、`latest-ghproxy-net.json`、`latest-gh-proxy-com.json` |

0.1.1 客户端可通过内置更新器自动升级到 0.1.2（Windows NSIS）。0.1.0 没有更新器，请手动安装一次新版。

```powershell
Get-FileHash .\QualiQuery_0.1.2_x64-setup.exe -Algorithm SHA256
# 应等于上面的 SHA256
```

## 新增：PyPI 首发

```bash
uvx --from "qualiquery[mcp]==0.1.2" qualiquery mcp        # 直接作为 MCP server 启动
pip install "qualiquery[mcp]==0.1.2"                        # 或装进自己的环境
qualiquery mcp-install                                      # 再一键写入 9 个 AI 客户端配置 + Skill
```

- `qualiquery` 包（含 `mcp` extra、`py.typed`、Agent Skill 文件）本次首发到 PyPI。
- `pip install qualiquery` 只装核心；用 MCP 请显式带 `[mcp]`。
- README 的 Cursor / VS Code 安装按钮、`docs/MCP.md` 的手动配置命令改为 PyPI `==0.1.2` 路径；Git 直装仍可用（`@v0.1.2`）。

## 更新：Windows 安装包 0.1.2

- 重打 PyInstaller sidecar：`qualiquery-server.exe` = 25,001,343 B（0.1.1 为 24,952,801 B），
  `/api/health` → `{"status":"ok","version":"0.1.2","sources":12}`；`/api/config` 的 update 配置、PUT 修改、非法值 400、根页面 200 全部复测通过。
- Tauri/NSIS 安装包 **27,427,269 B / 26.16 MiB**（0.1.1 为 27,378,268 B / 26.11 MiB）；
  `.exe.sig` 用内嵌公钥独立验证：文件签名 OK、trusted comment OK、篡改 1 字节被拒。
- `SHA256SUMS.txt`、`latest*.json`（0.1.2）与安装包、`.sig` 一致；镜像 URL 指向 `v0.1.2`。
- 版本号统一 0.1.1 → 0.1.2（pyproject / `__version__` / server.json / MCP Registry 草稿 / 桌面与 Web 包 / `tauri.conf.json` / Cargo）。

## 修正：DSH 走官方 MCP 连接器，不再生成插件 bundle

- **删掉旧的 DSH 插件 bundle 方案**（不再生成 `dsh-bundle/qualiquery-dsh`、`package.json`/`index.js` 插件、`plugin_manager install_bundle` 文案）。
- `qualiquery mcp-install --client dsh` 现在向 DSH profile 的 `cordis.patch.yml` 写入/更新**官方连接器行**（与「连接器 → 自定义 MCP 服务器 → 添加 MCP 服务器」写入的一致）：
  - `id: mcp-server-qualiquery`
  - `name: '@deepseek-ai/dsh-mcp-manager/server'`
  - `config: { serverName: qualiquery, transport: stdio, command/args, env, cwd, toolCallTimeoutMs: 190000 }`
- 不改 profile 的 `package.json` / `dsh.profile.bundles`，不装第三方插件；保留原 `cordis.patch.yml` 其它 rows 与注释；同级备份 `.qualiquery.bak`；幂等；`--uninstall` 移除该行。
- profile 定位：`DSH_PROFILE_DIR` > `$DSH_HOME/profiles/$DSH_PROFILE` > `~/.dsh/profiles/desktop`。
- 生效：重启 DSH 或新开会话；在「插件 → 连接器」中应能看到自定义服务器 `qualiquery`，测试连接返回 5 个工具。若 Connectors 标签未出现，在「插件 → 实验性插件」启用 `@deepseek-ai/dsh-client-ui-connectors`。

## 修正：`mcp-install` 安全与兼容（来自独立审查的回归）

- 保留用户已有 `qualiquery` 条目中的自定义字段（`timeout` / `disabled` / 额外 `env`；Codex 的 `startup_timeout_sec` 等），只更新本工具管理的 command/args/env 键。
- JSON/TOML 合并时保留其它 servers、注释、顶层键；TOML 多行字符串里的伪表头不误判。
- `COPILOT_HOME` / `CODEX_HOME` 环境变量参与 VS Code / Codex 的路径与探测。
- MCP 依赖预检：运行 `mcp-install` 的 Python 环境没装 `mcp` 时直接报错并提示 `pip install -e ".[mcp]"`，不写出注定起不来的配置。
- 移除 DSH bundle 代码后对应安全风险（symlink 逃逸/误删）一并消失；其它客户端仍保持备份、原子写、幂等与损坏文件不覆盖。

## 验收（本机，2026-12-26）

| 项 | 结果 |
| --- | --- |
| 全量测试 | **428 passed**（`tests/test_mcp_install.py` 77 项） |
| Ruff | All checks passed |
| 能力矩阵 | 与 `docs/CAPABILITY.md` 逐字节一致 |
| 安装包签名 | `FILE_SIGNATURE_OK` / `TRUSTED_COMMENT_SIGNATURE_OK` / `TAMPER_REJECTED_OK` |
| 打包后 sidecar | `/api/health` → `version=0.1.2, sources=12`；update 配置读写与非法值拒绝均通过 |
| PyPI | （发布后补：`pip index versions qualiquery` / `uvx --from "qualiquery[mcp]==0.1.2" qualiquery version`） |
| CI | push 后 GitHub Actions `ci` 应通过（发布后看 run 状态） |

**仍未验证/未做**：

- 干净 Windows VM 的安装/升级/卸载；
- 真实「0.1.1 → 0.1.2」自动更新（客户端“检查更新 → 下载 → 安装”）；
- Claude Code / Codex / Cursor / VS Code 等真实 GUI 逐个点按钮；
- DSH 连接器行写入后的**真实重启验证**（本次只验证文件格式/测试；未重启当前 DSH 会话来现场查看 5 个工具）。
- Windows Authenticode 代码签名仍没有（SmartScreen 可能提示）；updater 的 minisign 签名不是代码签名。

## 已知边界（未变）

- 只走公开查询入口；不绕过登录/付费墙/实名；不接第三方打码。
- 增值电信实时查询需人工输入 7 位码；软著未接入；药监 NMPA、海关、专利需要浏览器内核（安装包与 Docker 不内置）。
- 覆盖不均：食品生产仅甘肃、食品经营仅重庆、广电名录仅在京中央单位；查不到 ≠ 没有资质。

详见 [MCP.md](MCP.md)、[UPDATE.md](UPDATE.md)、[PACKAGING.md](PACKAGING.md) §11、[CAPABILITY.md](CAPABILITY.md)。
