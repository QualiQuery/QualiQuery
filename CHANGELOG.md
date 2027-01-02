# 更新日志

格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)；版本号语义参考 SemVer。

## [0.1.7](docs/RELEASE-NOTES-0.1.7.md) · 网信办备案分列与 Windows 启动修复 · 2027-01-02

- 网信办记录分别提供登记主体和产品名称。单查、批量和主体报告保留原始范围，避免将产品名称计为主体命中。
- 修复在仓库内虚拟环境配置 MCP 时的路径判断。同步更新九种客户端接入指南和一键安装链接。
- 桌面后端改用目录分发，支持独立数据目录和本机浏览器模式。安装及卸载时核对 Windows 登记信息。

## [0.1.6](docs/RELEASE-NOTES-0.1.6.md) · MCP 快速接入 · 2027-01-01

- AI 客户端可调用 `quali_demo` 离线检查虚构报告，用 `quali_plan` 预览范围、域名解析、来源要求和跳过原因。新增 `quali_audit` 提示模板与 `qualiquery://guide` 证据判读资源。
- 七个工具同时提供结构化结果和兼容的 JSON 文本。单项查询支持部分来源分页，单项与批量默认精简记录，依赖原始业务字段的调用方请显式传 `include_payload=true`。指定无效来源会返回错误。
- `qualiquery mcp-doctor --json` 在独立临时目录验证 stdio。安装器保护冲突配置，设置页可按当前 HTTP 端口复制客户端配置和首条提示词。
- 主体查询默认进程内执行。显式配置 `QUALIQUERY_API_URL` 会向指定服务发送查询词，失败不回退。新增覆盖情况、证据类型和报告截断提示。
- Windows 新安装器清理从 0.1.4 升级残留的旧网页资源。原 0.1.5 发行文件保持不变。

## 0.1.5 Windows 便携版 r2 · 2027-01-01

- 修复系统默认编码无法表示中文时，便携版在重定向输出下启动失败的问题。发布包名称以 `-r2.zip` 结尾。

## [0.1.5] · 2027-01-01

### 安装和演示

- 新增 `scripts/build_wheel.py`。CI 构建含 Web 资源与 Skill 的 Python 安装包，并在独立环境中对安装后的包运行 MCP 和浏览器检查。
- 新增 Windows 便携版构建与验收，内置广电 XLSX 名录解析。桌面安装器明确映射 Web 资源目录，冻结后端兼容旧目录。Docker 从同一脚本构建 wheel，CI 检查容器重建后的数据持久化。
- 窄屏使用抽屉导航，保留报告正文宽度。

### 查询报告

- 网页和 API 支持按资质类别查询，提交前可预览机构、来源和跳过原因。MCP 增加类别目录，显式空范围返回输入错误。
- 旧 SQLite 库自动升级，保留原历史编号，新编号可能跳升。工作台保留状态依据和原始观测时间。回放时可逐条读取经过完整性校验的本地证据。
- 支持从 `/demo` 体验虚构报告，或构建可离线使用的中英文 HTML，支持筛选、打印与 Markdown 导出。
- 样例和旧分享链接只预填。使用首次响应导出 Markdown 或可离线阅读、打印的单文件 HTML，后者不含脚本与原始响应。
- 开启历史后可回放报告，按相同主体、查询词和范围筛选对照快照，再按来源、类别、证号比较。无法比较的口径单列。报告快照随历史清理，提取的证据按独立策略留存。
- 域名主办单位不唯一或结果不完整时停止推断。不将仅匹配产品名的记录归给企业。同类证号出现有依据的状态冲突时，单列待核。
- 修正企业名误判为证号、仅命中被标成有效、缓存跨日状态失真、不同输入类型混用缓存及首次并发写入失败。
- 名录截止日和采集时间分别展示。索引按类别和证号去重，无证号时按主体识别。旧快照和并发任务不会回退已完成的进度。
- 更新解析规则的适配器已递增版本。新写入的缓存带版本，版本变化后重新取数。缺少版本信息的历史缓存按兼容规则读取，不给旧观测补填当前适配器版本。
- 桌面构建支持隔离的 `-UnsignedPreview`，CI 核对 NSIS 的 Web 资源和冻结后端。修复 GitHub 问题表单的 YAML 格式。
- 速查、工作台和移动视图补齐未取全提示、未知总数分页、批量上限和历史筛选保护。
- ICP 和网信办公示披露分页缺口与局部失败。海关索引先按类别筛选再分页。区分空索引、未命中和查询失败，纠正索引刷新命令。
- MCP 按请求类别规划任务，等待队列计入总时限，批量输出标记截断。新增离线适配器样例、浏览器回归与 stdio 握手检查。

