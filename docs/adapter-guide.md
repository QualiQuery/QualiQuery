# 适配器开发指南

## 先跑一个离线示例

在仓库根目录打开 Python 3.11 或 3.12 的虚拟环境，执行以下命令。

```bash
python -m pip install -e ".[dev,mcp]"
python examples/adapter_demo.py
python -m pytest -q tests/test_adapter_demo.py
```

[示例适配器](../examples/adapter_demo.py)使用虚构的医疗器械名录和模拟传输层，不访问外部网站。运行后可看到两条不同依据的记录。

```text
DEMO-001 valid source
DEMO-002 unknown hit
```

第一条样本明确标注有效。第二条只有证号，没有判断有效性的依据。[测试](../tests/test_adapter_demo.py)还覆盖查询词归一化、空列表、字段改版、缺失证号与 HTTP 错误。CI 在每次提交和拉取请求中执行同一个示例。

## 选择查询方式

| 方式 | 适用场景 | 接口 |
| --- | --- | --- |
| `Channel.LOOKUP` | 按名称、域名或编号查询一条或多条记录 | 实现 `async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]` |
| `Channel.INDEX` | 公开批次名录、年度附件等可增量更新的快照 | `lookup` 查询本地索引，另实现 `async def refresh(self, cursor, ctx)`，逐条 `yield LicenseDraft(...)` |

同一口径可有多个数据源。实时入口与快照若覆盖范围、刷新方式或证据不同，应使用独立的来源 ID，在机构配置里关联到相同口径。

## 从示例接入真实来源

1. 在 `src/qualiquery/adapters/<source_id>/__init__.py` 创建包。复制示例的 `DemoAdapter` 和所需导入，替换类名、唯一的 `id`、展示名 `label`、地址与解析逻辑。将模拟传输层和虚构数据留在测试中。
2. 对照[基类](../src/qualiquery/adapters/base.py)声明 `categories`、`target_kinds`、`channel`、`requires`、`captcha_kind` 和 `ttl_days`。从 [core.categories](../src/qualiquery/core/categories.py) 导入 `Category`，从 [core.normalize](../src/qualiquery/core/normalize.py) 导入 `TargetKind`。在 `caveats` 写明省份、时间范围、快照更新方式或需人工处理的条件。
3. [注册器](../src/qualiquery/adapters/registry.py)自动发现子包中的适配器类。将来源 ID 加入 [core/institutions.py](../src/qualiquery/core/institutions.py) 的对应口径，并在 [core/category_fields.py](../src/qualiquery/core/category_fields.py) 对齐列定义。如果同类来源的列名不同，检查 `VARIANT_COLUMNS`。
4. 在 `tests/test_<source_id>.py` 加入脱敏响应样本，覆盖命中、无记录、结构变化与查询失败。改动解析逻辑时递增适配器的 `version`，便于追踪历史观测。
5. 执行下方检查并审阅能力矩阵的变更。如果声明了新的覆盖范围，在 PR 中附上可核实的公开来源和限制。

## 注入的上下文

| 字段 | 用法 |
| --- | --- |
| `ctx.query_value` | 发往源站的归一化查询词。原始输入保存在 `ctx.value` |
| `ctx.target`、`ctx.entity_key` | 识别到的输入类型和主体键 |
| `ctx.transport` | 编排层提供的传输对象，调用 `await ctx.transport.get(url, params=...)` 等方法，返回 `HttpResult` |
| `ctx.now` | 本次观测时间，测试中可指定固定时间 |
| `ctx.params`、`ctx.job_id` | 渠道参数和可选的作业标识 |
| `ctx.log(...)` | 适配器日志。避免写入敏感内容或直接输出到 stdout |

## 解析与状态

- 保留来源中的原始证号 `license_no_raw`，由 `license_no_normalized` 属性统一归一化。缺失的有效期或发证机关保留 `None`。
- 源站明确给出状态时，填入对应的 `status` 并显式声明 `status_basis="source"`。只有到期日时保留日期，由统一逻辑推算。没有状态依据就保持 `status=None` 和 `status_basis="hit"`。
- 仅在请求成功、响应结构符合预期且明确返回空结果时返回 `[]`。这表示本次未命中。空索引、缺少依赖、上游错误等无法完成查询的情形应给出明确原因，例如抛出 `SourceUnavailable`。字段消失或结构改变时抛出 `ParseError`。
- 区分同名、近似名和不同主体。保留源站返回的名称和统一社会信用代码供匹配，避免人为补全。不要推测源站未公示的值。
- 只使用公开查询入口，遵守访问限制。遇到登录、实名、付费或需人工验证的环节时，明确说明限制。

## 提交前检查

```bash
python -m pytest -q
python -m ruff check src tests examples scripts/mcp_smoke.py
python scripts/capability_matrix.py docs/CAPABILITY.md
python scripts/field_coverage.py
```

如果后续出现连续的 `parse_error`，先核对源站结构和覆盖范围，再补充脱敏样本与回归测试，更新解析逻辑和适配器版本。
