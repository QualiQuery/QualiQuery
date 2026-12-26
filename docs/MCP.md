# MCP + Skill 接入（给 AI 用）

QualiQuery 给 AI Agent 的是**两件套**：

- **MCP server**：5 个只读工具，直接查公开资质；
- **Agent Skill**：`.agents/skills/qualiquery/SKILL.md` 操作说明，教模型「什么时候用、先用哪个工具、怎样读 `ok=false` / `status_basis` / `skipped`」。

只配 MCP 时，模型只知道工具参数；配上 Skill 才知道怎样不把「没查成」误读成「没有资质」。**两件一起装才是一键接入。**

支持的客户端：Claude Code、Claude Desktop、Codex、Cursor、VS Code（Copilot）、Cline、Windsurf、Gemini CLI、DeepSeek Harness（DSH）。

---

## 0. 一键安装（推荐）

### 本机/源码目录（今天就能用）

```powershell
# 在仓库根目录；[mcp] 必须带，否则 `qualiquery mcp` 缺 mcp 依赖
pip install -e ".[mcp]"
qualiquery mcp-install          # 自动探测本机已安装的客户端并写入 MCP 配置 + Skill
```

`mcp-install` 做的事：

1. 按客户端的 native 格式写 `qualiquery` server（JSON 的 `mcpServers` / Codex 的 `[mcp_servers.qualiquery]` / VS Code 的 `servers` 等）；
2. 把 Skill 复制到 `.claude/skills/qualiquery/SKILL.md`（Claude Code）或 `.agents/skills/qualiquery/SKILL.md`（其余）；
3. 对 DSH，向官方 MCP 连接器（`mcp-manager`）的 profile patch 写入一条 `mcp-server-qualiquery` 连接器行并安装 Skill（见 §1，不需要插件）；
4. 改前备份 `<原文件>.qualiquery.bak`（每个文件只保留最近一次改动前的版本），原子写入；重复运行幂等；内容不变不重写；已有 `qualiquery` 条目里的用户自定义字段（`timeout`、`disabled`、额外 `env` 等）会保留，本安装器只更新自己管理的字段。

```text
qualiquery mcp-install [选项]

  --client NAME        目标客户端，可重复或逗号分隔；
                       claude-code | codex | cursor | vscode | cline |
                       claude-desktop | windsurf | gemini | dsh
  --all                当前 scope 支持的全部客户端（含本机未安装的，会创建配置）
  --scope user|project 默认 user；project 写当前仓库（仅支持的客户端）
  --dry-run            只打印计划，不写任何文件
  --json               机器可读结果（Agent 自己调用时用）
  --data-dir PATH      QualiQuery 数据目录（写入 QUALIQUERY_HOME；默认见下）
  --project-dir PATH   project scope 的根（默认当前目录）
  --list-clients       列出支持的客户端 + 本机探测结果
  --no-skill           只配 MCP，不装 Skill
  --uninstall          移除 qualiquery 的 MCP/连接器条目与 Skill；内容被用户改过的 Skill 保留；DSH 连接器行移除后保留其它 rows
  --force              即使已安装也规范化重写
```

**默认选择**：不传 `--client` 时使用 `auto`，只处理本机探测到的客户端（如本机有 `~/.claude.json` / `~/.codex` / `~/.dsh` 等；`COPILOT_HOME`、`CODEX_HOME` 也参与探测）。`--all` 才包含所有支持项。**`--dry-run` 先看计划**；Agent 可以把 `--json --dry-run` 的结果读回来再决定。`--scope project` 的 auto 仍按本机安装标记探测；若项目里只有 `.mcp.json` 等文件而 home 没有客户端标记，请显式 `--client`。

**启动方式**：写入的 `command` 是当前解释器环境里的 `qualiquery.exe`（或其绝对路径）；找不到时才回退到 `python -m qualiquery.main mcp`。同时写入 `QUALIQUERY_HOME`、`PYTHONUTF8`、`PYTHONIOENCODING`，保证从任意 GUI 工作目录启动都能读到同一份配置与索引。

