# MCP 面 DX 评审：能不能接进生产

> 评审视角：AI Agent / RAG 开发者（不是安全审计、不是功能验收）。
> 评审对象：`src/qualiquery/mcp_server.py` @ 2026-12-21 23:01:33，28,343 B，sha256 `E7601931E1D2…`
> 环境：Windows / miniconda `qualiquery` env / `mcp` 2.3.0 / 本地起 stdio 子进程按 JSON-RPC 2025-06-18 走真实帧。
> 材料：`docs/MCP.md`、`server.json`、`src/qualiquery/mcp_server.py`，外加 `core/entity.py`、`core/service.py`、`net/transport.py` 做对照。

---

## 0. 结论

**不会现在接。** 不是"这东西不行"，而是**接入它的代价大于收益**，且其中三项是协议层缺陷，靠 prompt 补不回来。

三条理由（按致命程度排）：

1. **一次 `quali_entity` 实测 90,864 字符 / 99 KB（≈3 万 token），且没有任何参数能把它压小。**
   79 条记录里有 28,892 字符是上游原始 `payload`（32%）；文档承诺的 `include_records=false` 在当前代码里**不存在**，传了会被静默忽略（实测 90,891 字符，几乎没变）。一个 agent 查两家公司就吃掉小半个上下文，没法接长任务。
   > 对照：同一份旧实现（`_compact` 还在）对同一输入返回 25,407 字符 / 29,702 B —— 这是**回归**，不是设计。

2. **三份契约互相矛盾，而且矛盾处是"静默错"。**
   按 `docs/MCP.md` / `server.json` 传 `pairs=[{institution:"customs",channel:"customs_credit"}]`，实际跑的是 `miit/icp_web`，返回 `ok:true` + 一条 ICP 备案（实测 0.03 s）。开发者按文档写的第一版代码会**成功但查错口径**。同样：`include_records` 无效、`server.json` 承诺的 2 个 resources 在 `resources/list` 里是空数组、`instructions` 说 entity「转发到本地 HTTP 服务的 /api/entity」而工具描述说「无需本地 HTTP 服务」。

3. **`quali_query` / `quali_batch` 没有任何超时参数，长调用没有 progress。**
   实测药监局口径 **18.2 s**（正常）／**18.7 s**（0 条）；`quali_query` 没有 `timeout_ms`，只能用客户端硬超时兜底。全程 0 条 `notifications/progress`。`quali_entity` 虽有 `timeout_ms`，但语义是"每个口径"而不是"整次调用"（`entity.py:212`），`DEFAULT_TOTAL_TIMEOUT = 90.0` 是死常量（`entity.py:32`，无引用）。

**修完下面 6 条，我会接**（按这个顺序，前 3 条是硬门槛）：
① entity 默认剥离 `payload` + 每口径条数上限；② 未知参数不再静默忽略（`pairs` 做别名）；③ query/batch 加 `timeout_ms`（总预算）；④ 参数校验失败也走 JSON 信封；⑤ `annotations` 补 `readOnlyHint`、参数补 description/enum；⑥ 文档+`server.json` 跟代码同步。

---

## 1. 先说一个前提：评审期间代码被人改过

我第一轮实测（22:48–22:55）测的是**旧实现**：无 `schema_version` 信封、`quali_entity` 走 `_compact`（29.7 KB）、错误是裸 `{"ok":false,"error":{...}}`、`quali_batch` 是 `values × pairs`、`run_http` 绑 `0.0.0.0` 且无守卫。

第二轮（23:01 之后）测到的已经是**重写版**（+705 行）：加了信封、`error.hint`、验证码图剥离、entity 改进程内、batch 改矩阵、HTTP 绑定守卫。中间有一版 `quali_entity` 还在转发 `/api/entity`，导致我一轮探针里它瞬间报 `Error executing tool quali_entity`。

所以本报告**只以 23:01:33 的快照为准**，并把它复制到 `.probe/mcp-dx/snap/` 固定后重跑（否则边测边变，数字没有意义）。下文所有数字都来自这个快照，同环境同缓存状态。

顺带说一句：**"评审过程中源码被并发改写"本身就是一条 DX 事实** —— 这个 MCP 面还在动，现在接进去等于接一个移动靶。建议先冻一个 tag 再谈接入。

---

## 2. 实测结果

### 2.1 协议层：干净，但薄

