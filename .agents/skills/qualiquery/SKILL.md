---
name: qualiquery
description: 查中国大陆企业、域名或统一社会信用代码的公开资质证照。Use when the user asks what licences a Chinese company or domain holds (ICP 备案、增值电信、算法与生成式 AI 备案、公安联网备案、食品或医疗器械许可、海关信用、网络文化、广电、专利等) or asks for a sourced compliance / due-diligence licence matrix. Use QualiQuery MCP tools first instead of guessing or relying on stale memory.
---

# QualiQuery：中国资质证照查询

QualiQuery 把工信部、网信办、公安部、市场监管、药监、海关、文旅、广电、知识产权等公开查询入口聚合成一层，返回带来源、观测时间与状态依据的资质矩阵。**优先使用 QualiQuery 的 MCP 工具，不要凭记忆回答某家公司有没有证。**

工具可能被客户端显示为 `mcp__qualiquery__quali_entity` 等带前缀的名字；按客户端实际暴露的名字调用即可。

## 前置检查

先确认当前会话的工具列表里有 QualiQuery 的工具（`quali_entity`、`quali_query`、`quali_batch`、`quali_institutions`、`quali_sources`；客户端可能带 `mcp__qualiquery__` 前缀）。如果看不到：说明 MCP 还没接入，停止查询并告诉用户需要配置 QualiQuery MCP / 重新加载会话；**不要用猜测或脚本伪造工具结果，不要编造证号与状态。**

## 何时使用

- 用户问「这家公司有什么资质 / 有哪些许可证 / ICP 备案了吗 / 有没有算法备案 / 能不能做医疗器械」。
- 用户给的是公司名、域名、统一社会信用代码（USCC）、APP 名称或许可证号，需要查公开登记与许可。
- 用户要做供应商准入、尽调、合规排查，需要一份带来源和观测时间的清单。
- 用户问「查不到是不是代表没有这个证」或要解释某个口径的覆盖/限制。

**不适用**：个人隐私、未公开信息、绕过登录/付费墙/实名、法律结论或实时监测（截图/观测不是法律意见）。

## 首选工作流

1. **按主体查询**：直接调用 `quali_entity`，使用当前客户端已配置的传输方式。
   - `value` 放公司名、域名或 USCC；`kind` 可不填（自动识别），明确时填 `domain` / `entity_name` / `uscc`。
   - 默认 `timeout_ms=60000`；需要更完整结果可设至多 `180000`。`mode="force_refresh"` 只用于用户明确要求重查且接受更慢。
   - 只要一份可贴给用户的成品报告时用 `format="md"`；要自己筛选/转表格用默认 `format="json"`。
   - 用户指定资质范围时传 `categories`，先从工具 schema 或 `quali_institutions` 确认类别。回答中说明 `filtered_categories` 和 `skipped`。域名可能需要额外的 ICP 主办单位解析，解析失败或存在多个候选时请用户提供企业全称。
2. **只关心某一口径**：先 `quali_institutions` 取得准确的 `institution` / `channel`（不要猜 id，例如 `miit` / `icp_web`），再 `quali_query`（参数 `value, institution, channel`；`kind` 可选）。只查一类比全查快。
3. **多家公司 × 同一组口径**：`quali_batch(values=[...], targets=["miit/icp_web", ...], concurrency<=6)`；最多 50 个主体 × 8 个口径。批量不做主体自动解析，也不跑全部口径。
4. **解释覆盖或失败**：`quali_sources` 看各源/口径的 `caveats`、是否需要浏览器内核、是否快照索引；`quali_institutions` 看可用渠道与 id。

## 怎么读结果（必须遵守）

- **顶层 `ok=true` 只代表这次调用本身完成**，不代表每个口径都成功；还要看 `channels[].ok`、`error` 以及 `summary.channels_ok` / `channels_total`（批量看 `summary.ok_cells` / `empty_cells` / `error_cells` / `partial`）。
- **`ok=false` ≠ 没有资质。** 它是「没查成」（被拦截、超时、需人工过码、未接浏览器等）；先读 `error.kind` 与 `hint`。`parse_error` / `adapter_error` / `internal` 是工具或源站问题，不是无记录。
- **`records_count=0` / 空 `records`** 是「本次没命中」，不等于「没有这个证」。先看该源的覆盖范围与缓存/索引是否为空。
- **`status_basis`**：`source` = 源站字段；`expiry` = 按有效期推算；`hit` = 仅命中，**没有有效性依据**。只有 `status="valid"` 且有 `source`/`expiry` 依据（或汇总的 `valid_by_basis.verified`）才可称为「已核验有效」；`unknown` + `hit` 只能报「有记录」。
- **`related=false`** 表示无法确认归属，单列待核。`summary.total_records` 含待核记录，`summary.confirmed_records` 仅表示主体匹配，不代表证照有效。旧版本缺字段时逐条核对，不能把产品名匹配视作主体匹配。
- **`skipped`** 是按设计未查询（如需人工输入 7 位验证码的增值电信实时查询），不是「没有」。**未接入的占位口径**（如软著）也不代表没有资质。
- **`summary.conflicts`** 提示同类证号有相互矛盾的状态依据。单列待核，不计入有效或注销数量。
- **`partial` / `outcome="partial"`** 表示结果不完整。查看 `pagination`、`failed_paths` 和 `hint`，报告已取数量及已知缺口。`truncated` / `records_truncated` 也可能表示工具输出限长，不能将展示条数当作源站总数。
- 记录里的 `source_id`、`source_url`/`source`、`observed_at`、`cached`（如有）是来源与时间依据；回答时注明「观测于 …，来自 …」，不要把观测时间说成实时。