**数据目录**：`--data-dir` > 环境变量 `QUALIQUERY_HOME` > 当前包处于源码 checkout 时用仓库根 > 各平台用户数据目录（Windows `%LOCALAPPDATA%\QualiQuery\mcp-home`，macOS `~/Library/Application Support/QualiQuery/mcp-home`，Linux `~/.local/share/QualiQuery/mcp-home`）。想沿用已有裁剪/索引数据，显式传 `--data-dir <原 QUALIQUERY_HOME>`。

安装完**重载客户端或新开会话**；workspace scope（Claude Code project）第一次会要你审批项目 `.mcp.json`。

### PyPI 安装（已发布 0.1.4）与 Git 直装

```powershell
# 推荐：PyPI 0.1.4（2026-12-26 发布）
uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp     # 直接跑 MCP server
pip install "qualiquery[mcp]==0.1.4"                     # 或装进自己的环境
qualiquery mcp-install                                   # 安装器在已装包里
```

- 想持久使用 `uvx` 的同一版本：`uv tool install "qualiquery[mcp]==0.1.4"`，再运行 `qualiquery mcp-install`。
- 源码 checkout 仍可用 `pip install -e ".[mcp]"`；`[mcp]` extra 必带，否则 `qualiquery mcp` 缺 `mcp` 依赖（`mcp-install` 会预检并报错）。
- Git 直装（不经 PyPI）：`uv tool install "qualiquery[mcp]==0.1.4"`；需要 `uv` + Git。

### 各客户端写到哪里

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

VS Code 2026 的 portable 配置用顶层 `mcpServers`（与 Claude Code 的 `.mcp.json` 相同），旧版 `.vscode/mcp.json` 的 `servers` 格式仍被 VS Code 兼容，但本安装器使用当前 portable 路径。Claude Desktop / Cline / Windsurf 只支持 user scope；传 `--scope project` 会跳过它们并返回错误。

---

## 1. DeepSeek Harness（DSH）

DSH 的 Skill 与 MCP 分开：Skill 文件让 skill catalog 看到操作说明；MCP 工具通过 **DSH 官方 MCP 连接器 / mcp-manager** 接入，**不需要安装插件 bundle**。

```powershell
qualiquery mcp-install --client dsh
```

会：

1. 把 Skill 复制到用户 `~/.agents/skills/qualiquery/SKILL.md`（`--scope project` 时是 `<proj>/.agents/skills/...`）；
2. 向 DSH profile 的 `cordis.patch.yml` 写入/更新一条**连接器行**（与 DSH「连接器 → 自定义 MCP 服务器 → 添加 MCP 服务器」保存的格式一致）：

```yaml
- insert:
  - id: mcp-server-qualiquery
    name: '@deepseek-ai/dsh-mcp-manager/server'
    config:
      serverName: qualiquery
      transport: stdio
      command: '<qualiquery.exe 的绝对路径>'
      args: ['mcp']
      env: { QUALIQUERY_HOME: '<数据目录>', PYTHONUTF8: '1', PYTHONIOENCODING: 'utf-8' }
      cwd: '<数据目录>'
      toolCallTimeoutMs: 190000
```

