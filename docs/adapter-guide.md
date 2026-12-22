# 适配器开发指南

> 目标：**加一个数据源，不超过 30 分钟。**
> 如果你发现自己要改 `core/`、`net/` 或前端，说明适配器契约漏了什么 —— 请开 issue，而不是就地打补丁。

---

## 1. 先判断：你的源是哪一种

| | **Indexer（索引型）** | **Lookup（查询型）** |
| --- | --- | --- |
| 数据形态 | 批次名单、公告附件、可枚举列表接口 | 一条一条精确查询 |
| 典型 | 网信办 `/api/v3/index/*`、广电年度 XLSX、省通信管理局 PDF | ICP 备案、公安备案、gsxt、NMPA |
| 入口方法 | `async def refresh(cursor) -> AsyncIterator[RawRow]` | `async def lookup(ctx) -> list[LicenseRecord]` |
| 关键要求 | 幂等、可续跑、有水位线 | 超时短、失败可分类 |
| 频率 | 允许慢（≤1 req/s），全量一次跑几十分钟无所谓 | 单次 ≤ 30s |
| 优先级 | **优先做** —— 通常没有验证码 | 有验证码，放在后面 |

一个源可以**同时**实现两者（例如增值电信：批次名单做索引，单条核验走查询）。这时写两个方法，共用同一个 `id`。

---

## 2. 目录与骨架

```
src/qualiquery/adapters/my_source/
├─ __init__.py        # 适配器类（必须）
├─ parse.py           # 解析逻辑（建议拆出来，便于测试）
└─ fixture/           # 该源的真实响应样本（脱敏）
```

```python
# src/qualiquery/adapters/my_source/__init__.py
from qualiquery.adapters.base import (
    Adapter, Capability, Category, LicenseRecord, LicenseStatus, TargetKind,
)

class MySourceAdapter(Adapter):
    id = "my_source"                 # 全局唯一，snake_case
    label = "示例省药监局 · 医疗器械经营备案"
    categories = (Category.MEDICAL_DEVICE_OPS,)
    target_kinds = (TargetKind.ENTITY_NAME, TargetKind.USCC)
    requires = {Capability.HTTP}     # 需要浏览器才写 Capability.BROWSER
    coverage = "by_province:示例省"   # 全国 / 分省 / 分行业
    ttl_days = 30
    caveats = ["仅覆盖本省发证主体", "经营备案无有效期"]

    base = "https://example.gov.cn"

    async def lookup(self, ctx) -> list[LicenseRecord]:
        rows = await ctx.http.get_json(
            f"{self.base}/api/query",
            params={"kw": ctx.target.value},
            referer=f"{self.base}/",
        )
        return [self._to_record(r, ctx) for r in rows.get("data", [])]

    def _to_record(self, row: dict, ctx) -> LicenseRecord:
        return LicenseRecord(
            entity_key=ctx.entity_key,
            category=Category.MEDICAL_DEVICE_OPS,
            license_no_raw=row.get("certNo", ""),
            scope=row.get("scope"),
            status=self._status(row),
            authority=row.get("authority"),
            source_id=self.id,
            observed_at=ctx.now,
        )

    def _status(self, row: dict) -> LicenseStatus:
        if row.get("cancelDate"):
            return LicenseStatus.REVOKED
        return LicenseStatus.VALID if row.get("state") == "1" else LicenseStatus.UNKNOWN
```

注册：`src/qualiquery/adapters/registry.py` 会自动发现 `adapters/*/__init__.py` 里的 `Adapter` 子类，**不需要手写 import**。

---

## 3. `ctx` 里有什么

适配器**永远不要自己造 HTTP 客户端、自己写文件、自己打日志到 stdout**。需要的能力都从 `ctx` 拿：

| 成员 | 说明 |
| --- | --- |
| `ctx.target` | `Target(kind, value, normalized)` —— 已归一化 |
| `ctx.entity_key` | `uscc` 优先，退化到 `name_hash`；**不要自己再算** |
| `ctx.http` | 已注入指纹伪装与限速的客户端。`get_json / post_form / get_bytes` 会**自动落证据** |
| `ctx.solver` | 需要过验证码时调 `await ctx.solver.solve(challenge)`，不要内联求解逻辑 |
| `ctx.now` | 统一时间源（测试可注入假时钟） |
| `ctx.log` | 结构化 logger（带 `source_id`） |
| `ctx.limits` | 本源的并发与间隔配置 |

**证据落库是横切能力**：只要走 `ctx.http`，原始响应、sha256、HTTP 状态、耗时都会自动进 `Observation`。适配器**不负责**存文件。

---