| 项 | 实测 | 判断 |
| --- | --- | --- |
| 握手 | `initialize` 冷启动 **1.19 / 1.24 s**（进程起→响应） | 通过 |
| stdout 洁净 | 4 轮 ≥63 帧（21+7+28+7）、单轮 1.28 MB 下行，**非 JSON 帧 0 条** | 通过 |
| 机制 | mcp 2.3.0 在 `server.run("stdio")` 里 `dup2(dup(2), 1)` 把 fd1 改道 stderr，协议走私有 fd（`mcp/server/stdio.py:87,141`）；仓库自己还有 `_stdout_guard`（`mcp_server.py:607`） | 通过（有残余风险，见下） |
| stderr | 有日志，但被 SDK 改成 `format="%(message)s"`（`mcp/server/mcpserver/utilities/logging.py:39`）→ **无时间、无级别、无工具名** | 不合格（可观测） |
| 并发 | 18.8 s 慢口径挂起时，`quali_institutions` **0.0 s** 返回 | 通过 |
| 取消 | `notifications/cancelled` 后 45 s 内无响应（符合规范：被取消的请求不回包），`ping` 0.0 s、后续调用正常 | 通过 |
| 进度 | 0 条 `notifications/progress`（带 `_meta.progressToken` 也不发） | 不合格 |
| capabilities | `tools` / `resources` / `prompts` 都声明了 | `resources/list` 返回 `[]`、`prompts/list` 返回 `[]` → **声明了空能力** |
| 契约测试 | `tests/test_mcp.py` 9 passed（0.96 s） | 通过 |

stdout 残余风险两条，写清楚免得以后踩：
- `_stdout_guard` 只包住 `_prepare()`（`mcp_server.py:629`）。`python -m qualiquery.main mcp` 在**导入期**就执行了 `app = create_app()`（`main.py:188`），早于 guard 也早于 SDK 改道 —— 导入链上任何一个 `print()` 都会直接进协议流。
- 若哪天把 `mcp` 降到 1.x（`FastMCP`）或 `dup` 失败走"就地服务"分支，这道保护就没了。现在 stdout 干净是**SDK 的功劳，不是应用层的自律**，别把它当自己挣来的。

### 2.2 工具面：信封漂亮，但体积与语义有硬伤

体积（同一快照，实测字符数）：

| 工具 | 字符数 | 说明 |
| --- | --- | --- |
| `quali_entity` (baidu.com) | **90,864**（99 KB） | 79 条记录；其中 `payload` 28,892 字符 |
| `quali_entity` `format=md` | **97,957** | Markdown 是**新增**字段（`channels` 还在），不是替代 |
| `quali_entity` `include_records=false` | 90,891 | 参数不存在，**静默忽略** |
| `quali_entity` `categories=["icp_beian"]` | 40,470 | 耗时 18.3 s ≈ 全量 18.5 s（后置过滤，不省时间） |
| `quali_institutions` | 26,198 | ≈9k token 只为拿 id |
| `quali_sources` | 8,874 | — |
| `quali_query` 10 条记录 | 9,009 | 含 `payload` |
| `quali_batch` 3 主体 | 4,078 | — |
| `quali_batch` 55 主体 | 24,403 | 截到 50，`limits.values_truncated=true`（已暴露，好） |

**字段稳定性**：`quali_entity` / `quali_batch` / 元数据工具都带 `schema_version` + `tool` + `ok`，字段名稳定，没有把 `payload` 灌满**所有**工具 —— 但 entity 和 query 仍然带 `payload`、`id`、`confidence`、`observed_at`、`license_no_normalized`、`cached` 这些对回答"有没有这个证"毫无用处的字段。

**失败语义**（这是新实现做得最好的部分）：

| 场景 | 返回 | 判断 |
| --- | --- | --- |
| 不存在的 channel | `ok:false`, `error.kind=not_available` + hint「先调 quali_institutions 查 institution_id / channel_id」 | 可恢复 ✓ |
| 空 value | `ok:false`, `bad_request` + hint | 可恢复 ✓ |
| 非法 mode | `bad_request` + hint 列出合法值 | 可恢复 ✓ |
| `value=123`（类型错） | **裸英文 pydantic 文本**（`Error executing tool quali_query: 1 validation error…errors.pydantic.dev/…`），`isError:true`，无 JSON、无 kind、无 hint | **不合格**——唯一的非结构化出口 |
| 需要人工过码（vatsc） | `captcha_required` + `ticket` + `length=7` + `alternative{channel_id:"vatsc_batch"}` + `image_omitted:true, image_bytes:1979` | 优秀 ✓（行业里少见的正确做法） |
| 慢源 0 条（nmpa） | 18.7 s → `ok:true, records:[], error:null, hint:null` | 危险：**没有任何解释** |
| 替代源输入不匹配 | `error.message="该源只支持统一社会信用代码（18 位）查询"`，但 `hint="源站暂时不可用…可稍后重试或换渠道"` | **hint 指错修复路径**（该说"补 USCC 或换回 nmpa_device"） |
| batch 单格失败 | `summary.partial=true`、`ok_cells/empty_cells/error_cells` 分开计数、`by_target` 定位口径 | 优秀 ✓ |
| batch 一个合法口径都没有 | `bad_request` + hint + `invalid_targets` | 可恢复 ✓ |

> 关于"传一个不存在的服务地址"：当前 MCP 工具面**没有**任何地址类入参，`QUALIQUERY_API_URL` 那条转发路径（`_post_entity`）已经没人调用（见 2.3）。所以我用四个等价场景覆盖它的意图：institution/channel 不存在、参数类型错、空值、非法 mode。旧实现里那个"本地服务没起 → `service_unavailable`"的失败模式，现在只会出现在 `instructions` 的文案里。

