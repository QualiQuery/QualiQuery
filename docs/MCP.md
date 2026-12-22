# MCP 接入（给 AI 用）

QualiQuery 自带 MCP server，两种传输都支持：

| 传输 | 命令 | 用途 |
| --- | --- | --- |
| stdio | `qualiquery mcp` | 桌面客户端（Claude Desktop / Cursor / Cline）本地拉起 |
| streamable-http | `qualiquery mcp-http --host 127.0.0.1 --port 16182` | 多客户端共用，或跑在另一台机器上 |

> stdio 模式**只往 stderr 打日志**，stdout 只走协议帧（mcp 2.x 会把 fd1 重定向到 stderr，
> 但自己的代码仍不要 `print()`）。

## 三种客户端的配置

### Claude Desktop（`claude_desktop_config.json`）

```json
{
  "mcpServers": {
    "qualiquery": {
      "command": "E:\\ProgramData\\Miniconda3\\envs\\qualiquery\\python.exe",
      "args": ["-m", "qualiquery.main", "mcp"],
      "env": { "PYTHONPATH": "E:\\QualiQuery\\src" }
    }
  }
}
```

### Cursor / Cline（`mcp.json`）

```json
{
  "mcpServers": {
    "qualiquery": { "command": "qualiquery", "args": ["mcp"] }
  }
}
```

或走 HTTP：`{"mcpServers": {"qualiquery": {"url": "http://127.0.0.1:16182/mcp"}}}`

## 工具清单

所有工具都带 `read_only_hint=true`（只读、不写源站、不改本地数据）。

| 工具 | 入参 | 返回 | 什么时候用 |
| --- | --- | --- | --- |
| `quali_entity` | `value`（公司名/域名/USCC）、`kind?`、`categories?`、`format`（json\|md）、`timeout_ms`（默认 60000，最大 180000）、`include_records`（默认 true）、`max_records_per_channel`（默认 20） | 主体解析 + 分机构资质 + `summary`（含 `valid_by_basis`、`conflicts`）+ `skipped` | **首选**。「这家公司有什么资质」一次拿全 |
| `quali_query` | `value`、`institution`、`channel`、`kind?`、`mode`（auto\|force_refresh）、`source?`、`timeout_ms`（默认 60000） | 单口径记录 | 只关心某一类时用，比全查快 |
| `quali_batch` | `values[]`、`targets[]`（`"miit/icp_web"`）或 `pairs[]`（`[{institution,channel}]`）、`mode`、`concurrency`（≤6）、`include_records`、`max_records_per_cell`、`timeout_ms`（单格，默认 30000） | 主体×口径矩阵 + `summary`（`ok_cells`/`empty_cells`/`error_cells`/`partial`） | 一批公司只查某一类 |
| `quali_institutions` | — | 机构 / 口径 / 渠道 / 可用性 | 让模型先看有哪些口径，避免瞎猜 `channel` |
| `quali_sources` | — | 数据源、形态（lookup/index）、缓存天数、`caveats`、`auto_note` | 排查「为什么查不到」 |

## 返回结构要点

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
                  "related": true, "match_kind": "exact_name"}]},
    {"institution": "市场监管", "channel": "企业信用信息", "ok": false,
     "error": {"kind": "blocked", "message": "云盾挑战未完成…"}, "caveats": ["…"]}
  ],
  "skipped": [{"institution": "工信部", "channel": "增值电信业务经营许可",
               "reason": "需要人工（验证码/行为验证），默认不在聚合里跑"}],
  "truncated": {"payload_removed_records": 74, "max_records_per_channel": 20}
}
```

**给模型的硬提示**（已写进每个工具的 description）：

- `ok=false` 是「没查成」（被拦截/超时），`records_count=0` 才是「查了没有」——两者不能混。
- `status_basis` 告诉你这个状态是怎么来的：`source`（源站字段）/ `expiry`（按有效期算）/
  `hit`（只是命中，**没有任何有效性依据**）。**只有 `valid_by_basis.verified` 才算「已核验有效」**。
- `related=false` 是模糊匹配带回来的别家主体，不要当成同一家。
- `skipped` 是**按设计没查**的口径，别把缺席当结论。

## 常见问题

**服务没起怎么办？**
`quali_*` 工具直接在当前进程里跑（`core.service` / `core.entity`），**不依赖本地 HTTP 服务**。

**为什么有些口径被跳过？**
`MANUAL_ONCE`（增值电信 7 位码、企业信用极验点选）默认不跑，避免一个口径把整次查询拖到 20 秒以上；
`skipped[].reason` 会说明原因。需要时传 `include_manual=true`（HTTP API）或到机构速查页单独查。

**为什么有的记录没有有效期？**
ICP 备案与药监列表本身不返回有效期。它们的 `status_basis` 会是 `hit`，`status` 为 `unknown`——
这是**如实反映**，不是缺陷。要判当前有效性，得去源站详情页（需人工/浏览器）。

**查不到 ≠ 没有资质。**
`vatsc_batch` / `customs_credit` / `nrta_radio_tv` 是本地索引，覆盖范围写在 `quali_sources` 的
`caveats` 里（例如发放名单只含部级发证）。索引没命中时返回的 `hint` 会说明该用什么命令扩大范围。
