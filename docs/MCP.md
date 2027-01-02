# 把 QualiQuery 接入 AI 助手

想先试一次，请把下面这句话交给能在本机执行命令的 AI 助手。把 Codex 换成你的客户端即可。

> 请在 Python 3.11+ 虚拟环境中安装 `qualiquery[mcp]==0.1.7`，只为 Codex 接入 QualiQuery。先用 `qualiquery mcp-install --client codex --dry-run` 展示改动，再应用配置。重开会话后调用 `quali_institutions`，告诉我算法和生成式 AI 备案的类别 ID。不要查询真实企业。

| 目标 | 入口 | 验证方式 |
| --- | --- | --- |
| 安装 0.1.7 | [安装并验证](#stable) | 7 个工具，目录里有 `algorithm` 和 `genai` |
| 体验新工具 | [离线自检、演示和规划](#development) | 7 个工具，虚构示例中仅 1 条计入有效 |
| 已经装好 MCP | [使用 Skill](#skill) · [工具参数](#tools) · [判读结果](#evidence) | 检查归属、状态依据和缺口 |
| 配置或卸载 | [各客户端](#clients) · [DeepSeek Harness](#dsh) · [手动配置](#manual) · [排错和卸载](#help) | 核对启动程序、数据目录和连接方式 |

<a id="stable"></a>
## 安装 0.1.7

只想试用时，装有 uv 的电脑可以直接运行下面的命令。首次启动会下载依赖。这一步不会修改客户端配置。

```bash
uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp-doctor --json
```

要长期接入并安装 Skill，请在独立的 Python 3.11+ 环境中执行。先安装、列出客户端并运行离线自检，再预览配置和 Skill 路径。最后一行应用变更。

```bash
python -m pip install "qualiquery[mcp]==0.1.7"
qualiquery mcp-install --list-clients
qualiquery mcp-doctor --json
qualiquery mcp-install --client codex --dry-run
qualiquery mcp-install --client codex
```

重载客户端或新开会话，再问「只用 `quali_institutions` 列出网信办算法备案和生成式 AI 备案的类别 ID，不查企业」。确认工具调用记录里出现 `quali_institutions`，并核对 `categories` 中的 `algorithm` 和 `genai`。这样能区分实际调用与模型凭记忆作答。

默认 **stdio** 由客户端按需拉起 `qualiquery mcp`，主体聚合在本机执行，无需另开 `qualiquery serve`。DeepSeek Harness 默认使用[本机 HTTP 连接器](#dsh)，需要持续运行服务。真实查询可能将检索词发送给相应来源并在本地写入缓存和历史。工具声明的只读属性针对外部数据。

[PyPI 0.1.7](https://pypi.org/project/qualiquery/0.1.7/) · [官方 MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery) · [更新日志](../CHANGELOG.md)

<a id="development"></a>
## 离线自检、演示和查询预览

已安装 0.1.7 的用户可以直接开始自检。若希望从源码运行，先在源码目录用新的 Python 3.11+ 虚拟环境执行下列命令。仅用 stdio 无需构建前端。

```bash
python -m pip install -e ".[mcp]"
qualiquery mcp-doctor --json
qualiquery mcp-install --client codex --dry-run --json
qualiquery mcp-install --client codex
```

**第一步，检查本机进程。** 自检在临时目录内拉起 stdio 服务，执行握手、工具发现、机构和来源目录查询及虚构示例。通过时退出码为 0。一次本地实测的关键字段如下。

```json
{
  "ok": true,
  "stage": "complete",
  "transport": "stdio",
  "institutions": 9,
  "categories": 16,
  "sources": 12,
  "demo": true
}
```

`tools` 列出 7 个工具。若退出码为 1，按 `stage` 和 `error` 排查。自检不读取已保存的客户端连接来验证，也不测试 HTTP 监听和上游网站。要进一步检查提示模板、资源读取和业务失败，可在仓库根目录运行 `python scripts/mcp_smoke.py`。

**第二步，检查助手能否调用工具。** 重开会话，发送以下两条消息。它们都不访问外部数据源。

> 调用 quali_demo()。在回答开头标明「虚构演示」，解释为什么只有一条算有效，哪条归属待核，哪些结果互相冲突。

核对 `demo=true`、`fictional=true` 和 `summary.valid_count=1`。只有 `DEMO-ALG-002` 满足示例中的有效性条件。ICP 只有命中，生成式 AI 备案主体待核，电信许可状态冲突，海关索引为空。这些信息不能作为真实企业证据。

> 用 quali_plan 为虚构企业「青岚云图科技有限公司」规划算法和生成式 AI 备案查询。只展示目标和跳过原因，停在预览，不执行下一步。

对应的工具参数与实测响应节选如下。

```json
{
  "value": "青岚云图科技有限公司",
  "categories": ["algorithm", "genai"]
}
```

```json
{
  "planned": 2,
  "requires_resolution": false,
  "tasks": [{"target": "cac/algorithm"}, {"target": "cac/genai"}],
  "next_call": {
    "name": "quali_entity",
    "arguments": {"value": "青岚云图科技有限公司", "categories": ["algorithm", "genai"]}
  }
}
```

`tasks` 说明拟查口径，`skipped` 说明跳过原因。输入域名时，`requires_resolution=true` 表示实际查询要先从 ICP 备案确认主办单位。没有可执行口径时查看 `hint`。即使有 `next_call`，只要求预览时也应停止。

**已有桌面或网页服务时**，打开「设置 → MCP」，确认本机 HTTP 正在运行。选择 Codex、Claude Code、Cursor 或 VS Code，按页面提示复制命令或合并配置。客户端和服务需要在同一台机器上，使用 Docker 时要确认端口映射。不要为同一个客户端同时添加两条同名连接。

**第三步，按需查询真实企业。** 将方括号换成完整的中文登记名称。

> 用 QualiQuery 只查「[企业全称]」的算法和生成式 AI 备案，列登记主体、证号、来源和观测时间。单列主体待核、结果不完整、未命中和失败的项目。

默认在 stdio 进程内聚合。显式设置 `QUALIQUERY_API_URL` 时，`quali_entity` 使用指定的 QualiQuery API，例如 `http://127.0.0.1:8000`。仅使用你信任的服务，查询词会发给它。如需认证，以环境变量 `QUALIQUERY_API_TOKEN` 传入令牌，连接非本机服务时必须使用 HTTPS。请求失败后不会自动切回本地。清除该变量并重启 MCP 进程可恢复本地聚合。这个地址与 MCP HTTP 连接器的 `/mcp` 地址用途不同。

<a id="clients"></a>
## 配置客户端

下表列出 `mcp-install` 写入的位置。用户级 Skill 路径相对用户主目录，项目级路径相对项目根目录。不同客户端对 Skill 的发现方式可能不同。使用 `--dry-run --json` 核对本次的 `clients[].config_path`、`skill_path` 和 `data_dir`。

### 客户端配置落点

| `--client` | user scope 配置文件 | project scope 配置文件 | Skill 目标 |
| --- | --- | --- | --- |
| `claude-code` | `~/.claude.json` → `mcpServers` | `<proj>/.mcp.json` → `mcpServers` | `.claude/skills/qualiquery/SKILL.md` |
| `codex` | `~/.codex/config.toml` → `[mcp_servers.qualiquery]` | `<proj>/.codex/config.toml`（仅受信项目） | `.agents/skills/qualiquery/SKILL.md` |
| `cursor` | `~/.cursor/mcp.json` | `<proj>/.cursor/mcp.json` | `.agents/skills/...` |
| `vscode` | `~/.copilot/mcp-config.json`（portable 格式） | `<proj>/.mcp.json`（portable 格式） | `.agents/skills/...` |
| `cline` | `~/.cline/data/settings/cline_mcp_settings.json` | —（仅 user） | `.agents/skills/...` |
| `claude-desktop` | Windows `%APPDATA%\Claude\claude_desktop_config.json`；macOS `~/Library/Application Support/Claude/...`；Linux `~/.config/Claude/...` | —（仅 user） | 无（Claude Desktop 不用 Skill 文件） |
| `windsurf` | `~/.codeium/windsurf/mcp_config.json`（旧 Cascade 格式） | —（仅 user） | `.agents/skills/...` |
| `gemini` | `~/.gemini/settings.json` | `<proj>/.gemini/settings.json` | `.agents/skills/...` |
| `dsh` | `$DSH_PROFILE_DIR/cordis.patch.yml` 的连接器行（见 §1） | 同左（connector 是 profile 级；Skill 可写项目 `.agents`） | `.agents/skills/...` |

- 明确指定 `--client codex` 可限制变更范围。支持多个名称，例如 `--client codex,cursor`。省略时自动探测，`--all` 也包含未安装的客户端。
- 默认 `--scope user`。项目级可用 `--scope project --project-dir .`。部分客户端需要信任该项目。项目配置可能包含本机绝对路径，提交前请检查。
- `--no-skill` 只配置 MCP。`--force` 重新规范化配置。更改已有文件前默认保留最近一次 `.qualiquery.bak` 备份。
- stdio 安装器优先记录当前环境的可执行文件，缺少命令入口时使用当前解释器的 `-m qualiquery.main mcp`。保留此环境。若要复用已有索引，传 `--data-dir` 指向包含 `config.yml` 和 `data/` 的目录。
- Codex 用户配置尊重 `CODEX_HOME`，VS Code 的 portable 配置尊重 `COPILOT_HOME`。可对照 [Codex MCP](https://developers.openai.com/codex/mcp/)、[Claude Code MCP](https://code.claude.com/docs/en/mcp) 和 [VS Code MCP 配置参考](https://code.visualstudio.com/docs/agents/reference/mcp-configuration)。

<a id="dsh"></a>
## DeepSeek Harness

```bash
qualiquery mcp-install --client dsh --dry-run
qualiquery mcp-install --client dsh
qualiquery serve
```

已运行桌面版时可省略最后一行。到「设置 → MCP」确认运行状态和实际地址。默认 `http://127.0.0.1:16182/mcp`，传输为 `streamable-http`。更新端口后重跑安装器同步连接器。Docker 容器内的回环地址仅供同容器使用。

安装器在 `cordis.patch.yml` 的 `insert` 列表中维护 `mcp-server-qualiquery` 连接器，默认超时 190000 毫秒。它不安装插件。profile 位置依次取 `DSH_PROFILE_DIR`、`$DSH_HOME/profiles/$DSH_PROFILE`、`~/.dsh/profiles/desktop`。项目作用域只改变 Skill 的目标位置。安装后在连接器列表测试连接，必要时重启 DSH。

<a id="skill"></a>
## 单独使用 Skill

[SKILL.md](../.agents/skills/qualiquery/SKILL.md) 说明工具选择与结果判读。安装 Skill 不会启动 MCP。已有 MCP 连接时，可从仓库复制该文件到上表的 Skill 位置，或使用 Node.js 和 skills CLI。

```bash
npx skills add QualiQuery/QualiQuery --skill qualiquery -a codex
```

<a id="manual"></a>
## 手动连接

[![Add to Cursor](https://img.shields.io/badge/Cursor-Add%20MCP-blue?style=flat-square)](https://cursor.com/en/install-mcp?name=qualiquery&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJxdWFsaXF1ZXJ5W21jcF09PTAuMS43IiwicXVhbGlxdWVyeSIsIm1jcCJdfQ%3D%3D)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?style=flat-square)](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.7%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)

按钮需要本机 `uv`，配置的是 `uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp`。只配置 MCP，首次启动可能需要下载依赖。可对照 [Cursor 官方配置示例](https://cursor.com/guides/coding-agent-mcp)和 [VS Code 安装链接](https://code.visualstudio.com/api/extension-guides/ai/mcp)。若浏览器未能调起客户端，使用上文的 `mcp-install` 或按下方格式配置。

**Codex** 可在终端使用下列命令。执行后用 `codex mcp list` 核对条目。

```bash
codex mcp add qualiquery -- uvx --from "qualiquery[mcp]==0.1.7" qualiquery mcp
```

**Cursor 或 Claude Code** 可将以下内容合并进现有 MCP 配置，保留其它服务器。

```json
{
  "mcpServers": {
    "qualiquery": {
      "command": "uvx",
      "args": ["--from", "qualiquery[mcp]==0.1.7", "qualiquery", "mcp"]
    }
  }
}
```

VS Code 的 portable 配置也用 `mcpServers`。若直接编辑 `.vscode/mcp.json`，请使用该格式的顶层 `servers` 和条目中的 `"type": "stdio"`。配置手工启动命令时，`command` 与 `args` 分开传。若数据需跨工作目录复用，在条目的 `env` 中显式设置 `QUALIQUERY_HOME`。

<a id="tools"></a>
## 工具参数

| 工具 | 用途和关键参数 |
| --- | --- |
| `quali_institutions()` | 离线列出部门、查询口径、可用性及类别 ID。查单一口径前先核对 ID。 |
| `quali_sources()` | 离线列出来源类型、缓存时间、环境要求和覆盖限制 `caveats`。 |
| `quali_entity` | `value` 为企业全称、域名或信用代码。可传 `kind`、`categories`、`format="md"`。默认 60 秒，上限 180 秒。 |
| `quali_query` | 传 `value`、`institution`、`channel`。例如网站备案用 `miit` 和 `icp_web`。 |
| `quali_batch` | `values` 加 `targets=["miit/icp_web"]` 或 `pairs`，二选一。最多 50 个输入 × 8 个口径，默认并发 2，上限 6。不自动解析主体。 |
| `quali_demo()` | 离线虚构报告，展示主体待核、状态冲突和来源失败。 |
| `quali_plan` | `value` 必填。`kind` 和 `categories` 可选。离线预览任务和下一次调用参数。 |

- 查询全范围时省略 `categories`，不要传空数组。可用 `kind` 包括 `entity_name`、`domain`、`uscc`。主体查询默认每个口径最多展示 20 条。真实查询默认使用缓存，仅在确需重查时使用 `mode="force_refresh"`。
- 0.1.7 `quali_query` 的 ICP 备案（黑名单除外）、网信办和本地索引支持分页。页码 `page_num` 从 1 到 10000，`page_size` 从 1 到 50，省略时沿用来源默认值。其他口径请省略这两个参数。
- 0.1.7 `quali_query` 和 `quali_batch` 默认 `include_payload=false`。需复核原始业务字段时才设为 `true`，分享前先核对内容。
- 0.1.7 能通过 `prompts/list` 发现 `quali_audit`，用 `prompts/get` 传入 `value` 获取核验提示。通过 `resources/read` 读取 `qualiquery://guide`。提示模板和资源不计入工具数，客户端不展示这些入口时仍可直接调用工具。

<a id="evidence"></a>
## 判读结果

0.1.7 在 MCP `structuredContent` 和文本中返回同一份数据，解析其中一份即可。业务失败标记为 `isError=true`。兼容旧版时可解析 `content` 中的 JSON 文本。

1. **先看完成度。** 顶层 `ok=true` 表示工具调用完成。`outcome=all_failed` 或 `no_applicable_channels` 都意味着没有取得有效观测。逐项检查 `channels[].ok`、`error.kind`、`partial`、`skipped`、`pagination` 和 `truncated`。将未命中、索引为空、查询失败、未查询及未取全分开列出。
2. **确认主体。** `related=false` 单列待核。产品或名称相似不足以确认归属。域名主办单位解析有歧义时，请改用企业全称。
   网信办记录若提供 `subject_name` 和 `product_name`，请分别读取登记主体和算法、模型或服务名称。两者可能各自包含分隔符。旧版或源站缺字段时，保留 `scope` 原文，不据此拆分或推断主体。
3. **核对状态。** 只有主体匹配、无冲突、`status=valid`，且 `status_basis` 为 `source` 或 `expiry` 时才可计为已核验有效。`hit` 仅说明有记录。`summary.conflicts` 中的同证号矛盾状态需复核。
4. **给出依据。** 引用证号、来源、观测时间及名录截止日（如有）。缓存时间和查询时间可能不同。结果未覆盖的地区、时段和环境见[能力矩阵](CAPABILITY.md)。查不到不能证明没有资质。

<a id="help"></a>
## 排错和卸载

| 现象 | 处理 |
| --- | --- |
| 自检通过，客户端没有工具 | 查看 `--dry-run --json` 中的配置路径，确认客户端使用同一环境，重启客户端。工具名可能有 `mcp__qualiquery__` 前缀。 |
| 只有五个工具或提示找不到 `mcp-doctor` | 用 `qualiquery version` 核对启动程序。0.1.5 使用上文的目录查询自检。要试新工具，请升级到 0.1.7 并重新配置客户端。 |
| HTTP 连接失败 | 检查本机服务是否运行、端口是否被占用，确认连接器 URL 与「设置 → MCP」一致。 |
| `index_empty` | 确认使用同一数据目录。需要时在该环境执行 `qualiquery index --source nrta_radio_tv` 等命令联网刷新对应索引。广电名录需要 `xlsx` 可选依赖。 |
| 需人工验证码或浏览器 | 停止自动重试，查看 `quali_sources`。实时增值电信许可需要人工操作，浏览器通道依赖环境。 |

卸载时使用与安装时相同的客户端和作用域。先预览，确认后移除连接条目和未被用户改写的 Skill。若多个客户端共用一个 Skill 路径，卸载前请先检查其余客户端是否仍需要它。

```bash
qualiquery mcp-install --client codex --uninstall --dry-run
qualiquery mcp-install --client codex --uninstall
```