关于最后那条「慢源 0 条」我做了对照，怕冤枉它：
- 同一工具、同一源：`重庆医药集团` → 18.2 s、**20 条**（干净、健康）；`重庆华森制药股份有限公司` → 18.7 s、**0 条**、`hint:null`。
- 所以不是"整源被拦"，而是**"0 条"这个结论没有携带任何解释字段**。同一个字段既可能是"确实没有"、也可能是"关键词写法不同"、也可能是"瑞数拦了但适配器吞了"，模型无法分辨，而源站自己的 caveats 明明写着「按主体名称关键词模糊匹配，未命中不代表未备案」。
- 对比：index 型口径 0 条时会带 `hint`（`service.py:112`），lookup 型不带 —— 同一个概念两种行为。

**`ok` 的语义在两个工具里不一样**，这点对 agent 很致命：
- `quali_query`：`ok` = 这次查询成功；
- `quali_entity`：`ok` 恒为 true（代码 `data.pop("ok"); _envelope(..., True)`，`mcp_server.py:320`），只表示"聚合跑完了"。全部口径失败它也是 `ok:true`。
一个按 `ok` 分流的 agent 会把"全挂"读成"成功"。

**参数被接受但无效**（比报错更坏）：

| 参数 | 文档 | 实际 |
| --- | --- | --- |
| `quali_entity.include_records` | `docs/MCP.md:57`、`server.json:23` | 不存在，静默忽略 |
| `quali_batch.pairs` | `docs/MCP.md:59`、`server.json:35` | 不存在，**回落到默认 `miit/icp_web` 并返回 ok:true** |
| `quali_entity.mode=force_refresh` | 描述里写明"跳过整份缓存" | 校验通过但**从未转发**给 `run_entity`（`mcp_server.py:299`），实测 18.82 s vs auto 18.56 s，无差异 |
| `quali_entity.categories` | hint 里说"收窄到少数几个口径"可以更快 | 先全量查完再过滤（`mcp_server.py:309`），**不省时间**，且过滤后 `summary` 仍是全量 78 条 / 17 口径 |
| `include_manual=true` | `docs/MCP.md:93` + 每条 `skipped.reason` 都在劝你这么传 | MCP 面**没有这个参数**（`entity.py:137` 的提示是死路） |

### 2.3 契约漂移对照

| 位置 | 文档说 | 代码是 |
| --- | --- | --- |
| entity 入参 | `value` + `include_records` (`docs:57`) | `value/kind/categories/timeout_ms/mode/format` |
| batch 入参 | `values[]` + `pairs[]` (`docs:59`) | `values[]` + `targets: ["miit/icp_web"]` |
| 返回样例 | `{ok,query,resolved,summary,channels,skipped}` (`docs:71-78`) | 外层还有 `schema_version`/`tool`，且 entity 的 `ok` 恒 true |
| resources | `qualiquery://institutions`、`qualiquery://sources` (`server.json:50`) | `resources/list` → `[]` |
| HTTP 传输 | "多客户端共用，或跑在另一台机器上"（`docs:8`） | `_guard_public_bind` 拒绝非 loopback 绑定（除非设 `QUALIQUERY_ALLOW_INSECURE_PUBLIC=1`）——**这是对的改进，但文档没跟上** |
| 环境变量 | `QUALIQUERY_API_URL` / `QUALIQUERY_API_TOKEN` | `_post_entity`/`api_base` 已**无人调用**（死代码 ~120 行），设了没有任何效果 |

死代码还带一句话术污染：`instructions` 里"quali_entity 一键全查（转发到本地 HTTP 服务的 /api/entity）"和 `service_unavailable` 这个 `error.kind` 都是那条死路径的残留，模型会读到"需要先起服务"的错误前提。

### 2.4 返回值是否"对模型友好"

- **结构**：好。`summary` + `channels[]` + `skipped[]` 的骨架是对的，`skipped` 现在能带原因（旧实现丢了），这是刚修好的。
- **信息密度**：差。这 99 KB 里真正回答问题的不到 1/3，其余是逐条记录的原始字段。
- **可裁剪性**：没有。`include_records` 已删、`categories` 只后置过滤、`format=md` 反而更大 —— 模型**没有任何办法**要一份"只要结论"的版本。
- **可判断性**：一半。`error.kind` 分类清楚、hint 多数可执行；但"0 条"不解释、`ok` 语义分裂、hint 有时指错方向。

---

## 3. 必须修（协议层优先）

### P0-1 输出体积不可控（堵住接入口的第一道门）

