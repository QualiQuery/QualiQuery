<p align="center">
  <h1 align="center">QualiQuery</h1>
  <p align="center"><b>国内资质证照查询的「一站式聚合层」</b></p>
  <p align="center">输入一家企业的名字，输出一张带时间戳和证据链的资质矩阵。</p>
  <p align="center"><b>它不生产数据，它只把公开数据变得能查、能比、能留档。</b></p>
</p>

<!-- mcp-name: io.github.QualiQuery/qualiquery -->

<p align="center">
    <a href="https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml"><img src="https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11-blue?style=flat-square" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-0.115-009688?style=flat-square" alt="FastAPI">
  <img src="https://img.shields.io/badge/Vue-3-42b883?style=flat-square" alt="Vue">
  <img src="https://img.shields.io/badge/NaiveUI-2-18a058?style=flat-square" alt="NaiveUI">
  <img src="https://img.shields.io/badge/version-0.1.4-orange?style=flat-square" alt="Version">
  <img src="https://img.shields.io/badge/tests-437%20passed-brightgreen?style=flat-square" alt="Tests">
  <img src="https://img.shields.io/badge/installer-31.51%20MiB-blue?style=flat-square" alt="Installer">
  <img src="https://img.shields.io/badge/license-MIT-lightgrey?style=flat-square" alt="License">
</p>

![一键全查：输入 → 等待 → 结果](docs/screenshots/demo.gif)

## 30 秒接入（给 AI 用）

QualiQuery 给 AI Agent 两件套：**MCP Server**（5 个只读查询工具）+ **Agent Skill**（何时用、先用哪个工具、怎么读结果）。
只配 MCP 模型看得到参数，配上 Skill 才知道不把「没查成」误读成「没有资质」。

```bash
# PyPI 0.1.4；[mcp] 必须带，否则 mcp 子命令缺依赖
pip install "qualiquery[mcp]==0.1.4"
qualiquery mcp-install        # 自动探测本机 AI 客户端并一键写入 MCP 配置 + Skill
```

支持的客户端：Claude Code、Claude Desktop、Codex、Cursor、VS Code（Copilot）、Cline、Windsurf、Gemini CLI、DeepSeek Harness（DSH）。
`--list-clients` 看本机检测结果，`--dry-run` 只看计划，`--client <name>` 只装一个，`--scope project` 写进当前仓库，`--uninstall` 撤销。每份配置文件改前备份 `.qualiquery.bak`，重复运行幂等。
**只装 Skill**（已经配好 MCP 时）：`npx skills add QualiQuery/QualiQuery --skill qualiquery -a claude-code -a codex -a cursor -y`。
**DSH**：走官方 **MCP 连接器（Connectors）**，不需要插件——`qualiquery mcp-install --client dsh` 会写一条 `mcp-server-qualiquery` 的 connector 行到 DSH profile 的 `cordis.patch.yml` 并安装 Skill；重启 DSH/新开会话后在「插件 → 连接器」查看（若没有 Connectors 标签，在实验性插件里启用）。完整说明（各客户端路径、手动配置、排错）见 [docs/MCP.md](docs/MCP.md)。

