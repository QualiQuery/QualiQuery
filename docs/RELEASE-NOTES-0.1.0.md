# QualiQuery 0.1.0

> 输入一家企业的名字或域名，输出一张带时间戳和证据链的资质矩阵。

国内企业的资质证照散落在十个以上互不相通的政府系统里，每家一套域名、一套表单、一套验证码，还经常按省分割。
QualiQuery 不生产数据，只把这些公开数据变得**能查、能比、能留档**。

**9 个部门 / 21 个查询口径（20 个可用）/ 22 个数据源（21 个可用）/ 12 个适配器**。

---

## 三种装法

| 你 | 选 | 产物 |
| --- | --- | --- |
| 只想用 | **Windows 安装包** | `QualiQuery_0.1.0_x64-setup.exe`（25.5 MB，见下方 Assets） |
| 跑在服务器 | **Docker** | `docker compose up -d` → `http://127.0.0.1:8000` |
| 想改代码 | **源码** | `pip install -e . && qualiquery serve` |

安装包校验：

```
SHA256  5897FD65E88AEB137E1BE71B89CB1BCBCAFC7759FF5BD21F0D9047E73DC5E375
```

```powershell
Get-FileHash .\QualiQuery_0.1.0_x64-setup.exe -Algorithm SHA256
```

## 这个版本能做什么

**一键全查**：给公司名 / 域名 / 统一社会信用代码，自动判断类型；域名会先经工信部 ICP 备案反推主办单位，
再拿这个主体去打其余口径。结果按机构分组，失败的口径单独列出并说明原因（被拦截 / 需人工 / 无记录）。

覆盖范围：

| 部门 | 口径 |
| --- | --- |
| 工信部 | ICP 备案（网站 / APP / 小程序 / 快应用）、违法违规、增值电信许可、许可发放名单 |
| 网信办 | 算法备案、深度合成、生成式 AI、区块链 |
| 公安 | 联网备案 |
| 市场监管 | 食品生产许可、食品经营许可 |
| 药监局 | 医疗器械经营备案 / 许可 |
| 海关 | 企业信用等级、报关单位备案 |
| 文旅部 | 网络文化经营许可 |
| 广电总局 | 节目制作经营许可 |
| 知识产权 | 专利公布公告 |

**证据链**：每条记录带来源 URL、抓取时间与状态依据（`source` 源站字段 / `expiry` 有效期推算 /
`hit` 仅命中）。一键全查会为每个有记录的口径落一条 `Observation`（原始响应 gzip + sha256），
报告可导出 Markdown、可打印 / 另存 PDF。

**MCP**：自带 server，Claude Desktop / Cursor / Cline 直接接。

```json
{ "mcpServers": { "qualiquery": { "command": "qualiquery", "args": ["mcp"] } } }
```

5 个工具：`quali_entity`（推荐）、`quali_query`、`quali_batch`、`quali_institutions`、`quali_sources`；
全部带 `readOnlyHint`。详见 `docs/MCP.md`。

## 这个版本**不**做什么

- **不绕过付费墙、不破解验证码、不做鉴权绕过。** 缺口滑块是自己写的算法；需要人看图的口径
  （增值电信 7 位码）默认跳过并明确告知。
- **三个口径需要浏览器内核**：药监局、海关、专利。它们要的是站点 JS 现算的签名（瑞数动态防护），
  不是验证码——逆它等于对抗风控，我们评估后没做，细节见 [`docs/research/ruishu-signature.md`](docs/research/ruishu-signature.md)。
  **安装包与 Docker 镜像都不内置浏览器内核**，这三个口径会降级为「未取到」并说明原因；
  源码安装 `pip install -e ".[browser]"` 后可用。
- **软著查询未接入**：中国版权保护中心公告站整站维护中，登录版要「登记号 + 关键词」双填并挂腾讯防水墙。
- **查不到 ≠ 没有资质。** 名单类数据源覆盖范围写在 `quali_sources` 的 `caveats` 里，
  报告里也会随结论一起带出（例如发放名单只含部级发证）。

## 已知边界

- 主体聚合按「统一社会信用代码优先，否则名称哈希」。名称哈希只保证「同一种写法聚合到一起」，
  **不保证同一家企业**——同名公司可能被拆成两个主体。
- ICP 备案与药监列表**本身不返回有效期**，所以这些记录的 `status_basis` 是 `hit`、`status` 是 `unknown`。
  这是如实反映，不是缺陷。
- 源站随时可能改版。发布后若某个口径大面积查不到，优先怀疑源站，其次才是本项目。

## 验收情况

| 项 | 结果 |
| --- | --- |
| 测试 | 339 passed（`pytest -q`） |
| 覆盖率 | 67.9%（`--cov-fail-under=60` 已进 CI） |
| Lint | `ruff check src tests` 全绿 |
| 能力矩阵 | 由代码生成，CI 校验与 `docs/CAPABILITY.md` 一致 |
| 打包后 sidecar | `/api/entity` 200、`valid_by_basis` / `status_basis` / `conflicts` / `history` 全部就位 |

**没验的部分**：安装包还没在干净 Windows 虚拟机上走过「安装 → 升级 → 卸载」，
清单在 [`docs/INSTALL-CHECKLIST.md`](docs/INSTALL-CHECKLIST.md)，欢迎有干净机器的同学帮忙跑一遍。

## 许可

MIT。数据来自各政府平台的公开查询入口，版权与解释权归原平台所有。
**仅供个人学习与技术交流**，请勿用于商业转售。