- 位置：`mcp_server.py:299-321`（`_envelope(..., **data)` 原样带出）、`core/entity.py:224-226`（`quick_query` 的 records 含 `payload` 直接放回）。
- 实测：90,864 字符 / 79 条 / `payload` 占 28,892。
- 修法（三条一起做）：
  1. `quali_entity(..., omit_payload: bool = True, max_records_per_channel: int = 20, record_fields: list[str] | None = None)`，默认剔除 `payload`/`raw`/`id`/`confidence`；
  2. 被剔除时在 channels 里回 `payload_available: true, payload_via: "GET /api/observation/{id}"`（给出取全量的正路，而不是让模型猜）；
  3. `format=md` 不要和 `channels` 同时返回（现在 99 KB + 7 KB markdown），或者 `format=md` 时自动 `omit_payload`。
- 验收：同一输入 < 25,000 字符（旧 `_compact` 版本是 25,407 字符，说明做得到）。

### P0-2 未知参数静默忽略 + 契约同步

- 位置：`mcp_server.py:249`（entity 签名）、`473`（batch 签名）。
- 修法：
  1. 参数模型加 `model_config = ConfigDict(extra="forbid")` —— 传错参数立刻 `bad_request` 并列出合法参数名。宁可报错，也不要"跑错口径还 ok:true"。
  2. 过渡期给 `pairs` / `include_records` 做**别名映射**并在响应里回 `deprecated_arguments: [{"received":"pairs","use":"targets"}]`。
  3. `docs/MCP.md`、`server.json` 与代码走同一个 PR；`server.json` 的 `resources` 要么实现、要么删。

### P0-3 超时

- `quali_query` / `quali_batch` 无任何超时参数。单请求受 `config.system.http_client_timeout=30` 约束，但一个口径可能串行打多个请求（ICP 深翻页、cac 五列表），总时长不可控；`quali_entity` 的总预算常量 `DEFAULT_TOTAL_TIMEOUT=90.0` 是死代码。
- 修法：所有工具加 `timeout_ms`（**整次调用**预算，用 `asyncio.wait_for` 包住 handler），超时返回 `ok:false, error.kind=timeout` + 已拿到的部分（`partial: true`）+ "调大 timeout_ms 或收窄 categories/targets"。
- `quali_entity.timeout_ms` 目前是"每口径"语义（`entity.py:212`），要么改名 `per_channel_timeout_ms` 并新增 `total_timeout_ms`，要么改成语义与名字一致。

### P0-4 错误出口统一

- 位置：参数校验失败走 SDK 默认路径（`mcp_server.py` 上没有 `model_validate` 包装），产出裸英文文本。
- 修法：在 handler 入口自己校验（或注册异常映射），把 `ValidationError` 变成
  `{"schema_version":1,"tool":"…","ok":false,"error":{"kind":"bad_request","message":"…","hint":"…","fields":[{"field":"value","problem":"应为字符串"}]}}`，`isError` 保持 false（内容仍是 JSON，客户端才能统一解析）。
- 同时统一 `ok` 语义：entity 的 `ok` 改成"查询成功"（`summary.channels_ok > 0`），或保留恒 true 但把字段改名 `tool_ok`，别和 query 抢同一个键。

### P1-1 schema 质量（模型选错工具/参数的主因）

实测 `tools/list`：5 个工具 **`annotations` 全为 null**、**`outputSchema` 全是 `{result: string}`**、**参数 0 个 description、0 个 enum、无数值边界**。

- `annotations` 补上：`ToolAnnotations(readOnlyHint=True, idempotentHint=False, openWorldHint=True)`。现在客户端无法判断这是只读工具，每次调用都要弹确认；`openWorldHint` 也让宿主知道它会打外网。
- `outputSchema` 现在是个"假 schema"：声明输出是一个 string，而 `structuredContent` 实际是 `{"result": "…整段 JSON 字符串…"}`（双重编码，客户端渲染出来是转义大字符串）。要么用 pydantic 模型声明真实结构 + `structured_output=True`，要么**删掉 outputSchema**。
- 参数补 `Field(description=…)`；`mode`/`kind`/`format` 用 `Literal` 出 enum；`timeout_ms` 加 `ge/le`（现在 schema 是裸 integer，代码里却夹在 1_000–180_000）；`max_records_per_cell` 加 `ge=0, le=200`。

### P1-2 可观测

- 现在 stderr = 裸消息，没有 `call_id`/工具名/耗时，一次 19 s 的调用在日志里只有一行「速查 … 18901ms」，对不上是哪次工具调用。
- 修法：`logging.Formatter` 输出 JSON 行，每次 `tools/call` 打一条 `{call_id, tool, args_digest, ok, error_kind, elapsed_ms, records, bytes, cache_hit}`；信封里回 `meta.call_id`，用户贴日志能对上。
- 长调用发 `notifications/progress`（handler 接 `ctx`，`ctx.report_progress`），entity 按口径完成数推。

### P1-3 空结果要带解释

- `_one` 在 `records` 为空且 `ok` 为真时，把 `adapter.caveats` 的前 1–2 条塞进 `hint`（index 型已经这么做，lookup 型没做）。一行代码，直接决定模型会不会说"该公司没有医疗器械经营资质"。