### MCP 本地服务

- `serve` 在 `mcp.enable=true` 时随主服务启动内嵌 streamable-HTTP MCP（同进程、独立端口，固定回环 `127.0.0.1:<mcp.port>/mcp`），退出时一并关闭；`McpHttpRuntime` 支持幂等 apply、端口变更自动重建、端口占用/缺少 `[mcp]` 依赖只记状态不拖垮主服务。
- `/api/config`：PUT 保存后立即启停或重建内嵌 MCP HTTP（无需重启主服务）；GET 增加 `mcp_http` 运行状态（running/host/port/url/error）。`restart_required` 仍只对应 system.host/port。
- `mcp.enable` 默认改为 `true`，`config.example.yml` 同步；独立 `qualiquery mcp-http` 的默认绑定改为 `127.0.0.1`（不再默认 `0.0.0.0`，符合安全守卫）。
- DSH 连接器（`mcp-install --client dsh`）**默认写 streamable-HTTP**：`url: http://127.0.0.1:<mcp.port>/mcp`，端口取数据目录 `config.yml` 的 `mcp.port`（默认 16182）；不再写 command/args/env/cwd。已有 stdio 行再次安装会原地迁移；其它客户端保持 stdio。

### 测试

- 新增 `tests/test_mcp_http_runtime.py`（默认值、真实启停/重启/端口占用、`/api/config` 实时联动）；`tests/test_mcp_install.py` 更新为 DSH HTTP 契约。

## [0.1.4] — 2026-12-26

**修复 DSH MCP 连接器写错 patch 格式（hotfix）**；PyPI 0.1.4 / 安装包 / MCP Registry 0.1.4 重新发布。
`pytest -q` **437 passed**（`tests/test_mcp_install.py` 86 项）。

### 修复

- **DSH `mcp-server-qualiquery` 必须写在顶层 `- insert:` 列表内**。0.1.3 写成顶层直接 `- id:` 项，被 DSH Loader 当作不存在的 row override 而忽略；重启后工具未加载。0.1.4 按 DSH 0.3.0-rc.5 `ConfigEditor.insert` 格式写入/更新：
  ```yaml
  - insert:
    - id: mcp-server-qualiquery
      name: '@deepseek-ai/dsh-mcp-manager/server'
      config: ...
  ```
  共享 insert 列表保留其它 rows；旧 direct 行安装时迁移、卸载可移除；多匹配报错不写；备份/幂等/dry-run 保留。
- 实测：迁移真实 profile 后 DSH watcher 热加载，`Config.listConfigs` 出现 `include:mcp-server-qualiquery`（schema），当前会话实际出现 MCP server `qualiquery` 的 5 个只读工具；不改 profile bundles、不装插件。
- `docs/MCP.md` 的 DSH YAML 示例修正为 `insert:` 包装，并加失败原因说明。

### 重新发布

- 安装包 **0.1.4**：33,041,276 B / 31.51 MiB，SHA256 `C5259D628657B4E70B4B09EA01F96040D28434F37BCA78811D7F811C4F9FBFE2`；sidecar 30,738,464 B；签名/清单/校验和已验证。
- PyPI `qualiquery==0.1.4`（wheel 241,497 B / sdist 283,042 B）已上传；MCP Registry `io.github.QualiQuery/qualiquery` 更新 0.1.4。
- 真实更新实测：`0.1.2` NSIS 安装在测试目录后执行已发布 `0.1.3` 安装包 `/S /UPDATE` → rc 0，文件真实更新为 0.1.3（sidecar 30,734,883 B）。**未完成** UI 全链路：自动化会话中启动桌面 exe 在 Tauri setup 报 `拒绝访问 (os error 5)`（0.1.0 备份、0.1.3 构建均同）；SmartScreen 对未签名 exe 提示。无 Authenticode 证书，代码签名未做。