- 新 row 必须包在顶层 `insert:` 列表中（DSH `ConfigEditor.insert` 的格式；直接顶层 `- id:` 只会当已有 row 的覆盖，不存在的新 row 会被忽略）。本工具会写/更新 `insert:` 内的该行；旧的直接顶层行会在下次安装时迁移；与共享 `insert:` 列表中的其它 rows 共存。
- **不改 profile 的 `package.json` / `dsh.profile.bundles`，不装插件，不生成插件 bundle 目录**。它就是连接器 UI 的后台保存：写一条 `mcp-server-qualiquery` 行（`@deepseek-ai/dsh-mcp-manager/server`）。写入前备份 `<profile>/cordis.patch.yml.qualiquery.bak`，保留原有其它 rows 与注释；同内容幂等不重写。
- profile 定位优先级：`DSH_PROFILE_DIR`（绝对路径）→ `$DSH_HOME/profiles/$DSH_PROFILE/`（默认 `desktop`）→ `~/.dsh/profiles/desktop/`。
- `--scope user|project` 对连接器行都写同一个 profile patch（DSH 连接器是 profile 级），只影响 Skill 写到用户目录还是项目目录。
- **生效**：写入后 DSH 的配置 watcher 通常会自动加载（本机 0.1.3 错误格式修复后未重启就出现了 `mcp__qualiquery__quali_*` MCP 工具）；若未加载，重启 DSH 或新开会话。在「插件 → 连接器（Connectors）」自定义服务器里应看到 `qualiquery`，测试连接应返回 5 个工具。若没有 Connectors 标签，在「插件 → 实验性插件」启用 `@deepseek-ai/dsh-client-ui-connectors`。
- 手工连接器 UI 对应值：名称 `qualiquery`；「本地命令」；启动命令 = 绝对 `qualiquery.exe`（或 Python + 参数 `-m qualiquery.main mcp`）；环境变量 `QUALIQUERY_HOME=<数据目录>`；工作目录 = 数据目录；工具超时 ≥190s（DSH 默认 60s 不够）。
- `--uninstall` 会移除 `mcp-server-qualiquery` 行并保留其它 rows；内容未被用户改过的 Skill 文件也会删除。旧版 `mcp-install` 生成的 `...\QualiQuery\dsh-bundle\qualiquery-dsh` 目录不再使用，也不会自动删除。

本仓库自带 `.agents/skills/qualiquery/SKILL.md`；DSH 把仓库当 workspace 时会直接发现这个 Skill。但 MCP 工具要能被调用仍需上面的连接器行，或 DSH 连接器 UI 的手工添加。

---

## 2. 只装 Skill（已经配好 MCP 时）

仓库把 Skill 放在 **`.agents/skills/qualiquery/SKILL.md`**（Agent Skills 规范；DSH、Codex、Cursor、VS Code Copilot、Cline、Gemini CLI、Windsurf 等原生读 `.agents/skills`）。Claude Code 的路径是 `.claude/skills/qualiquery/SKILL.md`，由 `mcp-install` 或下面的 `npx skills` 生成。

```bash
# 从 GitHub 仓库（公开 tag 后可用；不要加 -a dsh：skills CLI 目前没有 dsh 目标，
# 但项目 canonical 目录就是 .agents/skills，DSH 直接发现）
npx skills add QualiQuery/QualiQuery --skill qualiquery \
  -a claude-code -a codex -a cursor -y

# 只在当前仓库（本地已 clone 时）
npx skills add ./ --skill qualiquery -a codex -a cursor -y

# 全局（用户级）
npx skills add ./ --skill qualiquery -g -a claude-code -a codex -y
```

- 需要 Node.js **>= 22.20.0**、联网；CLI 会做链接（Windows 是 junction）/复制，并写 `skills-lock.json`、可能更新 `.gitignore`；`DISABLE_TELEMETRY=1` 可关遥测。
- 当前测试环境 npm registry 上 `skills` 最新为 **1.12.1**（`npx -y skills@1.12.1 add ./ --skill qualiquery --list` 已确认能发现本仓库 Skill）；网上文档中的 1.12.2 在本次实际安装时不存在，写文档时不要锁 1.12.2。
- `.claude/skills` 里的副本由 installer 写入；不维护第二份真源正文（包内 `src/qualiquery/skills/...` 副本用于 wheel 打包，测试保证字节一致）。

Skill 的触发条件、工具路由、结果解读规则（`ok=false` / `records_count=0` / `status_basis` / `related` / `skipped`）与错误恢复表都在 `SKILL.md` 里。

---

## 3. Cursor / VS Code 一键按钮（PyPI 0.1.4）

下面的链接把服务器启动命令设为 `uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp`（需要本机 `uv`）。点击后客户端会先打开安装确认页；如果客户端的 MCP 已经配置好，也可直接 `qualiquery mcp-install --client ...`。