### P1-4 hint 不要覆盖更具体的 message

- `_annotate_query`（`mcp_server.py:363-379`）按 `kind` 一律补一条通用 hint，哪怕 `message` 已经指明了更具体的修法：`message="该源只支持统一社会信用代码（18 位）查询"` 配的却是 `hint="源站暂时不可用…可稍后重试或换渠道"`，把模型往"重试"而不是"补 USCC / 换 source"上引。只在 `hint` 缺失时兜底，并给"输入类型不匹配"单独一个 `kind`（如 `input_mismatch`）。

### P1-5 清理

- 删 `_post_entity` / `_interpret_entity_response` / `_ApiError`（~120 行无调用者）与 `QUALIQUERY_API_URL/TOKEN` 相关话术；
- `instructions` 里"转发到 /api/entity"必须删（和工具描述正面冲突）；
- `entity.py` 的 `DEFAULT_TOTAL_TIMEOUT` 要么用上要么删；
- `skipped.reason` 里"或传 include_manual=true"在 MCP 面是死路，改成"见 quali_query + source 参数"。

---

## 4. 工具描述建议（可直接替换）

下面 5 段按**当前参数面**写，可以直接贴进 `@server.tool(description=...)`。共同改动：每条都补了"什么时候别用"、成本量级（秒 / KB）、`ok` 与 `error.kind` 的读法、以及下一步动作。

```python
@server.tool(
    name="quali_entity",
    description=(
        "【一键全查｜慢且大】一个主体 × 所有适用口径，实测 15–25 秒、约 100 KB（≈3 万 token）。"
        "\n什么时候用：用户问「这家公司/这个域名到底有哪些资质」，或你要一份完整画像。"
        "\n什么时候别用：只要某一类（如只要 ICP 备案）→ quali_query，1–2 秒、<10 KB；"
        "一批公司查同一类 → quali_batch；上下文快满时不要用本工具。"
        "\n返回：resolved（解析出的主体）/ summary（按类别计数、有效/失效/未列入、channels_ok÷channels_total）/ "
        "channels[]（每口径 ok、records_count、records、error）/ skipped[]（本次主动跳过的口径与原因）。"
        "\n怎么读：ok 只代表「聚合跑完了」，不代表查到了——先看 summary.channels_ok 再看 channels[].ok。"
        "error.kind=blocked/unavailable/parse_error 是「没查成」；records_count=0 才是「查了没有」。"
        "skipped 里的口径（人工过码、输入类型不匹配）是**没跑**，不要写成「无此资质」。"
        "\n参数注意：categories 只在结果里过滤、不会变快；timeout_ms 是每个口径的超时，不是整次调用的预算；"
        "format=md 会在 JSON 之外**额外**附一份 Markdown（体积更大，不是替代）。"
    ),
)

@server.tool(
    name="quali_query",
    description=(
        "【单条查询｜快】一个主体 × 一个口径，0.02–19 秒（慢源约 19 秒），通常 <10 KB。"
        "\n什么时候用：已经知道要查哪一类（institution/channel 来自 quali_institutions），"
        "如 miit/icp_web 查域名备案、miit/icp_black 查违法通报。"
        "\n什么时候别用：不知道口径 id → 先 quali_institutions（一次 26 KB，但比查错口径便宜）；"
        "要多口径 → quali_entity。"
        "\n失败语义（ok=false 时读 error.kind）：bad_request 按 hint 改输入；not_available 换 institution/channel；"
        "captcha_required 要真人看图、工具替不了——按 error.extra.alternative 换免码渠道；"
        "blocked 是 WAF/频控，可稍后或换 source 重试；unavailable 读 message（可能是输入类型不匹配）；"
        "parse_error 是站点改版，别读成「没有」。"
        "\n注意：ok=true 且 records=[] 只表示「这个口径本次没命中」，慢源可能被拦或关键词写法不同，不要直接下结论。"
    ),
)

@server.tool(
    name="quali_batch",
    description=(
        "【批量｜中速】values × targets 矩阵核对，进程内并发（默认 concurrency=2，上限 6）。"
        "\n什么时候用：一批准入清单只查同一/少数几类资质，例如 30 家公司查 ICP 备案。"
        "\n什么时候别用：要每个主体的全部资质 → quali_entity（批量不做主体解析）；"
        "只查 1 个主体 1 个口径 → quali_query 更省。"
        "\ntargets 写法：字符串数组，元素是 \"institution/channel\"，如 [\"miit/icp_web\",\"cac/genai\"]，最多 8 个。"
        "values 去重后最多 50 个，超出会截断——看 limits.values_truncated 才知道自己传超了。"
        "不要传 pairs=[{institution,channel}]（旧写法，会被忽略并回落到默认口径 miit/icp_web）。"
        "\n返回：summary（ok_cells / empty_cells / error_cells 分开计数，partial=true 表示有格子失败，"
        "by_target 指出是哪个口径）+ matrix[].cells[]（每格 ok、records_count、records、cached、elapsed_ms、error）+ limits。"
        "\n失败语义：单格失败只降级该格，整批照常返回；只有「一个可执行口径都没有」才是 ok=false + bad_request。"
    ),
)

@server.tool(
    name="quali_institutions",
    description=(
        "【元数据｜大】部门 → 口径 → 渠道全集，实测 26,198 字符 / 38 KB（≈1.1 万 token）。"
        "\n什么时候用：调 quali_query / quali_batch 之前确认 institution_id、channel_id、输入格式（placeholder）、"
        "哪个渠道免验证码（sources[].captcha）、以及已知限制（caveats）。查错口径的代价比这一次查询大。"
        "\n什么时候别用：已知 id 时不要重复调；只想看数据源形态/缓存天数 → quali_sources。"
    ),
)

@server.tool(
    name="quali_sources",
    description=(
        "【元数据】已注册数据源清单：通道类型（index 本地索引快照 / lookup 实时查询）、覆盖类别、"
        "可接受的输入类型、验证码形态、缓存天数、已知限制。"
        "\n什么时候用：排查「为什么这个口径查不到/查得慢」；确认某渠道是否必须人工过码；判断某类别是否只覆盖部分数据。"
        "\n什么时候别用：查具体主体的资质 → quali_query / quali_batch / quali_entity。"
    ),
)
```