## 4. 字段填充规则（容易被忽略，但决定矩阵准不准）

1. **编号双写**：`license_no_raw` 必填，`license_no_normalized` 由统一工具生成，**不要在适配器里自己归一化**。
   已知三套文法，`core/normalize.py` 已覆盖：
   - `粤网文〔2024〕3363-236号` —— 全角六角括号
   - `B1.B2-20235799` / `合字 B2-20240057` —— 点号 / 中文前缀 + 空格
   - `Guangdong-RongYaoDouBaoShouJiZhiNengTi-202609180293` —— 拼音驼峰 + 日期
2. **有效期允许为 `None`**，不要用 `now()` 或 "长期" 填充。缺失就缺失，前端会显示"未公示"。
3. **"无记录" 要显式表达**：返回 `[]` 且 `ctx.http` 记到 200，系统判定为**负证据**；抛出 `SourceUnavailable` 表示"没查到"（不给结论）。这两者语义完全不同，别混。
4. **不要猜主体**：企业名匹配只用于候选排序，命中后必须回填 `uscc`。`深圳市腾讯计算机系统有限公司` 与 `腾讯科技（深圳）有限公司` 是两个不同主体。
5. **发证机关可能真的为空**（网文证详情页就有这种情况），填 `None`，不要从 URL 或标题里推断。

---

## 5. 契约测试（必须写，否则不要提交）

fixture 是**脱敏后的真实响应**，测试**不联网**：

```python
# tests/adapters/test_my_source.py
import json, pathlib, pytest
from qualiquery.adapters.my_source import MySourceAdapter
from qualiquery.core.models import LicenseStatus

FIXTURE = pathlib.Path(__file__).parent.parent / "fixtures" / "my_source"

@pytest.mark.asyncio
async def test_parse_hit(ctx_factory):
    html = (FIXTURE / "hit.json").read_text("utf-8")
    ctx = ctx_factory(target_value="示例医疗科技有限公司", fixture=html)
    records = await MySourceAdapter().lookup(ctx)

    assert len(records) == 1
    r = records[0]
    assert r.license_no_raw == "川食药监械经营备20240001号"
    assert r.status is LicenseStatus.VALID
    assert r.expires_at is None            # 经营备案无有效期
    assert r.source_id == "my_source"

@pytest.mark.asyncio
async def test_parse_miss_is_negative_evidence(ctx_factory):
    ctx = ctx_factory(target_value="不存在的公司", fixture='{"data": []}')
    assert await MySourceAdapter().lookup(ctx) == []
```

**至少 3 个 fixture**：`hit`（正常命中）、`miss`（200 但无记录）、`weird`（字段缺失 / 编码异常 / 改版后的新结构）。第三个是防 R1 风险的关键，别省。

---

## 6. 已知坑清单（提 PR 前对一遍）

- [ ] 响应头声明 `utf-8` 但正文有 GBK 残留 —— 用 `ctx.http` 的编码探测，不要 `resp.text` 一把梭
- [ ] 分页在后端还是前端？前者能直接翻，后者要模拟点击
- [ ] 省份/年度参数：查错站会**静默返回空结果**，不是报错
- [ ] 裸 IP + 非标端口（食品生产许可那批省级直链）：无域名可用，`verify=False` + 单独的 host 限速桶
- [ ] 时间戳/签名的时区偏差会导致 500，用 `ctx.now` 而不是 `datetime.now()`
- [ ] `captchaVerification` / `token` 有时效，重放必失败；走 `ctx.solver` 的会话复用它会处理
- [ ] 空结果 ≠ 未备案（公告有发布时差），`caveats` 里写清楚

---

## 7. 提交前 checklist

- [ ] 只访问**公开查询入口**，不需要登录/实名/付费
- [ ] 没有内联验证码求解、没有接第三方打码平台
- [ ] 3 个 fixture + 3 个测试全绿
- [ ] `caveats` 写清了覆盖范围与已知缺陷（这会**直接显示给用户**，不是给人看的注释）
- [ ] `ttl_days` 选得合理（参照 `docs/DESIGN.md` §4.3 的 TTL 表）
- [ ] `adapter_version` 递增（解析逻辑变了就必须递增，否则无法定位线上 `parse_error`）

---

## 8. 一个源上线后

`/sources` 面板会显示它的健康度、最近成功率、验证码通过率。**如果它连续 `parse_error`，大概率是站点改版** —— 这就是 R1 风险，处理流程：

```
parse_error 突增 → 抓一份新响应 → 更新 fixture(weird) → 改 parse.py → adapter_version += 1 → 补测试
```

不要为了让测试变绿而放宽断言。测试变红是在救你。
