# 贡献指南

第一次贡献可以从一条错误判断入手。运行[离线样例](examples/adapter_demo.py)，试着用虚构数据重现问题。无需配置真实账号或访问外部站点。

- 只使用允许公开访问的入口。需要登录、授权或人工验证时，明确告知用户。不得绕过访问控制。
- 官方名录应记录覆盖范围、截止日与采集时间。实时入口需说明接受的输入类型、分页限制和可能的失败。
- 归属待核、状态未知、返回不完整、查询失败分别处理。命中记录本身不能证明资质有效。

## 环境

```bash
conda create -n qualiquery python=3.11 -y && conda activate qualiquery
python -m pip install -e ".[dev,mcp]"
python examples/adapter_demo.py  # 离线演示，使用虚构样本
python scripts/mcp_smoke.py     # 临时目录内验证握手与只读工具
python -m pytest -q
qualiquery serve                # http://127.0.0.1:8000
```

要使用与 CI 一致的锁定依赖，可在仓库根目录执行 `uv sync --locked --extra dev --extra mcp`，随后用 `uv run --no-sync python -m pytest -q` 运行测试。锁文件使用 PyPI 官方索引。如本机默认镜像导致锁文件校验失败，请给 `uv sync` 加上 `--default-index https://pypi.org/simple`。

前端另开终端，使用 Node.js 22 和 pnpm 9.15.4。

```bash
cd apps/web && pnpm install --frozen-lockfile && pnpm dev      # 5173，代理到 8000
```

## 加一个数据源（最常见的贡献）

先看[离线示例](examples/adapter_demo.py)和[适配器指南](docs/adapter-guide.md)。示例放在生产目录外，不会被服务发现。

1. 在 `src/qualiquery/adapters/` 下新建包，继承 `Adapter`，声明
   `id / label / categories / channel / target_kinds / requires / captcha_kind / caveats`。
2. 实现 `lookup(ctx)`，索引源额外实现 `refresh(cursor, ctx)`。所有网络请求走 `ctx.transport`，
   不要自己起 session。
3. 在 `core/institutions.py` 里把它挂到某个**口径**的 `sources` 上
   （三层模型：部门 → 查询口径 → 数据源）。
4. 在 `core/category_fields.py` 里补列定义（如果该渠道字段名与同类不同，加 `VARIANT_COLUMNS`）。
5. 写测试：`tests/test_<source>.py`，**不要联网**，用 fixture 喂响应。
   至少覆盖：正常解析、空结果、结构变更（ParseError）、单条失败降级。
6. 运行 `python scripts/capability_matrix.py docs/CAPABILITY.md`，核对能力矩阵的变化。`scripts/field_coverage.py` 会向真实站点提交查询，日常开发用脱敏样本验证。

## 验证界面

在根目录执行 `pnpm --dir apps/web build` 和 `pnpm --dir apps/web demo:build`。安装 `.[browser]` 和 Playwright Chromium 后，运行以下离线检查。已有 Chrome 时可在命令末尾加 `--channel chrome`。

```bash
python scripts/report_smoke.py --demo apps/web/dist-demo/index.html
python scripts/workbench_smoke.py
```

## 提交要求

- `pytest -q` 全绿；`apps/web` 改动需 `pnpm build` exit 0。
- 适配器解析逻辑变更要递增 `version`（会进 `Observation.adapter_version`）。
- 提交信息用 `<type>(<scope>): <subject>`，例如 `fix(vatsc): 验证码长度修正为 7 位`。
- 不要提交 `config.yml`、`data/`、`apps/web/dist/`、`apps/web/shots/`（已忽略）。

## 报告问题

请注明版本、安装方式、输入类型、口径、观测时间及错误类型。尽量使用可复现的虚构样本，敏感信息请按[安全反馈说明](SECURITY.md)处理。请勿上传完整查询记录、原始证据、代理地址、Cookie 或配置文件。