同时建议的 schema 补丁（与上面描述配套）：

```python
from mcp.types import ToolAnnotations  # mcp 2.x

_COMMON = dict(
    annotations=ToolAnnotations(readOnlyHint=True, idempotentHint=False, openWorldHint=True),
)

async def quali_entity(
    value: Annotated[str, Field(description="公司名 / 域名 / 统一社会信用代码，1–200 字符")],
    categories: Annotated[list[str] | None, Field(description="只要这些资质类别（只在结果里过滤，不会变快）")] = None,
    timeout_ms: Annotated[int, Field(description="每个口径的超时预算", ge=1000, le=180000)] = 60_000,
    mode: Annotated[Literal["auto", "force_refresh"], Field(description="auto 走缓存；force_refresh 跳过缓存")] = "auto",
    format: Annotated[Literal["json", "md"], Field(description="json 结构化；md 额外附一份 Markdown")] = "json",
) -> str: ...
```

（`outputSchema` 要么删，要么用 pydantic 模型 + `structured_output=True`；现在这个 `{result: string}` 只会误导客户端。）

---

## 5. 生产接入方案（如果按上面的清单修完，我会这么落）

### 5.1 传输

- **个人/桌面（Claude Desktop、Cursor、Cline）**：stdio，一客户端一进程。
  ```json
  {"mcpServers": {"qualiquery": {
    "command": "qualiquery", "args": ["mcp"],
    "env": {"QUALIQUERY_HOME": "D:\\QQ-data"}
  }}}
  ```
  用安装后的 `qualiquery` 入口，别用 `python -m qualiquery.main mcp`（导入期会构建 FastAPI app，冷启动多 ~1 s，且导入期的 stdout 不在保护范围内）。
- **团队/远程**：`streamable-http` 绑 **127.0.0.1** + 前置 Caddy/nginx 做 bearer + TLS。**不要**为了"方便"设 `QUALIQUERY_ALLOW_INSECURE_PUBLIC=1`：MCP HTTP 传输本身没有认证，而 `/api/*` 那套 `auth.enable` 管不到它（`mcp_server.py:644` 的 `run_http` 不经过 `require_auth`）。
- 二选一的判断标准：**要不要共享缓存**。entity 一次 19 s，靠的是 30 天缓存；N 个 stdio 进程各有自己的 SQLite 文件（`QUALIQUERY_HOME` 不同）就会重复打源站；共享同一个 `QUALIQUERY_HOME` 则多进程写同一 SQLite（`db.py` 没开 WAL、没设 `busy_timeout`）。团队场景选**一个** HTTP MCP 进程 + 代理，别选 N 个 stdio。

### 5.2 隔离

- MCP 进程与 Web 服务分进程；MCP 只需要 `data/` 与 `config.yml`（只读），不需要 `apps/web/dist`。
- 容器里：只挂 data 卷，`config.yml` 用 secret 挂载，别把 `.git` 和 `logs/` 带进去。
- 每个客户端一个进程，但**共享同一个 data 目录**时，先给 SQLite 加 `PRAGMA journal_mode=WAL` 与 `busy_timeout=5000`（现在靠 5 s 默认重试，并发写会偶发 `database is locked`）。

### 5.3 限流与去重

- 工具内已有 `concurrency` 2–6 的批内限速、源站级 `core.ratelimit`；缺的是**入口级**：
  - 按工具令牌桶：`quali_entity` 6 次/分（一次 17 个源站请求）、`quali_batch` 10 次/分、`quali_query` 60 次/分、元数据 30 次/分；
  - 全局并发 4；
  - **同主体 in-flight 去重**：两个 agent 同时问同一家公司会打 2 遍 17 个源站请求，必须合并（进程内 `dict[value, asyncio.Task]`）。