## [0.1.3] — 2026-12-26

**桌面安装包内嵌 MCP server / CLI；PyPI 0.1.3；MCP 官方 Registry 工作流。**
`pytest -q` **428 passed**。

### 新增

- **桌面安装包内嵌 MCP**：`qualiquery-server.exe` 在 Tauri `--host/--port` 启动时仍是 FastAPI sidecar；首参是子命令时转 `qualiquery.main.main`，支持 `mcp` / `mcp-http` / `mcp-install` / `version` / `sources`。冻结环境 `mcp-install` 写 `command=<sidecar exe>, args=["mcp"]`。
- 构建 venv 安装 `mcp>=2,<3` 后重打 PyInstaller sidecar：**30,734,883 B**（+5,733,540 B）；冻结 sidecar 实测 MCP stdio `initialize` + `tools/list` 5 个只读工具，serverInfo.version=0.1.3。
- **NSIS 安装包 0.1.3 重建**：**33,036,746 B / 31.51 MiB**，SHA256 `D29A27516039384100015067EF1ED24D7606B15CDCC0A9EE5966DE2BA5B52464`；签名独立验证三通过；updater 三清单 `--version 0.1.3`（URL 指向 v0.1.3）；`SHA256SUMS.txt` 更新。安装包因内嵌 MCP 超出 ≤30 MB 体积目标（31.51 MiB）。
- **PyPI `qualiquery==0.1.3`**（wheel 240,677 B / sdist 280,455 B）已上传。
- **MCP 官方 Registry**：`integrations/mcp-registry/server.json` 升到 0.1.3；新增 `.github/workflows/publish-mcp-registry.yml`（mcp-publisher v1.8.43 校验下载、`validate`、`login github-oidc`、`publish --skip-existing`）。
- DSH 连接器文档/实现保持 0.1.2 的官方 Connector 行方案；`--uninstall` 保留其它 rows。

### 已知限制

- 真实 Windows 客户端应用内更新实测、干净 VM、MCP Registry 首次工作流结果、DSH 重启后连接器加载验证见发行前验收记录 / Release notes；未完成前不要视为通过。
- 安装包仍无 Authenticode 代码签名。

## [0.1.2] — 2026-12-26

**首次发布到 PyPI；重建 Windows 安装包；DSH 改用官方 MCP Connectors（不再生成插件 bundle）。**
`pytest -q` **428 passed**（`tests/test_mcp_install.py` 77 项）。

### 新增

- **PyPI 首发**：`qualiquery==0.1.2`（wheel 240,550 B、sdist 280,346 B）。`pip install "qualiquery[mcp]==0.1.2"` / `uvx --from "qualiquery[mcp]==0.1.2" qualiquery mcp` 可用；`mcp` 仍是 optional extra（用 MCP 必带 `[mcp]`）。
- **Windows 安装包 v0.1.2 重建**：27,427,269 B / 26.16 MiB，SHA256 `8345F936537C13155F42BCE24363EA19BE27887117DC7C5B4A64195D8AAA508F`；sidecar 25,001,343 B（含最新 MCP/DSH 代码与包内 `SKILL.md`），打包后 `/api/health` = 0.1.2。updater 清单改为 `v0.1.2`（0.1.1 客户端可收到 0.1.2）。
- **`mcp-install --client dsh` 走官方 MCP 连接器**：向 DSH profile 的 `cordis.patch.yml` 写入/更新连接器行 `mcp-server-qualiquery`（`@deepseek-ai/dsh-mcp-manager/server`，stdio，`serverName: qualiquery`，`toolCallTimeoutMs: 190000`），等同 Connectors UI 的「添加 MCP 服务器」。**不再生成 `dsh-bundle` 插件文件、不改 `dsh.profile.bundles`、不调用 plugin_manager**。保留其它 rows/注释、备份、幂等、`--uninstall` 可移除；`DSH_PROFILE_DIR` / `DSH_HOME` / `DSH_PROFILE` 定位 profile。
- README 的 Cursor / VS Code 安装按钮改用 PyPI `qualiquery[mcp]==0.1.2`；`docs/MCP.md` 增加 Connectors 说明、连接器行格式、参数与排错。