## 错误处理

| `error.kind` | 怎么办 |
| --- | --- |
| `bad_request` | 按 `hint` 修 `value` / `institution` / `channel` / `categories`；id 不确定先看 `quali_institutions`。 |
| `index_empty` | 本地没有可检索的索引。说明该项未核查，可提示用户按源运行 `qualiquery index --source 来源ID`。 |
| `not_available` | 该口径当前不可用；查 `quali_institutions` 找同口径的可用渠道，不要猜 id 重试。 |
| `captcha_required` | 不要循环重试；说明需真人在 Web 速查页完成，或改用免验证码的替代渠道（如 `miit/vatsc_batch` 发放名单）。 |
| `blocked` / `unavailable` | 源站侧问题；可换 `source` 或稍后重试一次，不要读成「没有资质」。 |
| `timeout` | 可把 `timeout_ms` 增大到上限 180000、收窄 `categories`、降低批量并发；只有限重试，避免打爆源站。 |
| `parse_error` / `adapter_error` / `internal` | 工具/源站问题；如实报告并附 `hint`，不要编造结论。 |

同一次查询最多做一次合理重试（例如源站 `blocked` 后换可用渠道或稍后重试）；`bad_request` / `not_available` 重试没有意义。`mode="force_refresh"` 会跳过缓存并增加源站压力，只在用户明确要求重查时用。

## 回答用户的结构

1. **先给一句话结论**：查到哪些类别、共多少条，或「本次未命中」。
2. 按机构/资质分组列：资质名称、证号、状态 + 状态依据、有效期（若有）、来源 URL、观测时间。不要编造缺失的证号/有效期/统一社会信用代码。
3. **单列未取到与未查询**：区分「失败/未取到（附原因）」「查过但无记录」「按设计未查询」「未接入的占位口径」；不要把这些情形合并成「没有」。
4. 如果 `related=false` 或 `conflicts` 非空，要提醒。
5. 结尾给边界声明：来自政府公开入口的观测结果，可能有延迟/改版；**不构成法律意见，查不到 ≠ 没有**。

## 边界与环境

- **只要公开数据**：不绕过登录/付费墙/实名，不接打码平台，不做数据转卖。
- **药监 NMPA、海关、专利**三个口径需要浏览器内核（Playwright/Chromium）：源码环境装 `pip install -e ".[browser]"` 才可能查到；安装包与 Docker 不内置，调用会返回「未取到/环境不支持」，如实说明，不要说没有资质。
- **增值电信实时查询**需要人工看图输入 7 位验证码；聚合默认跳过。可以改用同口径的发放名单渠道（`miit/vatsc_batch`，只含部级发证）。
- **覆盖不均**：食品生产目前仅甘肃、食品经营仅重庆；广电名录仅在京中央单位；海关/广电为快照索引，索引空时需先跑 `qualiquery index --source 来源ID`。以 `quali_sources` 返回的 `caveats` 为准。
- 本地索引默认随用户数据目录；如果 `VATSC/海关/广电` 空结果且提示没有索引，告诉用户可运行 `qualiquery index`，不要断言无记录。
- 不要展示或索要用户的验证码图片、配置密钥、凭据；不要输出内部异常堆栈当作用户结论。

## 常见问法与路由

| 用户问 | 先用 |
| --- | --- |
| 「腾讯 / baidu.com 有什么资质？」 | `quali_entity(value="腾讯" 或 "baidu.com")` |
| 「这家公司 ICP 备案了吗？」 | 只要网站备案：`quali_query(value, institution="miit", channel="icp_web")` |
| 「有哪些算法/生成式 AI 备案？」 | `quali_query` 对应网信办口径；不确定 id 先 `quali_institutions` |
| 「这个许可证号是谁的？」 | `quali_entity` / `quali_query`（按该口径支持的输入） |
| 「检查这 20 家供应商的 ICP 和食品经营许可」 | `quali_batch(values=[...], targets=["miit/icp_web","samr/food_business"])` |
| 「为什么海关/专利查不到？」 | `quali_sources` 看是否需要浏览器；再如实解释边界 |
| 「这些是有效资质吗？」 | 看 `status_basis` 与 `valid_by_basis.verified`；`hit` 不能当有效 |