- 需要人工过码的口径（vatsc / gsxt）保持在 `skipped` 里，不做自动化绕过——这条是产品边界，也是合规边界，接入方案里要显式保留。

### 5.4 观测

- stderr 打 JSON 行（见 P1-2），再加 `/metrics`（Prometheus 文本即可）：`mcp_calls_total{tool,ok}`、`mcp_elapsed_seconds`（直方图）、`mcp_response_bytes`、`mcp_error_kind_total{kind}`、`mcp_skipped_channels`、缓存命中率。
- SLO 建议：`quali_query` p95 < 5 s、`quali_entity` p95 < 30 s、error 率 < 10%（源站侧 blocked 单独计，不算我们的可用性）。
- 每次调用在信封里回 `meta: {call_id, elapsed_ms, cache_hit, truncated}` —— 现在只有 entity 有 `elapsed_ms`，batch 有 `summary.elapsed_ms`，query 有 `elapsed_ms`，但都没有 `call_id`。

### 5.5 客户端侧保护

- 硬超时：query 30 s / batch 120 s / entity 120 s；收到超时不要盲目重试（源站会加封）。
- entity 结果先本地摘要再进上下文（或等 P0-1 落地后用 `omit_payload`）。
- 对 `ok=false` 最多重试 1 次，且只在 `blocked` 时重试；`bad_request`/`not_available` 重试无意义。

### 5.6 上线门槛（建议进 CI）

把 `.probe/mcp-dx/` 里的探针收成 `tests/mcp_smoke.py`，断言 6 条：
1. 握手 < 5 s；2. stdout 无非 JSON 帧；3. `tools/list` 5 个工具、每个参数都有 description、`annotations.readOnlyHint=true`；
4. `pairs` / `include_records` 不再静默（报错或别名，二者必居其一）；5. `quali_entity` 响应 < 25 KB；6. 慢口径有 `timeout_ms` 且能返回 `error.kind=timeout`。

---

## 6. 附：实际跑出来的 JSON-RPC 交互记录（脱敏）

用 `subprocess` 起 `python -m qualiquery.main mcp`，stdin/stdout 走换行分隔 JSON。以下为原帧摘录（`ticket` 已替换，图像 base64 已由服务端剥离）。

**① 握手**（1.24 s）

```jsonc
--> {"jsonrpc":"2.0","id":1,"method":"initialize","params":{
       "protocolVersion":"2025-06-18","capabilities":{},
       "clientInfo":{"name":"dx-probe","version":"0.0.1"}}}
<-- {"jsonrpc":"2.0","id":1,"result":{
      "protocolVersion":"2025-06-18",
      "capabilities":{"tools":{"listChanged":false},
                      "resources":{"subscribe":false,"listChanged":false},
                      "prompts":{"listChanged":false}},
      "serverInfo":{"name":"qualiquery","title":"QualiQuery","version":"0.1.0",
                    "description":"国内资质证照查询聚合：ICP 备案、公安备案、算法与生成式 AI 备案、各类许可"},
      "instructions":"…quali_entity 一键全查（转发到本地 HTTP 服务的 /api/entity）…"}}
```

**② 工具面：annotations 缺失、outputSchema 是假的**

```jsonc
<-- {"jsonrpc":"2.0","id":2,"result":{"tools":[
      {"name":"quali_entity",
       "description":"【一键全查】…（无「什么时候别用」、无体积/耗时）",
       "inputSchema":{"type":"object","required":["value"],"properties":{
          "value":{"title":"Value","type":"string"},
          "timeout_ms":{"default":60000,"title":"Timeout Ms","type":"integer"},
          "mode":{"default":"auto","title":"Mode","type":"string"},
          "format":{"default":"json","title":"Format","type":"string"}}},
       "outputSchema":{"type":"object","required":["result"],
          "properties":{"result":{"title":"Result","type":"string"}}},
       "annotations": null}
    ]}}
```

**③ 错误可恢复（不存在的 channel）** —— 这条是新实现做得最好的地方

```jsonc
--> {"jsonrpc":"2.0","id":10,"method":"tools/call","params":{
       "name":"quali_query","arguments":{"value":"example.com","institution":"miit","channel":"nope"}}}
<-- {"jsonrpc":"2.0","id":10,"result":{"isError":false,"content":[{"type":"text","text":
      "{\n  \"schema_version\": 1,\n  \"tool\": \"quali_query\",\n  \"ok\": false,\n
        \"error\": {\n    \"kind\": \"not_available\",\n
        \"message\": \"该口径没有可用数据源（或指定的渠道不可用）\",\n
        \"hint\": \"口径不存在，或该口径还没有可用数据源。先调 quali_institutions 查 institution_id / channel_id。\"\n  }\n}"}]}}
```

**④ 错误不可恢复（参数类型错）** —— 唯一的裸文本出口