### 修正

- `mcp-install` 保留已有 `qualiquery` 条目的用户自定义字段（`timeout` / `disabled` / extra `env`；Codex `startup_timeout_sec` 等），只更新本工具管理键；TOML 合并/替换仍保留注释和其它表。
- `COPILOT_HOME` / `CODEX_HOME` 参与路径与探测；`--data-dir` / `QUALIQUERY_HOME` 场景下 DSH 的配置不再依赖数据目录父级。
- `mcp-install` 预检 `mcp` 依赖：运行环境缺 `[mcp]` 时直接报错，不写必然无法启动的配置。
- 清理旧 DSH bundle 代码（连同其 symlink 写入/误删风险）；其它客户端保持备份、原子写、幂等、损坏不覆盖。
- 版本号 everywhere 0.1.1 → 0.1.2（含 MCP Registry 草稿、Cargo.lock）；更新文档数字（428 passed / 26.16 MiB / 新 SHA）。

### 已知限制

- PyPI 0.1.2 已发布；MCP Registry 的 `integrations/mcp-registry/server.json` 仍是草稿（尚未 `mcp-publisher publish`）。
- 安装包未在干净 Windows VM 验收；真实 0.1.1→0.1.2 应用内自动升级、真实 GUI 客户端逐一点击、DSH 重启后连接器现场工具列表仍未验证。
- 安装包仍无 Authenticode 代码签名；Docker 镜像本轮未重建；真实政府站查询本轮未重跑。

## [0.1.1] — 2026-12-23

新增 **MCP + Agent Skill 一键接入**、桌面端**自动更新**与**GitHub 加速镜像回退**；修复文档数字漂移。
`pytest -q` **412 passed**（新增 12 项更新器测试 + 61 项 MCP 接入测试）。

### 新增

- **AI 一键接入（MCP + Skill）**：
  - 真源 Skill `.agents/skills/qualiquery/SKILL.md`（Agent Skills 规范；包内副本由测试保证一致）：何时用、工具路由、怎样读 `ok=false` / `records_count=0` / `status_basis` / `related` / `skipped`、错误恢复与边界声明；
  - `qualiquery mcp-install`：自动检测本机已安装的客户端（Claude Code / Codex / Cursor / VS Code / Cline / Claude Desktop / Windsurf / Gemini CLI / DSH），把 MCP 配置 + Skill 一次写入；`--client` / `--all` / `--scope user|project` / `--dry-run` / `--json` / `--list-clients` / `--uninstall` / `--data-dir`；改前备份 `<配置>.qualiquery.bak`、原子写、幂等、损坏配置不覆盖；
  - DSH：`--client dsh` 生成 MCP+Skill 本地 bundle（`package.json`、`cordis.patch.yml`、`index.js` Host skill 插件、`assets/SKILL.md`），DSH UI 一次「添加插件」安装；不改 profile；
  - `docs/MCP.md` 重写：一键安装、各客户端路径与 scope、DSH、Cursor/VS Code 安装链接、手动配置、验证、排查；
  - 为官方 MCP Registry 预备 `integrations/mcp-registry/server.json`（`2025-12-11` schema，`io.github.QualiQuery/qualiquery`，PyPI `qualiquery[mcp]`，uvx stdio）以及 README 的 `mcp-name` 标记；**尚未上传 PyPI，也未 `mcp-publisher publish`**。
- **修复 MCP `quali_entity` 的证据字段**：此前裁剪 `payload` 时把 `status_basis` / `related` / `match_kind` / `observed_at` / `confidence` 一并剥掉，模型无法解释结论来源。现在这些字段保留，只有大 `payload` 被剥离；`tests/test_mcp.py` 加了回归断言。
- **桌面自动更新**（Windows NSIS，v0.1.1 起）：接入 `tauri-plugin-updater 2.14.1` 与
  `tauri-plugin-process 2.4.0`。设置页新增「更新」tab：显示当前版本，**检查更新 → 下载更新 →
  立即安装并重启**，并显示下载进度与验签状态；启动时按 `update.auto_check` 自动检查一次，
  发现新版只通知，不静默安装。
