# QualiQuery

**简体中文** · [English](README.en.md)

用企业全称、域名或统一社会信用代码，核对中国大陆企业的公开备案与许可证。每份报告都说明**记录属于谁、状态依据是什么、哪些来源没查成**。

[在线体验虚构报告](https://qualiquery.github.io/QualiQuery/) · [下载 Windows x64 · 0.1.7](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery_0.1.7_x64-setup.exe) · [19 秒演示](docs/screenshots/demo-zh.mp4) · [体验离线报告](#体验离线报告) · [接入 AI](#接入-ai) · [查询范围](docs/CAPABILITY.md)

<!-- mcp-name: io.github.QualiQuery/qualiquery -->

[![CI](https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml/badge.svg)](https://github.com/QualiQuery/QualiQuery/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/qualiquery)](https://pypi.org/project/qualiquery/)
[![MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

**让 AI 通过 MCP 核对企业资质。** 直接把下面这句话发给能在本机执行命令的助手，或[选择其他客户端](docs/MCP.md#clients)。

> 请给 Codex 接入 QualiQuery 0.1.7，先运行离线自检并预览配置。重开会话后用 quali_demo 解释为什么只有一项有效，再用 quali_plan 预览算法和生成式 AI 备案的查询范围。只演示，不查真实企业。安装步骤见 https://github.com/QualiQuery/QualiQuery/blob/v0.1.7/docs/MCP.md

[![Add to Cursor](https://img.shields.io/badge/Cursor-Add%20MCP-blue?style=flat-square)](https://cursor.com/en/install-mcp?name=qualiquery&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJxdWFsaXF1ZXJ5W21jcF09PTAuMS43IiwicXVhbGlxdWVyeSIsIm1jcCJdfQ%3D%3D)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?style=flat-square)](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.7%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)

按钮需要 `uv`，会配置本机 MCP 服务，不安装 Skill。查看[九种客户端配置、Skill、验证和卸载](docs/MCP.md)或[官方 MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery)。

已安装 [uv](https://docs.astral.sh/uv/)？复制这一行即可自检，无需修改客户端配置。首次运行需要下载依赖，之后的检查只用虚构数据。

```bash
uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp-doctor --json
```

![虚构企业报告。五项检查中，算法备案有有效性依据，生成式 AI 备案仅匹配产品名，需复核主体。](docs/screenshots/report-zh.png)

## 体验离线报告

试试「只看待复核」，展开生成式 AI 备案。产品名里有「青岚」，登记主体却是另一家公司，因此这条记录不会计入青岚的已核验数量。

[下载单文件演示](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-demo.html)，双击打开。也可在仓库根目录用 Node.js 22 和 pnpm 9 构建。

```bash
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web demo:build
```

打开 `apps/web/dist-demo/index.html`，可切换中英文、展开依据、导出 Markdown 或通过打印保存 PDF。演示使用虚构数据，断网也能运行。

## Windows 桌面版

[下载安装包](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery_0.1.7_x64-setup.exe) · [发行说明和下载验证](docs/RELEASE-NOTES-0.1.7.md) · [所有版本](https://github.com/QualiQuery/QualiQuery/releases)

公开版 **0.1.7** 可直接安装，无需另装 Python。打开主体查询，输入企业全称，查看各机构的记录与失败项。只想核对网站备案时，打开「机构速查」，选择工信部的网站备案口径。批量任务在「工作台」查看。

若原生窗口无法打开，在安装目录运行 `.\qualiquery-server.exe --browser auto`，输入 `q` 回车退出。详见[桌面版说明](apps/desktop/README.md)。

安装包尚无 Windows Authenticode 签名，系统可能提示发布者未知。安装前可用[签名证明和 SHA256 验证下载文件](docs/CODE-SIGNING.md)。`.exe.sig` 供[应用内更新](docs/UPDATE.md)使用。

**0.1.7 便携预览版**。请先[下载 ZIP](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/QualiQuery-0.1.7-portable-windows-x64.zip)，核对[便携版校验和](https://github.com/QualiQuery/QualiQuery/releases/download/v0.1.7/SHA256SUMS-portable.txt)后完整解压，双击 `QualiQuery.exe`。程序在浏览器打开本机页面，输入 `q` 后按回车退出。便携版内置广电 XLSX 解析，程序无 Authenticode 签名，没有自动更新。配置和历史写到同目录的 `portable-data`，请勿连同这个目录一起分发。

## 接入 AI

**自己接入**也只需一个 Python 3.11+ 虚拟环境。先运行自检和预览，最后一行才写入客户端配置与 Skill。

```bash
python -m pip install "qualiquery[mcp]==0.1.7"
qualiquery mcp-doctor --json
qualiquery mcp-install --client codex --dry-run
qualiquery mcp-install --client codex
```

重开会话后问「用 `quali_institutions` 列出算法和生成式 AI 备案的类别 ID，不查企业」。检查调用记录和返回的 `algorithm`、`genai`。默认 stdio 由客户端启动，无需另跑 `qualiquery serve`。DeepSeek Harness 默认使用 `http://127.0.0.1:16182/mcp`，须保持本机服务运行。

**查询真实企业**时，把示例中的方括号替换为完整的中文登记名称。查询词可能发给对应的公开来源。

> 用 QualiQuery 只查「[企业全称]」的算法和生成式 AI 备案。逐条列登记主体、来源和观测时间，另列产品同名但主体待核、结果不完整和未取到的口径。

**无需联网查询就能试用。** 让助手调用 `quali_demo()` 解释虚构报告中的主体待核和状态冲突，再用 `quali_plan` [预览两个备案口径](docs/MCP.md#development)。

## 本地运行

**从 PyPI 安装**。下列命令会安装网页界面、MCP 和广电 XLSX 解析支持。请使用 Python 3.11 或更高版本的虚拟环境。

```bash
python -m pip install "qualiquery[mcp,xlsx]==0.1.7"
qualiquery serve
```

**从源码运行**请在仓库根目录使用独立 Python 3.11+ 环境、Node.js 22 和 pnpm 9。

```bash
python -m pip install -e ".[mcp,xlsx]"
pnpm --dir apps/web install --frozen-lockfile
pnpm --dir apps/web build
qualiquery serve
```

打开 [本地主体查询](http://127.0.0.1:8000/entity) 或 [本地演示](http://127.0.0.1:8000/demo)。也可执行 `docker compose up -d --build`，默认仅映射本机 8000 端口，数据保存在 `qualiquery-data` 卷。请勿把未启用认证的服务暴露到公网。

| 本地 API | 行为 |
| --- | --- |
| `GET /api/entity/plan?value=示例公司&categories=algorithm&categories=genai` | 预览所选范围、机构与跳过原因，不访问数据源 |
| `POST /api/entity` | 提交 `{"value":"企业全称","categories":["algorithm","genai"],"format":"md"}`，一次返回结构化记录和 Markdown |
| `GET /api/entity/history/{history_id}` | 读取已保存的报告，不重新查询上游 |
| `GET /api/entity/history/{history_id}/comparisons` | 获取同一查询词、主体和范围的最近 24 份其他快照的编号、时间和记录数 |
| `GET /api/entity/history/{history_id}/evidence/{channel_id}/{index}` | 按渠道内从 0 开始的行号读取提取字段，证据过期或校验失败时返回 404 |

例如只想了解一家企业有哪些 AI 备案，在「查询范围」选择「算法备案」和「生成式 AI 服务备案」。先展开「查看机构与来源」，确认范围后再提交。API 省略 `categories` 时查询所有适用类别，输入域名时会先查询 ICP 主办单位。

点击样例或打开旧分享链接只会预填内容。提交后，检索词会发送给适用的来源。

- **分享报告**。选择「导出离线网页」，收件人无需安装程序即可查看、打印和保存 PDF。文件包含主体、证号、来源、判断依据和查询缺口，不附原始响应。转发前请核对内容。
- **复查变化**。开启历史后，在「主体档案」选择对照时间。即使有效总数不变，也能看出同类证号各自的状态变化。结果不完整、主体待核或索引待刷新等口径单列，不推断新增或注销。
- **复核证据**。打开「证据」可查看通过本地完整性校验的提取字段。名录截止日、采集时间和报告时间可能不同。删除历史会一并删除报告快照。提取的证据与查询缓存分别管理，留存设置见 [config.example.yml](config.example.yml)。

## 如何判断一条记录

- **先看主体。** 域名通过 ICP 备案识别主办单位。若有多个候选或结果不完整，请改用企业全称。名称一致仍可能重名，必要时复核信用代码。
- **再看状态。** 区分源站状态、有效期推算和仅命中。主体待核或同类证号状态冲突的记录单列，不能据此认定有效。
- **最后看覆盖。** [能力矩阵](docs/CAPABILITY.md)列出 9 个部门，21 个查询口径中已接入 20 个。具体能查哪些，取决于输入类型、地区、环境和上游可用性。分页未取全、索引为空、超时与本次未命中各有不同含义，均不能证明企业没有资质。

食品生产目前覆盖甘肃，食品经营覆盖重庆，广电名录仅含在京中央单位。部分来源使用本地索引，按提示执行 `qualiquery index --source 来源ID`。实时增值电信许可需人工确认。药监、海关刷新及专利等功能需要浏览器环境，源码可安装 `python -m pip install -e ".[browser]"` 和 `python -m playwright install chromium`。桌面包与 Docker 未内置浏览器内核。

## 参与开发

运行 `python examples/adapter_demo.py` 即可离线体验从样例到结构化记录的过程。欢迎附上脱敏样例，补充地区覆盖或修正误判。

[贡献指南](CONTRIBUTING.md) · [适配器示例](examples/adapter_demo.py) · [接入指南](docs/adapter-guide.md) · [系统设计](docs/DESIGN.md) · [更新日志](CHANGELOG.md) · [安全反馈](SECURITY.md)

代码按 [MIT](LICENSE) 许可发布。感谢 [HG-ha/ICP_Query](https://github.com/HG-ha/ICP_Query) 提供 ICP 查询实现参考。数据权利归原平台所有。仅供学习与技术交流，请遵守各来源的访问规则。结果反映观测时的公开信息，以主管机构为准，不构成法律意见。