```jsonc
--> {"jsonrpc":"2.0","id":11,"method":"tools/call","params":{
       "name":"quali_query","arguments":{"value":123}}}
<-- {"jsonrpc":"2.0","id":11,"result":{"isError":true,"content":[{"type":"text","text":
      "Error executing tool quali_query: 1 validation error for quali_queryArguments\nvalue\n
       Input should be a valid string [type=string_type, input_value=123, input_type=int]\n
       For further information visit https://errors.pydantic.dev/2.14/v/string_type"}]}}
```

**⑤ 契约漂移导致静默错（文档写的 `pairs`）** —— 0.03 s 返回 `ok:true`，跑的是 `miit/icp_web`

```jsonc
--> {"jsonrpc":"2.0","id":3,"method":"tools/call","params":{
       "name":"quali_batch","arguments":{
         "values":["example.com"],
         "pairs":[{"institution":"customs","channel":"customs_credit"}]}}}
<-- {"jsonrpc":"2.0","id":3,"result":{"isError":false,"content":[{"type":"text","text":
      "{\n  \"schema_version\": 1,\n  \"tool\": \"quali_batch\",\n  \"ok\": true,\n
        \"summary\": {\n    \"values\": 1,\n    \"targets\": 1,\n    \"cells\": 1,\n
          \"ok_cells\": 1,\n    \"empty_cells\": 0,\n    \"error_cells\": 0,\n
          \"records_total\": 1,\n    \"partial\": false,\n    \"elapsed_ms\": 22,\n
          \"by_target\": {\"miit/icp_web\": {\"ok\":1,\"empty\":0,\"error\":0,\"records\":1}}},\n
        \"targets\": [{\"target\":\"miit/icp_web\",\"institution_id\":\"miit\",\"channel_id\":\"icp_web\"}],\n
        \"limits\": {\"max_values\":50,\"max_targets\":8,\"concurrency\":2,
                     \"values_truncated\":false,\"targets_truncated\":false}}"}],
      "structuredContent":{"result":"…同一段 JSON 字符串…"}}}
```

**⑥ 取消 + 服务仍活**

```jsonc
--> {"jsonrpc":"2.0","id":27,"method":"tools/call","params":{"name":"quali_query",
       "arguments":{"value":"某医药公司","institution":"nmpa","channel":"medical_device","mode":"force_refresh"}}}
--> {"jsonrpc":"2.0","method":"notifications/cancelled",
       "params":{"requestId":27,"reason":"user closed the view"}}      // 发送于第 4 秒
    // 45 s 内没有任何 id=27 的响应（符合规范：被取消的请求不回包）
--> {"jsonrpc":"2.0","id":28,"method":"ping","params":{}}
<-- {"jsonrpc":"2.0","id":28,"result":{}}                              // 0.0 s，服务没有被塞死
```

**⑦ 慢口径：19 秒换来一个没有解释的「0 条」**

```jsonc
<-- {"jsonrpc":"2.0","id":26,"result":{"isError":false,"content":[{"type":"text","text":
      "{\n  \"schema_version\": 1,\n  \"tool\": \"quali_query\",\n  \"ok\": true,\n
        \"institution_id\": \"nmpa\",\n  \"channel_id\": \"medical_device\",\n
        \"source_id\": \"nmpa_device\",\n  \"elapsed_ms\": 18678,\n  \"cached\": false,\n
        \"records\": [],\n  \"raw\": null,\n  \"error\": null\n}"}]}}
```
（同一工具同一源换一个主体：18.2 s、20 条记录。所以"0 条"本身不假，缺的是"为什么 0 条"。）

---

## 7. 复现

探针脚本（gitignored，不进仓库）：

```
.probe/mcp-dx/probe_snap.py     # 主套件：握手/工具面/体积/错误/批量子集（21 例）
.probe/mcp-dx/probe4.py         # 文档参数是否生效 + 体积/耗时对照
.probe/mcp-dx/probe5.py         # 「0 条」vs「被拦」对照 + 替代渠道
.probe/mcp-dx/snap/src          # 固定快照（mcp_server.py sha256 E7601931E1D2…）
.probe/mcp-dx/transcript*.json  # 原始结果
```

```powershell
# 固定快照后重跑（不受仓库继续被改的影响）
$env:PYTHONPATH="E:\QualiQuery\.probe\mcp-dx\snap\src"
E:\ProgramData\Miniconda3\envs\qualiquery\python.exe -u .probe\mcp-dx\probe_snap.py
```

---

## 8. 一句话给拍板的人

这个 MCP 的**骨架是对的**（信封、`error.kind`、验证码剥离、批量部分失败、取消、stdout 洁净都合格），但**成本和契约还没到生产标准**：单次全查约 100 KB 且不可裁剪、文档写的参数会静默跑错口径、长调用无超时无进度。上面 6 条修完（估计 1–2 天），我会把它接进去；现在接，是把调试成本和源站封禁风险一起转嫁给调用方。