- **更新包验签**：minisign 公私钥对（私钥在仓库外，公钥写入 `tauri.conf.json → plugins.updater.pubkey`）；
  `createUpdaterArtifacts: true`，安装前由 updater 用内嵌公钥校验安装包签名，校验失败拒绝安装。
- **GitHub 加速镜像回退**：默认 `mirror: auto` 先试 GitHub 直连，再依次回退到 2026-12-23 实测可用的
  `ghproxy.net`、`gh-proxy.com`；每个镜像有专属清单 `latest-<slug>.json`（安装包 URL 同前缀）。
  每个候选均验签；「探测可用更新源」可随时复测。
- **`update` 配置分组**：`auto_check` / `channel`（仅 stable）/ `mirror`
  （`auto` | `direct` | `ghproxy.net` | `gh-proxy.com`）/ `endpoint`（自定义 https 清单，覆盖内置源）。
  `GET/PUT /api/config` 可读写，非法值被 pydantic 拒绝。
- **`scripts/make-latest-json.py`**：从安装包与 `.exe.sig` 生成 `latest.json`、镜像专属清单，
  校验 `SHA256SUMS.txt`；自带 12 条测试覆盖（`tests/test_update_config.py`）。
- **`docs/UPDATE.md`**：机制、配置、镜像实测、清单格式、签名密钥保管与发布步骤。

### 修正

- `README.md`：MCP 工具数「四个」→ 五个；Docker/安装包缺浏览器内核的口径由「两个」改为实际三个
  （药监局 NMPA、海关、专利，需源码 `pip install -e ".[browser]"`）。
- `docs/MCP.md`、`server.json`：清理已删除的企业信用信息口径残留（示例与 `MANUAL_ONCE` 说明）。
- `CHANGELOG.md` 0.1.0 条目、`docs/PACKAGING.md`、`docs/release-readiness.md`、`docs/LAUNCH.md`、
  `docs/PUBLISH.md`、`docs/INSTALL-CHECKLIST.md`：版本、测试数、体积统一到实测值。
- 版本号 0.1.0 → **0.1.1**（pyproject / `__version__` / server.json / 桌面与 Web 包 / tauri.conf）。
- **重打 sidecar 的 SSL 缺失**：换新 `.venv` 后 PyInstaller 曾漏带 `libssl-3-x64.dll` / `libcrypto-3-x64.dll`
  （启动 `_ssl` ImportError）；用 conda Python 并把其 `DLLs` / `Library\\bin` 放进 PATH 重建，冻结产物
  的 `--help`、`/api/health`、`/api/config` 冒烟均通过（`docs/PACKAGING.md` §10）。
- 最终安装包 **27,378,268 B / 26.11 MiB**，SHA256 `E8804C7252F2CC8E38AB6635EA58D66B9EA0185F769FD24CF2175DD251D52138`。

### 已知限制

- **v0.1.0 没有更新器**：0.1.0 用户需手动安装一次 v0.1.1；之后的版本才能走应用内自动更新。
- 自动更新目前只覆盖 Windows 安装包；`channel` 仅 stable；不自带增量更新（每次下载完整安装包）。
- 更新器签名不等于 Windows 代码签名：SmartScreen 提示可能依旧。
- 镜像可达性随地区与时间变化，以客户端「探测可用更新源」的实时结果为准。

## [0.1.0] — 2026-12-22

首个可发布版本。**9 家机构 / 21 个查询口径 / 22 个渠道行**，其中 20 个口径可用
（20 个全自动、17 个实时）；发布时 `pytest -q` 339 passed（能力数字以 `docs/CAPABILITY.md` 为准）。

### 新增

- **一键全查**：`POST /api/entity`，输入公司名 / 域名 / 统一社会信用代码，聚合所有适用口径；
  域名会先经 ICP 备案反推主办单位。`format=md` 直接产出可交付的 Markdown 报告
  （本地时间、备注列、`本次未查询` 与 `未取到` 分列、非精确匹配逐条标注）。
- **批量一键全查**：`POST /api/entity/batch` 提交后台任务（最多 50 个主体，顺序执行不轰炸源站），
  `GET /api/entity/batch/{id}` 轮询；每个实体各自留历史。