[![Add to Cursor](https://img.shields.io/badge/Cursor-Add%20MCP-blue?style=flat-square)](https://cursor.com/en/install-mcp?name=qualiquery&config=eyJjb21tYW5kIjoidXZ4IiwiYXJncyI6WyItLWZyb20iLCJxdWFsaXF1ZXJ5W21jcF09PTAuMS40IiwicXVhbGlxdWVyeSIsIm1jcCJdfQ%3D%3D)
[![Install in VS Code](https://img.shields.io/badge/VS%20Code-Install%20MCP-007ACC?style=flat-square)](https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.4%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)

- Cursor deeplink 格式 `cursor://anysphere.cursor-deeplink/mcp/install?name=...&config=<base64>` 或 `https://cursor.com/en/install-mcp?name=...&config=<urlencoded base64>`；上面用的是官方文档的 HTTPS 形式（`config` 是单个 server 对象的 base64，不含 `mcpServers` 包装）。
- VS Code 链接是 `https://vscode.dev/redirect?url=vscode%3Amcp%2Finstall%3F%257B%2522name%2522%253A%2522qualiquery%2522%252C%2522command%2522%253A%2522uvx%2522%252C%2522args%2522%253A%255B%2522--from%2522%252C%2522qualiquery%255Bmcp%255D%253D%253D0.1.4%2522%252C%2522qualiquery%2522%252C%2522mcp%2522%255D%257D)>>)`（双重编码，官方文档写法）；Insiders 前缀为 `vscode-insiders:`。
- 如果按钮无反应：手工把 `mcpServers.qualiquery` 写进配置（见 §4）或直接 `qualiquery mcp-install --client cursor` / `--client vscode`。

---

## 4. 手动 / 其它 MCP 客户端

**标准 `mcpServers` JSON**（Claude Desktop、Claude Code 项目 `.mcp.json`、Cursor、Cline、Windsurf、Gemini、VS Code portable 都接受这个形状；VS Code/Claude Code 建议带 `type: "stdio"`）：

```json
{
  "mcpServers": {
    "qualiquery": {
      "command": "uvx",
      "args": [
        "--from",
        "qualiquery[mcp]==0.1.4",
        "qualiquery",
        "mcp"
      ],
      "env": { "QUALIQUERY_HOME": "D:\\QQ-data" }
    }
  }
}
```

（已安装包时把 `command`/`args` 换成 `qualiquery.exe` + `["mcp"]` 或 `python -m qualiquery.main mcp`，用绝对路径最稳。`QUALIQUERY_HOME` 指向放 `config.yml` 与 `data/` 的父目录。）

各客户端官方 CLI（PyPI `uvx --from "qualiquery[mcp]==0.1.4"`）：

```powershell
claude mcp add --scope user --transport stdio qualiquery -- uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp
codex mcp add qualiquery -- uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp
cline mcp add qualiquery --yes -- uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp
gemini mcp add --scope user qualiquery uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp
code --add-mcp '{"name":"qualiquery","type":"stdio","command":"uvx","args":["--from","qualiquery[mcp]==0.1.4","qualiquery","mcp"]}'
```

Codex 手写 `~/.codex/config.toml`：

```toml
[mcp_servers.qualiquery]
command = "uvx"
args = ["--from", "qualiquery[mcp]==0.1.4", "qualiquery", "mcp"]
```

旧版 VS Code 编辑器配置 `.vscode/mcp.json` 用顶层 `"servers"` 而不是 `mcpServers`，条目含 `"type": "stdio"`；本仓库 `mcp-install` 写 portable 路径，不写旧格式。Cline 的完整文件形状（installer 会写）：`~/.cline/data/settings/cline_mcp_settings.json` → `mcpServers.qualiquery` 带 `"disabled": false, "autoApprove": []`。

**自己搭自定义 MCP 客户端时**：`command` 与 `args` 分开传，不经过 shell；环境变量至少保留 `QUALIQUERY_HOME`。stdio 的 stdout 只应出现协议帧（QualiQuery 已做 `_stdout_guard`）。

---

## 5. 验证

1. `qualiquery mcp-install --list-clients` 应列出本机检测到的客户端；`--dry-run` 可先看落盘位置。
2. 装完重载客户端；例如 Claude Code `/mcp`、Claude Desktop 重开、Codex `codex mcp list` / `/mcp`。
3. 让 AI 问「北京百度网讯科技有限公司有什么资质」，它应调用 `quali_entity`。工具名通常带客户端前缀，例如 DSH 是 `mcp__qualiquery__quali_entity`。
4. 不打开客户端也能验证 stdio：

```powershell
qualiquery mcp        # 客户端拉起；自己跑会被对话阻塞是正常
# 仓库里还有冒烟脚本（Windows 路径按本机改）：
python scripts\mcp_smoke.py
# 期望 tools: quali_entity, quali_sources, quali_institutions, quali_query, quali_batch
```

5. 若 `mcp-install` 成功但客户端里没有工具：确认该客户端实际读的配置文件是表里那个（客户端版本更新可能改路径）、`command` 的绝对路径存在、包里装了 `[mcp]` extra、`QUALIQUERY_HOME` 目录可写；在客户端日志看 stderr。用 `--json` 的输出核对 `config_path`/`skill_path`（DSH 还有 `dsh_patch_path`）。

---

## 6. 工具清单

所有工具都带 `read_only_hint=true`（只读、不写源站、不改本地数据）。

| 工具 | 入参 | 返回 | 什么时候用 |
| --- | --- | --- | --- |
| `quali_entity` | `value`（公司名/域名/USCC）、`kind?`、`categories?`、`format`（json\|md）、`timeout_ms`（默认 60000，最大 180000）、`include_records`（默认 true）、`max_records_per_channel`（默认 20） | 主体解析 + 分机构资质 + `summary`（含 `valid_by_basis`、`conflicts`）+ `skipped` | **首选**。「这家公司有什么资质」一次拿全 |
| `quali_query` | `value`、`institution`、`channel`、`kind?`、`mode`（auto\|force_refresh）、`source?`、`timeout_ms`（默认 60000） | 单口径记录 | 只关心某一类时用，比全查快 |
| `quali_batch` | `values[]`、`targets[]`（`"miit/icp_web"`）或 `pairs[]`（`[{institution,channel}]`）、`mode`、`concurrency`（≤6）、`include_records`、`max_records_per_cell`、`timeout_ms`（单格，默认 30000） | 主体×口径矩阵 + `summary`（`ok_cells`/`empty_cells`/`error_cells`/`partial`） | 一批公司只查某一类 |
| `quali_institutions` | — | 机构 / 口径 / 渠道 / 可用性 | 让模型先看有哪些口径，避免瞎猜 `channel` |
| `quali_sources` | — | 数据源、形态（lookup/index）、缓存天数、`caveats`、`auto_note` | 排查「为什么查不到」 |

## 7. 返回结构要点

```jsonc
{
  "schema_version": 1,
  "tool": "quali_entity",
  "ok": true,
  "query": "baidu.com",
  "resolved": {"kind": "domain", "entity_name": "北京百度网讯科技有限公司", "via": "miit/icp_web"},
  "summary": {
    "total_records": 79,
    "valid_count": 32,
    "valid_by_basis": {"verified": 32, "unverified": 0},
    "status_basis_counts": {"source": 53, "hit": 20},
    "possibly_unrelated_count": 1,
    "channels_ok": 14,
    "channels_total": 16,
    "conflicts": []
  },
  "channels": [
    {"institution": "工信部", "channel": "网站备案", "ok": true, "records_count": 10,
     "records": [{"license_no": "京ICP证030173号", "status": "valid",
                  "status_basis": "expiry", "scope": "baidu.com",
                  "related": true, "match_kind": "exact_name",
                  "observed_at": "2026-12-22T10:00:00Z"}],
     "caveats": ["…"], "source_url": "https://…"},
    {"institution": "市场监管", "channel": "食品经营许可", "ok": false,
     "error": {"kind": "blocked", "message": "云盾挑战未完成…"}, "caveats": ["…"]}
  ],
  "skipped": [{"institution": "工信部", "channel": "增值电信业务经营许可",
               "reason": "需要人工（验证码/行为验证），默认不在聚合里跑"}],
  "truncated": {"payload_removed_records": 74, "max_records_per_channel": 20}
}
```

**给模型的硬提示**（已写进每个工具的 description，也写进 Skill）：

- 顶层 `ok=true` 只代表调用完成，**不代表每个口径成功**；看 `channels[].ok` / `error` 与 `summary.channels_ok`。
- `ok=false` 是「没查成」（被拦截/超时/需人工过码），`ok=true, records_count=0` 才是「查了没命中」——两者不能混。
- `status_basis` 告诉你状态怎么来的：`source`（源站字段）/ `expiry`（按有效期算）/
  `hit`（只是命中，**没有任何有效性依据**）。**只有 `valid_by_basis.verified` 才算「已核验有效」**。
- `related=false` 是模糊匹配带回来的别家主体，不要当成同一家；`skipped` 是按设计没查，不是「没有」。
- `quali_entity` 返回的 `records[]` 保留 `status_basis`、`related`、`match_kind`、`observed_at`、`confidence`（只剥掉大的 `payload`）；这是模型判断证据的必要字段（2026-12-26 修复了曾漏保留这几个字段的 bug，并加了回归测试）。

## 8. 常见问题

**服务没起怎么办？**
`quali_*` 工具直接在 MCP 进程里跑（`core.service` / `core.entity`），**不依赖本地 HTTP 服务**。看到工具就说明连接成功；不需要先开 `qualiquery serve`。

**为什么有些口径被跳过？**
`MANUAL_ONCE`（增值电信 7 位码）默认不跑，避免一个口径把整次查询拖到 20 秒以上；
`skipped[].reason` 会说明原因。需要时传 `include_manual=true`（HTTP API）或到机构速查页单独查。

**为什么有的记录没有有效期？**
ICP 备案与药监列表本身不返回有效期。它们的 `status_basis` 会是 `hit`，`status` 为 `unknown`——
这是**如实反映**，不是缺陷。要判当前有效性，得去源站详情页（需人工/浏览器）。

**查不到 ≠ 没有资质。**
`vatsc_batch` / `customs_credit` / `nrta_radio_tv` 是本地索引，覆盖范围写在 `quali_sources` 的
`caveats` 里（例如发放名单只含部级发证）。索引没命中时返回的 `hint` 会说明该用什么命令扩大范围。

**能 Python 直接装成全局包吗？现在有 PyPI 吗？**
有。2026-12-26 已发布 `qualiquery==0.1.4` 到 PyPI：`pip install "qualiquery[mcp]==0.1.4"` 或 `uvx --from "qualiquery[mcp]==0.1.4" qualiquery mcp`。`mcp` 是 optional extra，记得 `[mcp]`；Git 直装见 §0。

**DSH 为什么要 MCP 连接器，不是插件？**

DSH 自带 `mcp-manager` 与连接器 UI（`@deepseek-ai/dsh-client-ui-connectors`）。`mcp-install --client dsh` 只向 profile patch 写入官方连接器行 `mcp-server-qualiquery`（`@deepseek-ai/dsh-mcp-manager/server`）并安装 Skill；不需要第三方插件、不改 `dsh.profile.bundles`。

**MCP Registry / 市场呢？**
仓库有 `integrations/mcp-registry/server.json`（官方 `2025-12-11` schema：`io.github.QualiQuery/qualiquery`、PyPI `qualiquery==0.1.4`、uvx stdio）和打包 README 的 `mcp-name` 标记。**官方 Registry 条目已发布**（`status=active`、`isLatest=true`）：由 `.github/workflows/publish-mcp-registry.yml` 用 `mcp-publisher v1.8.43` + GitHub Actions OIDC 提交；API 查询：`https://registry.modelcontextprotocol.io/v0/servers?search=io.github.QualiQuery%2Fqualiquery`。Registry 中名字为 `io.github.QualiQuery/qualiquery`，VS Code by-name 链接可用 `vscode:mcp/by-name/io.github.QualiQuery/qualiquery`；Cursor 继续用 §3 的 PyPI 直连链接。