[![Add to Cursor](https://img.shields.io/badge/Cursor-Add%20MCP-blue?style=flat-square)](https://cursor.com/en/install-mcp?name=qualiquery&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJxdWFsaXF1ZXJ5W21jcF09PTAuMS40IiwicXVhbGlxdWVyeSIsIm1jcCJdfQ%3D%3D)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?style=flat-square)](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.4%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)

> 上面两个按钮使用 PyPI 上的 `uvx --from "qualiquery[mcp]==0.1.4"`（需要本机有 `uv`）；会打开客户端的安装确认页，不会静默安装。也可用上面的 `mcp-install`。

也已在 **官方 MCP Registry** 发布：[`io.github.QualiQuery/qualiquery`](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery)（v0.1.4，PyPI `qualiquery[mcp]==0.1.4`，stdio）。

然后问它「北京百度网讯科技有限公司有什么资质」，它会调用 `quali_entity` 拿到
ICP 备案 / 公安备案 / 算法与生成式 AI 备案 / 增值电信 / 食品与器械 / 海关 / 文旅 / 广电 / 专利
的完整清单，带编号、状态、有效期。详见 [docs/MCP.md](docs/MCP.md)。

**工具**：`quali_entity`（一键全查，推荐）、`quali_query`（单口径）、`quali_batch`（批量）、
`quali_institutions`（有哪些口径）、`quali_sources`（数据源能力与限制）。

## 一键全查（不用 AI 也能用）

桌面端默认页就是 `/entity`：输入 **公司名 / 域名 / 统一社会信用代码**。
输入域名时会先经 ICP 备案反推主办单位，再拿这个主体去查其余口径；结果按机构分组，
失败的口径单独列出并说明原因（被拦截 / 需要人工 / 无记录），可一键导出 Markdown 报告。

> [!WARNING]
> **仅供个人学习与技术交流。** 所有数据来自各政府平台的公开查询入口，版权与解释权归原平台所有。
> 本项目不提供任何实名绕过、付费墙绕过或批量数据贩卖能力；默认开启频控与缓存，请勿用于商业转售。

---

## 给谁用

- **合规 / 尽调 / 采购**：一次输完，拿到可复核的资质清单（带来源、抓取时间、状态依据）
- **AI Agent / RAG**：quali_entity 一个工具就能答「这家公司有什么资质」
- **开发者**：12 个适配器、统一错误分类、/api/schema 列定义，新增数据源有明确模板

## 这是什么

国内企业的资质证照散落在 **十个以上互不相通** 的政府系统里，每个系统一套域名、一套表单、一套验证码，还经常按省分割。

QualiQuery 在它们之上做一层**聚合与证据层**：

- **一个输入框**——公司名 / 域名 / 统一社会信用代码 / APP 名称，自动识别类型；
- **一次并发查询**——同时打到多个数据源，不串行等；
- **一张资质矩阵**——行是资质类别，列是持证状态，缺哪个证一眼可见；
- **一条证据链**——每条记录都带「观测时间 + 来源平台 + 原始响应指纹」，可回溯、可留档；变更监测仍在路线图中，当前提供的是后续对比所需的证据基础。

它不生产数据，它只把公开数据变得**能查、能比、能留档**。

## 两个入口

查一条备案和批量核对一百家公司，是两种完全不同的活儿，不该共用一个界面。

| | **速查**（默认首屏 `/quick`） | **工作台**（`/console`） |
| --- | --- | --- |
| 你要做什么 | 查一条：这个网站备了没？这个证有没有？ | 批量核对、多口径、多来源、结果导出 |
| 怎么操作 | 点机构卡片 → 选查询口径 → 输一次 → **同步出结果** | 粘一批关键词（或导入文本）→ 发起作业 → 看进度 → 收结果 |
| 结果什么时候来 | 立刻（实测冷启动 ~3 秒，缓存命中 0 秒） | 后台跑，逐源回填，可断点重试 |
| 你会看到什么 | 一张结果表 + 耗时/来源/缓存标签 | 任务队列、每源成败、失败原因分类 |

机构卡片墙上，**没接入的机构不会消失**，而是显示灰色「未接入」——你能一眼看出这个项目覆盖到哪了，
而不是查不到才发现。这和资质矩阵里「未接入」的灰色占位是同一个原则。

## 为什么需要它

查一家公司的资质，现在要经历这些：

1. **记住十来个域名**，其中不少还分省站（`sh.gsxt.gov.cn`、`sc.gsxt.gov.cn`…），跨省企业要来回切；
2. **每个站的表单都不一样**，有的必须先登录，有的要填图形验证码才能提交，有的接口带时间戳签名；
3. **验证码永远在最前面等着你**——缺口滑块、九宫格点选文字、图片字符码、极验行为轨迹，甚至在你看到表单之前先来一道 `521` / `412` 的 JS 挑战；
4. **查完只给你一屏 HTML**——没有结构化数据，更没有「这家公司到底缺哪个证」的横向结论。

这三件事叠加，就是「查询分散 + 验证码反人类」。QualiQuery 的整个设计都围绕把它们变成一次输入。

## 能力矩阵

完整清单（自动生成，勿手改）：[`docs/CAPABILITY.md`](docs/CAPABILITY.md)

每个口径都标注四件事：**是否全自动**、**是否实时**（快照会写明更新方式）、**验证码形态**、**数据源**。
矩阵由 `scripts/capability_matrix.py` 从适配器声明里生成，所以不会和代码不一致。

结构是三层：**部门**（给用户的分类）→ **查询口径**（用户选这一层）→ **数据源/渠道**（实现，可多个）。
同一个口径可以由不同渠道来满足，例：医疗器械经营既能走国家药监局，也能走重庆信用中国（仅覆盖重庆主体）。

> 当前：**9/9 部门、20/21 个查询口径可用**；数据源 **21/22** 可用，其中全自动 **20**、实时 **17**；
> 代码中由 **12 个适配器**承载。数字以 [`docs/CAPABILITY.md`](docs/CAPABILITY.md) 为准（它由代码生成，CI 会校验一致性）。
> 「增值电信许可」是**半自动**：服务端持会话、用户输一次 **7 位**验证码（区分大小写），
> 输错可用同一张图重试；该码实测过 OCR（默认/beta 双模型、掩膜、切分、补白）共 0/69 通过，见 DESIGN §18。

| 机构 | 口径 | 全自动 | 实时性 | 验证码 / 反爬 |
| --- | --- | --- | --- | --- |
| 工信部 | ICP 备案（5 类） | 是 | 实时 | 缺口滑块（程序化，~20ms） |
| 工信部 | 增值电信许可 | 否（人工输 7 位码一次） | 实时 | 字符码，真人也难（DESIGN §18） |
| 工信部 | 许可发放名单 | 是 | 快照（水位线增量） | 无验证码；57,392 条 |
| 网信办 | 算法 / 深合成 / 生成式 AI / 区块链 | 是 | 实时 | **无验证码**（`v3` 支持 `keyword`） |
| 公安部 | 联网备案 | 是 | 实时 | AJ-Captcha 拼图（程序化） |
| 市场监管 | 食品生产许可 | 是 | 实时 | 无验证码（当前覆盖甘肃） |
| 市场监管 | 食品经营许可 | 是 | 实时 | 无验证码（重庆便民接口，按信用代码） |
| 药监局 | 医疗器械经营 | 是 | 实时 | 无验证码（瑞数经 Cookie 桥，页面内取数） |
| 海关 | 企业信用等级 / 报关单位备案 | 是 | 快照（水位线增量） | 无验证码（瑞数经页面会话） |
| 文旅部 | 网络文化经营许可 | 是 | 实时 | 无验证码，但**参数要国密 SM4 加密** |
| 广电总局 | 节目制作经营许可 | 是 | 快照（年度名录） | 无验证码；仅覆盖在京中央单位 |

> 侦察原始证据（含实测状态码、接口样本、编号文法样本）：[`docs/research/sources-recon.md`](docs/research/sources-recon.md)

## 主题

不用 NaiveUI 默认的那套黑白绿，改用「**石青 · 铜**」双色系统：主色石青 `#2C6E8F`（深色模式 `#4C97B8`），
强调色铜 `#BF8A45` / `#D8A55F`，朱砂 `#C0453A` 留给错误态。完整 token 见
[`docs/DESIGN.md` §9.5](docs/DESIGN.md)。

## 界面

<p align="center">
  <img src="docs/screenshots/quick.png" width="880" alt="机构速查：机构卡片，已接入的可用、未接入的显示灰色占位">
</p>

**速查**是首屏：想查一条就直接点机构卡片；结果会标注来源、观测时间、缓存/实时状态与不确定性，不把“未命中”包装成“绝对没有”。右上角常驻「已接入机构数 / 口径数」，
没接入的机构不隐藏、显示灰色「未接入」——覆盖到哪一目了然，不用等查不到才发现。

<p align="center">
  <img src="docs/screenshots/quick-result.png" width="880" alt="单条速查：真实 ICP 备案结果，带耗时、来源、缓存标签">
</p>

选口径 → 输一次 → 同步出结果，不建作业、不排队。结果上方三个标签就是它诚实的地方：
`耗时 0.0s`、`来源：工信部 ICP 备案`、`缓存命中`。链接可以直接分享（`/quick/miit?value=baidu.com`）。

<p align="center">
  <img src="docs/screenshots/entity.png" width="880" alt="主体资质矩阵：已接入的一类显示真实证号与有效期，未接入的类别显示为灰色占位">
</p>

主体详情页：上面是真实查询结果（`京ICP证030173号`，观测时间与来源都标了出来），
下面是 14 个**尚未接入的资质类别占位**。加一个数据源，这里就自动少一个灰格——这就是「面向未来」的具体形态。

<p align="center">
  <img src="docs/screenshots/sources.png" width="880" alt="数据源面板：每个源的通道、依赖、TTL、已知限制与健康度">
</p>

数据源面板把「这个项目到底有几个源、各自活不活、有什么已知限制」变成可见事实。

## 安装与运行

### 三种装法，按你是谁选

| 你 | 选 | 命令 / 产物 | 需要什么 |
| --- | --- | --- | --- |
| 只想用 | **Windows 安装包** | Release 里的 `QualiQuery_0.1.4_x64-setup.exe`（**31.51 MiB**） | 什么都不用装 |
| 想跑在自己服务器 | **Docker** | `docker compose up -d` → `http://127.0.0.1:8000` | Docker |
| 想改代码 | **源码** | `pip install -e . && qualiquery serve` | Python 3.11 / Node 18+ |

#### Windows 安装包

双击安装即可，装完在开始菜单启动。托盘常驻，关窗口是收到托盘不是退出；设置里可开「开机自启」。
桌面端固定只监听本机回环（`127.0.0.1`），不暴露端口，也没有「监听地址」这类配置。

**自动更新（v0.1.1 起，当前 0.1.4）**：打开「设置 → 更新」可检查、下载并安装新版；默认 GitHub 直连优先，
失败后自动回退到实测可用的 GitHub 加速镜像（`ghproxy.net`、`gh-proxy.com`），也可在配置里固定
某个源或填自定义清单。更新包安装前由桌面壳用内嵌公钥验签。v0.1.0 没有更新器，需手动安装一次
v0.1.4，之后才能自动升级。详见 [docs/UPDATE.md](docs/UPDATE.md)。

#### Docker

```bash
docker compose up -d          # 首次会构建镜像（约 5–10 分钟）
# 打开 http://127.0.0.1:8000
```

镜像里已经包含构建好的前端，数据落在命名卷 `qualiquery-data`。
`docker-compose.yml` 把端口**只绑到 127.0.0.1**；若要对外提供服务，请先在设置里打开认证
（`auth.enable` + 32 位以上 `auth.secret`），再改端口映射。

镜像体积 268MB（Python + 依赖，不含浏览器内核）。容器内**没有** Playwright，
所以需要浏览器内核的三个口径（药监局、海关、专利）会降级为「未取到」并给出原因，其余口径正常。
Windows 安装包同样不内置浏览器内核；源码安装用 `pip install -e ".[browser]"` 才可用这三项。

#### 源码

```bash
conda create -y -n qualiquery python=3.11 && conda activate qualiquery
pip install -e .
qualiquery serve                          # http://127.0.0.1:8000
pnpm --dir apps/web install && pnpm --dir apps/web dev   # 前端热更新，5173
```

Windows 开发机还可以用免配置脚本 [`scripts/install-windows.bat`](scripts/install-windows.bat)
（自动建 `.venv`、装依赖、构建前端、起服务）。

> 日志在 `logs/`，本地配置与数据库在 `data/`。服务默认只绑定 `127.0.0.1`；
> 公开部署前必须启用认证并设置强密码（后端会拒绝「未认证 + 公网绑定」的启动）。

### 自己打安装包（Tauri）

桌面壳只负责窗口与安装器，查询后端仍由 Python sidecar 提供——所以它不是"没有 Python 依赖"的假象。
具备 Rust stable、WebView2、Node.js 和 PyInstaller 后：

```powershell
scripts\desktop-build.ps1                  # 出 setup.exe（NSIS）
# 体积账本与排除项见 docs/PACKAGING.md
```

> `pnpm tauri build` 默认还会尝试 MSI（WiX），国内网络常拉不到 wix 包 —— 用
> `--bundles nsis` 只出 `setup.exe` 即可绕开。

### 源码开发启动

> 当前：21 个口径 / 22 个数据源，20 个口径可用；`pytest -q` 437 passed。
> PyPI 已发布 `qualiquery==0.1.4`（MCP 用 `qualiquery[mcp]`）；`uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp` 或 `pip install "qualiquery[mcp]"` 即可。

```bash
# 见上文「源码」三行；前端开发模式：
pnpm --dir apps/web dev          # http://127.0.0.1:5173，代理 /api 到 8000
```

`config.yml` 是可选的：不存在时用内置默认值。需要改配置就先复制一份：

```bash
cp config.example.yml config.yml    # Windows: copy config.example.yml config.yml
```

8000 端口被占用时，用 `qualiquery serve --port 8001`（`--host` 同理）。

命令行还提供了两个自检入口：

```bash
qualiquery version               # 0.1.4
qualiquery sources               # 列出已注册的数据源及其通道 / TTL
```

跑一次真实查询（需要能连到工信部接口）：

```bash
curl "http://127.0.0.1:8000/api/icp/web?search=baidu.com"     # 兼容参考项目的直通接口
curl "http://127.0.0.1:8000/api/institutions"                 # 机构卡片墙（9 个机构，含未接入占位）
curl -X POST http://127.0.0.1:8000/api/quick/miit/icp_web \
  -H 'content-type: application/json' -d '{"value":"baidu.com"}'   # 同步速查
curl -X POST http://127.0.0.1:8000/api/query \
  -H 'content-type: application/json' \
  -d '{"target":{"value":"baidu.com"},"sources":"all","mode":"force_refresh"}'
```

## 架构一览

```
┌──────────────────────────────────────────────────────────────┐
│  apps/web   Vue3 + Vite + NaiveUI（纯 HTTP 客户端，零后端耦合） │
└───────────────────────────┬──────────────────────────────────┘
                            │  REST + SSE
┌───────────────────────────▼──────────────────────────────────┐
│  FastAPI  ── 查询编排（Router）／任务队列（DB-backed）／证据层  │
├──────────────────────────────────────────────────────────────┤
│  adapters/   miit_icp · cac_filing · mps_beian · patent · …   │
│              每个源一个目录，实现同一个小契约                   │
├──────────────────────────────────────────────────────────────┤
│  net/         传输层：curl_cffi 指纹伪装 / 会话池 / Cookie 桥   │
│  captcha/     求解层：缺口滑块 · 点选坐标 · 字符 OCR · 行为轨迹  │
│  core/        缓存 TTL · 令牌桶限速 · IPv6/代理池 · SQLite      │
└──────────────────────────────────────────────────────────────┘
```

设计细节见 [`docs/DESIGN.md`](docs/DESIGN.md)。

## 加一个数据源

这是本项目最重要的一个设计目标：**加一个源应当是一次 30 分钟的活**，不需要读完整套代码。

```python
# src/qualiquery/adapters/example_gov/__init__.py
from qualiquery.adapters.base import Adapter, Capability, LicenseRecord

class ExampleAdapter(Adapter):
    id = "example_gov"
    label = "示例省药监局"
    categories = ["medical_device_ops"]
    requires = {Capability.HTTP}          # 需要浏览器就写 {Capability.BROWSER}

    async def lookup(self, ctx) -> list[LicenseRecord]:
        resp = await ctx.http.get(f"{self.base}/api/query", params={"kw": ctx.target.value})
        return [self.to_record(row, observed_at=ctx.now) for row in resp.json()["data"]]
```

写好 `lookup`，在 `adapters/__init__.py` 注册，跑 `pytest tests/test_<source>.py` 回放 fixture，就完成了。

## API

```bash
# 发起一次聚合查询（异步，返回 job_id）
curl -X POST localhost:8000/api/query \
  -H 'content-type: application/json' \
  -d '{"target":{"value":"深圳市腾讯计算机系统有限公司"},"sources":"all","mode":"cache_then_refresh"}'

# 订阅进度（SSE）
curl -N localhost:8000/api/jobs/<job_id>/events

# 取已落库的主体资质矩阵（entity_key 形如 n_<hash>，不是统一社会信用代码；
# 想按公司名/域名直接查，用上面的一键全查 POST /api/entity）
curl localhost:8000/api/entities/n_79a12352634d1a15
```

**MCP**：已实现，可直接挂在 Claude Desktop / Cursor 上。

```bash
qualiquery mcp            # stdio 模式（客户端拉起）
qualiquery mcp-http       # streamable-http，默认 :16182
```

五个工具：`quali_entity`（主体矩阵，推荐）、`quali_query`（单条查询）、`quali_batch`（批量）、
`quali_institutions`（机构与口径）、`quali_sources`（数据源能力与限制）。

## 合规与边界

这个项目的技术含量集中在「怎么把公开信息稳定取回来」，因此边界写得比功能更靠前：

- **只碰公开查询入口**，不碰需要实名认证、付费订阅或登录授权的数据；
- **默认频控**：单域名并发 1、全局并发可调、请求间隔带抖动，不做批量压站；
- **默认缓存**：资质以年为单位变化，重复查询走本地缓存，天然降低对源站的压力；
- **不做数据贩卖**：导出功能带来源与观测时间水印，刻意让数据「不好转卖」；
- **不接第三方打码平台作为默认路径**：那会把项目变成攻击工具。

社区贡献适配器时，请同样遵守以上边界，见 [`docs/adapter-guide.md`](docs/adapter-guide.md)（Phase 1 补齐）。

## 发布前的诚实边界

- “未列入违法违规名单”是**本次官方响应的观测结论**，不等于永久安全，也不覆盖其它监管口径。
- **主体聚合按「统一社会信用代码优先、否则按名称哈希」**。名称哈希只保证「同一种写法聚合到一起」，
  **不保证「同一家企业」**——同名公司可能被拆成两个主体，也可能被人工合并。资质结论请以官方证照原件为准，
  本项目不构成法律意见。
- 快照源会显示观测时间；项目当前支持证据留档与手动/后续对比，**尚未承诺自动变更告警**。
- 当前导出以结果/JSON/表格导出为主；批量文件导入仍是轻量文本入口，不宣称完整 Excel 工作流。
- 公开部署请显式启用认证并设置强密码；未启用认证时服务只允许绑定本机地址。

## Roadmap

| 阶段 | 内容 | 出口验收 |
| --- | --- | --- |
| **P0 骨架** ✅ | FastAPI + Vue + SQLite + 任务/SSE + ICP 适配器 | 输一个域名，出结构化 ICP 记录 + 证据落库 |
| **P1 索引层** | 网信办 v3 五类 + 广电 XLSX + 文旅详情页 → 本地索引 | `index refresh` 后**断网也能查** 1.6 万条备案 |
| **P2 图像题** | 公安 clickWord + 网信办精确检索 + 增值电信批次名单 | 图像题求解 ≥70%，会话复用 8 小时免重复过码 |
| **P3 硬骨头 + 交付** | NMPA / 海关 + 变更监测 + MCP + Tauri 薄壳 | 一条命令起服务；桌面壳复用同一份前端 |

> P0 的实测结论：ICP 链路**不需要浏览器**，`auth → 取图 → 滑块求解 → 校验 → 查询` 全程 curl_cffi 完成，
> 单次约 8-10 秒。这条结论推翻了设计文档里"必须 Cookie 桥"的初始判断（`beian.miit.gov.cn` 首页的 521
> 只在网页层，接口域 `hlwicpfwc.miit.gov.cn` 并未设防）。

## 致谢

- [ICP_Query](https://github.com/HG-ha/ICP_Query) —— ICP 查询与缺口滑块求解的参考实现，本项目的 `captcha/slider.py` 在其基础上重写。
- 所有把公开信息放到网上、又不得不加验证码挡爬虫的政务系统维护者。

## License

MIT。数据版权归各来源平台所有，本项目仅提供检索与归档工具。