- **证据链**：一键全查为每个有记录的口径写 `Observation`（原始 payload gzip + sha256），
  报告里带「来源 URL / 抓取时间 / 状态依据」；`/api/entity` 返回 `observation_ids`。
- **跨渠道冲突检测**：同一证号在不同渠道状态不一致时列进 `summary.conflicts` 与报告专节。
- **MCP server**：`quali_entity` / `quali_query` / `quali_batch` / `quali_institutions` / `quali_sources`，
  stdio 与 streamable-http 双传输；给模型的输出会剥离原始 `payload`（单次约 46KB，`include_records=false` 时 7.8KB）。
  全部工具带 `readOnlyHint` 等 annotations；`quali_query` / `quali_batch` 支持 `timeout_ms` 预算。
- **Docker 部署**：多阶段构建，`docker compose up -d` 即用；镜像 268MB，前端已内嵌。
- **桌面端**：托盘常驻、关闭到托盘、开机自启（`--minimized`）、单实例聚焦；
  desktop profile 下隐藏 host/port/web_ui，PUT 不写回。
- **知识产权口径**：国家知识产权局「专利公布公告」实时检索（免验证码）。
- **按类别的结果表**：列定义由后端 `/api/schema` 提供，支持按渠道变体、码值中文化、
  全空列自动隐藏、`wrap` 列禁止截断。

### 主要修复

- **状态诚实化（专业尽调评审的核心问题）**：`LicenseDraft.status` 默认由 `VALID` 改为 `None`，
  新增 `status_basis`（`source` / `expiry` / `hit`）。ICP 备案与药监列表不再默认「有效」——
  它们既没有有效期，源站也不返回状态。报告与概览把「有依据的有效」与「仅命中」分开计数。
- `GET /api/entity` 默认 `format=json` 曾返回 500（`response_class=PlainTextResponse` 无法序列化 dict，
  且要跑完十几个源才报错），已修并加回归测试。
- 一键全查现在写入查询历史（`type=entity`，返回 `history_id`）；新增跨渠道状态冲突检测。
- `_mark_related` 误报：只读 `scope` 导致「主办单位明明写着主体」也被标成非精确匹配，已按各源字段修正。
- `icp_black`（违法违规查询）此前恒 0 条：上游只回单个对象、不分页，解析已修正。
- 索引查询 130ms → 15ms：为 `index_entries` 增加 `(source_id, license_no_normalized)`
  与 `(source_id, entity_name_norm)` 复合索引，并改成两段式检索（等值优先、未命中才 LIKE）。
- `/api/index/stats` 1.6s → 52ms：由 ORM 全表加载改 `GROUP BY`。
- 增值电信发放名单不再硬编码「有效」，改为按名单分节判定（含「注销」的 2,483 条标为已注销）。
- 空输入不再返回英文 `string_too_short`，改为结构化中文错误。
- `/api/config` 的 `profile` 字段此前恒为 `server`（`active_profile` 是模块级函数）。

### 性能与体积

- Windows 安装包 **46.79 MB → 25.50 MB**（`setup.exe` 26,739,788 B）。主要来源：移除 numpy
  （求解器改纯 PIL，差分等价验证 100 例 0 失配）、排 PIL 无用编解码器、排除 openpyxl 与
  uvicorn 加速件、Tauri release profile（lto/strip/opt-level=s）。账本见 `docs/PACKAGING.md`。

### 已知限制

- **增值电信实时查询**需要人工输 7 位验证码（该码真人也难；累计 OCR 0/69）。
- **软件著作权**：中国版权保护中心公告查询整站维护中，口径保留但标记未接入。
- **覆盖不均**：发放名单只含部级发证；广电名录只含在京中央单位；食品经营只覆盖重庆主体；
  海关/广电为索引快照，需 `qualiquery index` 增量刷新。
- `uvx` 分发未提供。

[0.1.4]: https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.4
[0.1.3]: https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.3
[0.1.2]: https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.2
[0.1.1]: https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.1
[0.1.0]: https://github.com/QualiQuery/QualiQuery/releases/tag/v0.1.0
