# 贡献指南

先看两件事，能省很多来回：

1. **不要新增"破解鉴权"的代码**。本项目的边界是「只走公开查询入口」：
   能程序化的是拼图/滑块这类**无鉴权语义**的人机校验；过不去的验证码一律标 `MANUAL_ONCE`，
   不逆签名、不绕登录、不使用付费打码服务（除非用户自己配置）。
2. **能实时就别爬**。新数据源的优先级见 [docs/DESIGN.md](docs/DESIGN.md) §19：
   免验证码实时接口 → 可程序化的验证码 → 分页枚举 → 批次索引 → 最后才是人工。

## 环境

```bash
conda create -n qualiquery python=3.11 -y && conda activate qualiquery
pip install -e ".[dev]"
pytest -q                       # 基线应全绿
qualiquery serve                # http://127.0.0.1:8000
```

前端：

```bash
cd apps/web && pnpm install && pnpm dev      # 5173，代理到 8000
```

## 加一个数据源（最常见的贡献）

1. 在 `src/qualiquery/adapters/` 下新建包，继承 `Adapter`，声明
   `id / label / categories / channel / target_kinds / requires / captcha_kind / caveats`。
2. 实现 `lookup(ctx)` 或 `refresh(cursor, ctx)`；所有网络请求走 `ctx.transport`，
   不要自己起 session。
3. 在 `core/institutions.py` 里把它挂到某个**口径**的 `sources` 上
   （三层模型：部门 → 查询口径 → 数据源）。
4. 在 `core/category_fields.py` 里补列定义（如果该渠道字段名与同类不同，加 `VARIANT_COLUMNS`）。
5. 写测试：`tests/test_<source>.py`，**不要联网**，用 fixture 喂响应。
   至少覆盖：正常解析、空结果、结构变更（ParseError）、单条失败降级。
6. 跑 `python scripts/capability_matrix.py` 与 `python scripts/field_coverage.py`，
   确认矩阵与列解析率没退化。

## 提交要求

- `pytest -q` 全绿；`apps/web` 改动需 `pnpm build` exit 0。
- 适配器解析逻辑变更要递增 `version`（会进 `Observation.adapter_version`）。
- 提交信息用 `<type>(<scope>): <subject>`，例如 `fix(vatsc): 验证码长度修正为 7 位`。
- 不要提交 `config.yml`、`data/`、`apps/web/dist/`、`apps/web/shots/`（已忽略）。

## 报告问题

请附：请求参数、返回的 `error.kind`、`/api/sources` 里该源的 health、以及抓取时间。
源站改版导致的问题最好附一段脱敏后的响应片段。
