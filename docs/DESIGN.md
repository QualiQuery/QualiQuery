# QualiQuery 设计文档

> 状态：**v0.1.4 已实现**（9 部门 / 21 个口径 / 22 个渠道行，20/21 口径可用；12 个适配器；437 passed）
> 最后更新：2026-12-23
> 适用读者：本人（后续开发）、适配器贡献者、想复用本层设计的同类项目

---

## 0. 决策记录（ADR-lite）

| # | 决策 | 结论 | 依据 | 可逆性 |
| --- | --- | --- | --- | --- |
| D1 | 前端框架 | **Vue 3 + Vite + TypeScript + NaiveUI + Pinia** | 核心视图是多源对比表格、证照详情描述列表、状态标签，NaiveUI 的 `n-data-table` / `n-descriptions` / `n-tag` 直接对上；中文文档完整 | 中（后端 API 不变即可换） |
| D2 | 交付形态 | **Web-first**：单个 uvicorn 进程同时托管 API 与前端静态产物 | 一条 `docker run` 即可用；贡献者不必装 Rust；长任务 + 定时监测本身就是服务端形态 | 高（壳是外层） |
| D3 | 桌面壳 | **已实现**：Tauri 壳 + PyInstaller 打的 sidecar（v0.1.4 安装包 31.51 MiB，含自动更新）；不内嵌浏览器内核 | 早期担心 PyInstaller 带 Playwright/onnxruntime 会爆炸；实际移除 numpy、按需排除后 sidecar 约 30.7 MB（0.1.4 内嵌 MCP 后），见 `docs/PACKAGING.md` | 高 |
| D4 | 依赖重量 | **轻量优先**：核心依赖只到 `curl_cffi` + `numpy` + `Pillow`；Playwright 为 **optional extra** | 参考项目 ICP_Query 全程无 Playwright，纯 aiohttp + 图像算法就解开了缺口滑块。浏览器只在 JS 挑战/行为验证时按需加载 | 高 |
| D5 | 存储 | **SQLite + SQLAlchemy 2.0 (async, aiosqlite)**，单文件库；预留 PostgreSQL DSN | 个人使用无需外部服务；单文件便于备份与取证归档 | 中 |
| D6 | 任务队列 | **DB 表即队列 + 进程内 asyncio worker pool**，不引 Redis/Celery | 与 D5 一致；项目量级（单人、几十任务）远达不到 Celery 的门槛 | 中 |
| D7 | 反爬策略 | **全自动**：每站逆向 + 程序化求解验证码 + 代理/IPv6 池；但 **求解器可插拔**，保留人工兜底开关 | 用户明确选"全自动硬刚"，并要求可复用 ICP_Query 的求解思路 | 高（solver 注册表） |
| D8 | 获取范式 | **Index-first**：批次名单与公开枚举接口建本地索引，实时接口只用于单条核验 | 侦察发现网信办 v3 五类约 1.6 万条**无验证码可全量枚举**，广电有年度 XLSX 名录；而实时查询恰恰是验证码最重的地方。把主数据放索引层，等于绕开了大部分验证码 | 高 |
| D9 | 许可证 | MIT | 对传播与贡献最友好；合规靠边界约束而非许可证 | 高 |
| D10 | 运行环境 | 新建 conda 环境 **`qualiquery`（Python 3.11）**，与参考项目环境隔离；前端 Node 22 + pnpm 11 | 本机 `icp` 环境（3.11.15）其实已含 fastapi/uvicorn/httpx/aiohttp/numpy/pillow/ujson/cachetools，能直接跑参考项目；但本项目要另加 `curl_cffi` + SQLAlchemy + Playwright + 可选 OCR，混进去会污染参考实现，且让"用旧版对比调试"变得不可能。`browseruse` 环境有 Playwright 1.52 但 `ms-playwright` 下**没有浏览器二进制** | 高 |

---

## 1. 问题定义

### 1.1 要解决的问题

三类摩擦，按出现顺序：

| 摩擦 | 具体表现 | 本项目的对策 |
| --- | --- | --- |
| **入口分散** | 十余个政务系统、域名各异、常按省分割、跨省企业要反复切换 | 统一 `target` 抽象 + 自动路由到相关源 |
| **反爬前置** | 在拿到表单之前先遇到 `521`（创宇盾）或 `437`（自研 WAF） | 传输层指纹伪装 + Cookie 桥 |
| **验证码反人类** | 缺口滑块、九宫格点选、图片字符、极验行为轨迹，四类形态并存 | 求解器分层 + 注册表 + 会话复用降低触发 |
| **结果不可用** | 只有 HTML，无结构、无对比、无留痕 | 领域模型 + 证据层 + 矩阵视图 |

### 1.2 非目标（明确不做）

- ❌ 绕过实名认证、付费墙、登录授权才能看到的数据；
- ❌ 不提供批量导出「数据产品」，不做数据转售的中间件；
- ❌ 不替代官方核验，不作为法律/商业决策的唯一依据（每条记录必须标观测时间与非官方声明）；
- ❌ 不做多租户 SaaS、不做计费；
- ❌ Phase 1-2 不做 App 端。

### 1.3 目标用户与使用场景

- **主场景**：本人查合作方/客户的资质真伪（谈单前 2 分钟查清）；
- **次场景**：自己公司年检前核一遍"该办的证有没有、有没有到期"；
- **三场景**：给 MCP 客户端（Claude/Cursor）当工具用，问"这家公司有增值电信许可证吗"。

---

## 2. 领域模型

四个核心对象，关系是：`Entity` 1—N `LicenseRecord`，`LicenseRecord` N—1 `Observation`，`Job` 产出 `Observation`。

```python
class Entity:                 # 查询主体（企业）
    uscc: str | None          # 统一社会信用代码（首选 join key）
    name: str                 # 规范化名称
    aliases: list[str]        # 曾用名/简称/全称变体
    region: str | None

class LicenseRecord:          # 一条资质记录 = 矩阵的一个格子
    entity_key: str           # uscc 优先，退化到 name_hash
    category: Category        # 见下
    license_no: str           # 证照编号（格式极不统一，保留原文 + 抽取 attempt）
    scope: str | None         # 业务范围/覆盖项
    status: LicenseStatus     # valid / expired / revoked / unknown
    issued_at / expires_at    # 可能缺失，缺失则为 None 而非猜测
    authority: str | None     # 发证机关
    source_id: str            # 哪个适配器
    observation_id: str       # 指向证据
    confidence: float         # 见 2.2

class Observation:            # 一次取数的完整证据
    id, source_id, adapter_version, solver_version
    observed_at: datetime
    request_digest: str       # 请求参数摘要（不含敏感 cookie）
    response_ref: str         # 原始响应（gzip）文件路径
    response_sha256: str
    http_status: int
    summary: dict             # 解析后的结构化摘要，便于 diff

class Job:                    # 一次查询作业
    id, target, sources, mode
    state: queued/running/partial/done/failed
    created_at / finished_at
    stats: {per_source: {ok, fail, cached, captcha_attempts}}
```

### 2.1 资质类别（`Category` 枚举）

```
icp_beian             ICP 备案（网站/APP/小程序/快应用）
mps_beian             公安联网备案
vatsc                 增值电信业务经营许可证
algorithm             互联网信息服务算法备案
deep_synthesis        深度合成服务算法备案
genai                 生成式人工智能服务备案
blockchain            区块链信息服务备案
culture_operation     网络文化经营许可证
radio_tv_production   广播电视节目制作经营许可证
medical_device_ops    医疗器械经营备案/经营许可
food_production       食品生产许可
food_business         食品经营许可
customs_declaration   海关报关单位备案/注册登记
customs_credit        海关企业信用等级
enterprise_credit     企业基础信用/登记信息
```

一条记录可对应多个 `category`（例如增值电信许可证同时覆盖多个业务种类），矩阵视图按 `category` 展开。

### 2.2 置信度规则（不做玄学打分）

`confidence` 只由**证据强度**决定，规则固定、可解释：

| 情形 | confidence |
| --- | --- |
| 官方源直接命中 + 编号 + 有效期齐全 | 0.95 |
| 官方源命中但有效期/编号缺失 | 0.80 |
| 官方源返回"无记录"，且该源对该类别是完备的 | 0.90（负证据也算证据） |
| 官方源返回"无记录"，但该源已知不完备（如只覆盖本省） | 0.40 |
| 命中来自聚合站/二手源 | ≤ 0.60 |

**关键原则**：宁可返回 `unknown`，也不要靠字符串相似度猜。企业名近似匹配（"XX科技" vs "XX科技有限公司"）只用于**排序候选**，不用于断言命中。

### 2.3 域名归一化（用户粘进来的是整条 URL）

用户不会规规矩矩填 `qq.com`，他会粘 `https://www.qq.com/`、`http://m.baidu.com:8080/x/`、甚至带中文句号的 `qq.com。`。
所以域名在进任何适配器之前必须被剥干净：

| 归一化动作 | 例子 |
| --- | --- |
| 去协议头 / userinfo / 端口 / 路径 / 查询串 / 锚点 | `http://user:pw@a.b.example.org:8080/x` → `a.b.example.org` |
| 去尾部点、中文句号、首尾引号、空白 | `"baidu.com。"` → `baidu.com` |
| 去无意义前缀（`www` / `www1` / `m` / `wap` / `mobile`） | `www1.baidu.com.` → `baidu.com` |
| **剥二级域名到主域（eTLD+1）** | `v.qq.com` → `qq.com`；`sports.sina.com.cn` → `sina.com.cn` |

两级输出：`Target.normalized`（主域，用于**检索与聚合**）与 `Target.host`（剥剩的主机名，用于**降级重试**）。
`entity_key` 取主域，因此 `v.qq.com` / `qq.com` / `www.qq.com` 会聚合到同一个主体，不会把同一家公司的备案拆成三条。

多段后缀只内置了中文场景 + 常见项（`com.cn` / `gov.cn` / `co.uk` / `com.au` …），**没有引入全量 PSL**：
不在表里的后缀按 eTLD+1 普通规则处理，漏判的后果是"剥少一层"，而不是"剥多一层"——后者会把 `example.co.xx` 切成 `co.xx`，危害大得多。

**一条铁律：发给源站的检索词必须是归一化值**（`ctx.query_value`），不是用户原样输入。
这条是在实际 bug 上补的：把 `https://www.qq.com/` 原样发给工信部接口，上游会当成"一个叫这个名字的网站"去找，
结果 0 条，而用户看到的是"官方数据源查不到"——错在我们，不在上游（见 §4.3 的负结果缓存教训）。

---

## 3. 数据源能力模型

每个源用声明式描述，路由器据此决策：

```python
@dataclass(frozen=True)
class SourceDescriptor:
    id: str
    label: str
    categories: tuple[Category, ...]
    coverage: Coverage            # national / by_province / by_authority
    requires: frozenset[Capability]   # HTTP / BROWSER / MANUAL_ONCE
    target_kinds: frozenset[TargetKind]  # entity_name / uscc / domain / app_name / license_no
    captcha: CaptchaKind | None   # none / slider_gap / click_word / img_char / geetest
    ttl_days: int
    caveats: list[str]            # 已知坑，直接展示给用户（如"仅覆盖本省"）
```

`Capability` 决定调用链：

- `HTTP` → 直接用 `curl_cffi.AsyncSession(impersonate="chrome")`；
- `BROWSER` → 才加载 Playwright（optional extra）；
- `MANUAL_ONCE` → 首次需人工过码，之后靠会话复用。

### 3.2 双通道：Indexer 与 Lookup（据侦察证据，D8）

侦察（`docs/research/sources-recon.md`）得出一个会改变整体架构的事实：

> 这些平台上**"公告附件 / 批次名单 / 枚举接口"普遍比实时查询接口更完整、字段更干净、防护更松**。
> 网信办 `GET /api/v3/index/{alg-ngs|alg-gs|bc|llm|llmr}` 实测无 cookie、无 token、**无验证码**，五类合计 ~1.6 万条全量可枚举；广电 `weihu.nrta.gov.cn` 有年度 XLSX 持证名录（396 KB，实测直下）。

因此适配器分两种形态，**职责不混**：

| 通道 | 接口 | 特点 | 典型源 |
| --- | --- | --- | --- |
| **Indexer** | `async def refresh(self, cursor) -> AsyncIterator[RawRow]` | 全量/增量拉取，写本地索引表；有水位线（`last_cursor`）、幂等、可重跑；**允许慢（≤1 req/s）** | 网信办 v3 五类、广电 XLSX、省通信管理局名单 PDF、批次公告 |
| **Lookup** | `async def lookup(self, ctx) -> list[LicenseRecord]` | 单条精确查询，实时性优先；**必须能优雅失败** | ICP 备案、公安备案、gsxt、NMPA、海关 |

查询时的决策顺序（`mode=cache_then_refresh`）：

```
本地索引命中 → 直接出结果（0 外网请求）
   ↓ 未命中 或 超出 TTL
Lookup 通道实时查（可能要过验证码）
   ↓ Lookup 也失败
返回「索引无记录 + 实时查询受限」，明确区分"确实没有"和"没查到"
```

这个顺序有三个直接收益：**① 四类网信办备案完全不碰验证码；② 高频查询打在本地；③ "没有这个证"这件事有索引可证，而不是靠一次失败的请求**。

### 3.3 源分级（按侦察实测，非推测）

| 档 | 卡点性质 | 源 | 工程代价 |
| --- | --- | --- | --- |
| **0 直采** | 无验证码 | 网信办 v3 五类、广电 XLSX 名录、文旅 `gs.ccm.mct.gov.cn/lic/{id}` | 极低（限速即可） |
| **1 图像题** | AJ-Captcha（拼图 / 点选），无行为模型 | 公安 `beian.mps.gov.cn`、网信办 v2 精确检索 | 中（模板匹配 + 频控） |
| **2 硬墙** | 行为验证 / WAF / 动态 JS | gsxt 全家、`beian.miit.gov.cn`、NMPA、`credit.customs.gov.cn`、`dxzhgl` | 高（必须真浏览器 + 会话复用） |

分档的作用不是分类学，而是**排期依据**：0 档先落地换来"这项目真能查东西"的体感，1 档证明求解层有效，2 档才是硬仗。

---

## 4. 编排层

### 4.1 查询流程

```
POST /api/query
  → 归一化 target（域名？公司名？USCC？APP 名？）
  → 路由：按 target_kinds × categories 选出候选源
  → 缓存判定：命中未过期 → 直接返回 cached 结果（标记 cached=true）
  → 未命中 → 入 Job，按源并发调度
  → 每源：限速 → 传输 → 验证码（如需）→ 解析 → 落 Observation + LicenseRecord
  → SSE 推送 per_source 进度
```

### 4.2 并发与限速

参考 ICP_Query 的 `detail_concurrency: 5`，但本项目必须**按域名分桶**，否则一个慢站会拖死整批：

```python
GLOBAL_CONCURRENCY = 6          # 全局信号量
PER_HOST_CONCURRENCY = {"default": 1, "hlwicpfwc.miit.gov.cn": 1, "gsxt.gov.cn": 1}
PER_HOST_MIN_INTERVAL = {"default": (0.25, 0.6)}  # 带抖动的令牌桶（速查档）
```

- 抖动区间**每次请求重新采样**，避免固定节拍被行为分析识别；
- **这是被实测修正过的值**：一次 ICP 速查要连打 4–5 个请求（auth / 取图 / 校验 / 查询 / 可选详情），
  最初把间隔设成 `(1.5, 4.0)`，光限速就吃掉 8–15 秒，一次单查要 9.5 秒才出结果。
  收到亚秒级后冷启动降到 **3.0 秒**。限速的职责是**保护源站别被批量压**，不是惩罚单次查询；
  批量与索引通道另走慢档（≥1 req/s），不要共用一个档位；
- 单源失败（超时/封禁/解析异常）**不阻断**整体作业，`Job.state` 转 `partial`，SSE 明确告知哪个源失败及原因分类（`blocked` / `captcha_failed` / `timeout` / `parse_error`）；
- 同一域名连续触发 `blocked` → 该源进入冷却（指数退避，上限 1 小时）。

### 4.3 缓存策略（本项目的降本核心）

资质以年为单位变化，因此**缓存优先**不是妥协，是正解：

| 类别 | TTL | 理由 |
| --- | --- | --- |
| `icp_beian` | 30 天 | 变更低频，新增/注销为主要变动 |
| `mps_beian` | 30 天 | 同上 |
| `vatsc` | 30 天 | 有效期 5 年 |
| `algorithm` / `deep_synthesis` / `genai` / `blockchain` | 15 天 | 网信办成批公告，节奏较快 |
| `culture_operation` | 30 天 | 有效期 3 年 |
| `radio_tv_production` | 90 天 | 变更极低频 |
| `medical_device_ops` / `food_*` | 30 天 | — |
| `customs_*` | 30 天 | 信用等级变动需另行监测 |
| `enterprise_credit` | 7 天 | 登记变更、股东变更较频繁 |

`mode` 三档：`cache_only` / `cache_then_refresh`（默认）/ `force_refresh`。前端把 `cached` 与 `observed_at` 显著展示，避免用户把旧数据当实时数据。

**实现**：`query_cache` 表，`key = sha256(source_id | 归一化输入 | 参数摘要)`，TTL 用适配器自己声明的 `ttl_days`。

一个容易踩的坑：作业通道与速查通道的 `params` 形态不同（前者常为空，后者带 `icp_type/pageNum/pageSize`），
直接拼键会导致**两条通道各写一份缓存、永远互相 miss**（实测确实发生了：速查查过之后，`mode=cache_only` 的作业仍报 `cache_miss`）。
解法是让适配器声明 `default_params()`，两边先合并默认值再算键——`Adapter.default_params()` 因此是契约的一部分，不是可选项。

**空结果不进缓存**。官方公示存在时间差，"这次没查到"不等于"未备案"；把空结果按 30 天 TTL 固化，
会把一次偶发失败放大成一个月的错误结论（实测踩过：一次错误检索把空结果写进缓存，随后所有子域都 0 毫秒返回空）。

---

## 5. 传输层（net/）

### 5.1 实测证据

2026-12-19 用裸 `httpx`（无指纹伪装）探测各入口首页：

| 入口 | 状态 | 响应特征 | 结论 |
| --- | --- | --- | --- |
| `gsxt.gov.cn` / 省站 | **521**（本次）／**403**（侦察复现，响应体含 `help.yunaq.com/black_whitelist.html`） | nginx / 878 B | 阿里云盾在**验证码之前**就拦掉非浏览器流量；机房 IP 基本不可用，需住宅/移动 IP |
| `beian.miit.gov.cn` | **521**（任意路径） | nginx / 878 B | 创宇盾在 WAF/CDN 层，连 HTML 都拿不到；滑块是第二道门 |
| `credit.customs.gov.cn` | **437** | `Server: SingleWindow` / 2615 B | 瑞数类动态 JS 防护：首访 437 → 下发混淆 JS → 算出 cookie 才放行 |
| `datasearch.nmpa.gov.cn` | **437** | 跳 `url_change.html` | 同上，同族防护 |
| `beian.cac.gov.cn` | 200 | Vue SPA / 3.7 KB | **v3 列表接口无验证码可全量枚举**；v2 精确检索走 AJ-Captcha 拼图 |
| `beian.mps.gov.cn` | 200 | Vue SPA / 723 B | `POST /cyber_portal/query/websearch` 存在，返回 `{"code":999,"data":"验证失败"}`，即只卡验证码；前端 `captchaType:"clickWord"` |
| `dxzhgl.miit.gov.cn` | 200 | SPA / 931 B | 首页自研滑块（`vendor.js` 内无 geetest/AJ-Captcha，是 Element UI slider） |
| `tsm.miit.gov.cn/dxxzsp/` | 200 | 28.7 KB | 批次名单公告栏，**可直接读** |
| `gs.ccm.mct.gov.cn/lic/{hex}` | 200 | 4.7 KB 服务端渲染 HTML | **无验证码**，字段齐全含有效期；但无公开检索入口 |
| `weihu.nrta.gov.cn` | 200 | XLSX 396 KB | 年度持证单位名录，可直接下载 |

**这张表是全篇最重要的取证**，它推翻了一个常见假设："难点是验证码"。真实分层是：

```
第 1 层  IP / UA 信誉（云盾、创宇盾）  ← 本机机房 IP 直接 403/521
第 2 层  TLS 指纹 + JS 挑战（瑞数、创宇盾）
第 3 层  验证码（拼图、点选、字符、极验行为）
```

我们此前以为在打第 3 层，实际上多数时候卡在第 1、2 层。这直接决定了 §5.2 的三级降级，以及为什么"纯算法解验证码"不足以支撑全平台。

### 5.2 三级传输策略（Cookie 桥）

```
L1 直连       curl_cffi.AsyncSession(impersonate="chrome")
                ↓ 遇 521 / 437 / JS challenge
L2 Cookie 桥  启动 headless 浏览器过一次挑战
              → 导出 cookies + 关键 localStorage
              → 注回 HTTP 会话，继续用 curl_cffi 走请求
                ↓ 仍失败（需要真人行为）
L3 人工兜底   有头浏览器窗口交给用户过码一次
              → 会话持久化到 profile 目录，后续 6-8 小时复用
```

**为什么必须 L2**：`curl_cffi` 能伪装 TLS/JA3 指纹，但**不执行 JS**；而 521 挑战的 cookie 是 JS 算出来的。让浏览器算一次、把 cookie 交回 HTTP 客户端，是成本最低的组合——既拿到浏览器能力，又保留纯 HTTP 的高并发与低内存。

**为什么不全都用浏览器**：Playwright 单实例约 80-150 MB 内存、启动 1-3 秒；而 curl_cffi 单请求毫秒级。全量走浏览器会让 10 个源的并发查询变成 10 个浏览器进程，个人机器直接爆。这与 D4「轻量优先」一致。

### 5.3 会话与出口 IP

- **会话池**：`session_key = (source_id, proxy_id, cookie_hash)`，复用 keep-alive 连接；
- **出口 IP**：默认直连；可选 `local_ipv6_pool`（复刻 ICP_Query 的 IPv6 轮换思路：`netsh`/`ip -6 addr add` 批量挂地址，`local_addr=` 绑源地址），被 `blocked` 的 IP 进 TTL 黑名单（5 分钟）；
- **HttpOnly Cookie 只落本地 profile 目录**，不写入 Observation，不入库明文。

---

## 6. 验证码求解层（captcha/）

### 6.1 分层结构

求解器是注册表，按 `CaptchaKind` 分派，**每个求解器独立可测**：

```python
class Solver(Protocol):
    kind: CaptchaKind
    async def solve(self, challenge: Challenge, ctx) -> Solution | None
```

| kind | 形态 | 求解方式 | 阶段 | 难度 |
| --- | --- | --- | --- | --- |
| `slider_gap` | 纯色缺口滑块 | 图像色块行程检测（移植 ICP_Query，重写为纯 numpy） | P0 | 低（已验证可行） |
| `aj_puzzle` | AJ-Captcha 拼图（`blockPuzzle`） | `GET /api/v1/captcha/get` 拿带 `secretKey` 的底图+切块 → 模板匹配求位移 → `check` 换 `captchaVerification` | P2 | 低（纯图像题） |
| `aj_click_word` | AJ-Captcha 点选文字（`clickWord`） | 文字检测定位 + 按提示顺序返回坐标序列 | P2 | 中（需 OCR/检测） |
| `img_char` | 字符图片，长度/规则由源站决定 | 按适配器声明；默认人工确认，不通用化猜码 | P2 | 源站相关 |
| `geetest` | 极验行为轨迹（`online`） | 轨迹模拟 + `passtime`/`aa`/`bb` 加密参数；**本地无法自洽伪造，成功率不稳定** | P3 | 高 |
| `none` | 无 | 直通 | — | — |

**为什么 `aj_*` 值得单独列**：侦察证据显示 `beian.mps.gov.cn` 与 `beian.cac.gov.cn` 的精确检索**用的是同一套 AJ-Captcha（anji-plus）**，前端产物里成对出现 `/api/v1/captcha/get` + `/api/v1/captcha/check`，组件参数含 `captchaType:"blockPuzzle"/"clickWord"`、`mode:"pop"`。它**没有行为/生物模型**，`check` 只校验位移量——这是图像题，不是行为题。一个模块覆盖两个源，是本项目性价比最高的求解投入。

### 6.2 缺口滑块求解器（P0，来自 ICP_Query 的思路）

参考实现的核心（`ymicp.py:326`）值得保留的是**算法选择**而非代码结构：

1. 大图按 `[::2, ::2]` 下采样一半 → 后续所有坐标乘 2 还原；
2. 颜色量化 `& ~3` 压成 24-bit 整数 ID，`np.unique` 取 Top-3 高频色（缺口通常是纯色块）；
3. 对每个候选色做列向行程（`col_run` 前缀和 + mask 相乘），寻找宽度足够且宽高比在 `0.7~1.4` 的连续块；
4. 返回 `best_x * 2`，命中 `good_enough` 阈值即提前返回。

重写要点：
- 阈值、Top-K、宽高比区间做成 `dataclass` 参数，便于按站点微调；
- 失败时保存 `(small, big)` 图对到 `data/failed_captcha/` 并写 JSONL 标注，用于回归与后续训练；
- 求解结果不确定时返回 `None` 而不是 `best_x`，避免"自信地错"。

### 6.3 会话复用（最被低估的一环）

对极验这类行为验证，**降低触发次数比提高求解成功率更划算**：

- 一次成功验证后，cookie + `sign`/`token` 通常有效 6-8 小时（ICP_Query 里 token 自带 `expire` 字段，按返回的过期时间设 TTL，不要硬编码）；
- 求解器成功一次 → 该源进入"已验证会话"状态，后续请求直接复用，**不重复过码**；
- 只有会话过期或服务端判定失效时才重新走求解 → 实测可把验证码请求量压到 1/50 以下。

### 6.4 诚实声明

`geetest` online 模式在本项目中**不承诺稳定自动化**。设计上它必须能"优雅降级"：求解失败 → `Job.state=partial` + 前端提示"该源需人工过码一次"，而不是静默返回错误数据。

---

## 7. 证据层（evidence/）

### 7.1 为什么值得单独一层

用户最终要的是"确认"，不是"查询"。确认需要可回溯：**这条结论是什么时候、从哪个页面、看到的什么**。

- 每次成功取数 → 原始响应 gzip 落 `data/evidence/<yyyy-mm>/<observation_id>.gz` + sha256 入库；
- 前端每条记录可展开"证据"，展示：来源平台、观测时间、HTTP 状态、响应摘要、截图（如走浏览器）；
- **变更检测**：同一 `entity_key + category + license_no` 的 `summary` 前后 diff，非空则记 `ChangeEvent` → 触发通知（Phase 3）。

### 7.2 存储预算

gzip 后单次响应通常 5-30 KB。按每天 200 次查询、保留 180 天估算约 1 GB 量级，个人机器可接受。超出后按月份滚动删除，但保留 `summary` 与 `sha256`（轻量索引永久保留）。

---

## 8. API 契约

### 8.1 端点

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/institutions` | 机构卡片墙：8 个机构 + 各自查询口径（`available` 由适配器注册表推导） |
| POST | `/api/quick/{institution_id}/{channel_id}` | **速查通道（同步）**：不建作业、不推 SSE，直接返回记录 |
| POST | `/api/query` | 发起作业，返回 `job_id`（202） |
| GET | `/api/jobs/{id}` | 作业状态与 per_source 统计 |
| GET | `/api/jobs/{id}/events` | SSE 进度流 |
| GET | `/api/jobs?state=&limit=` | 历史作业列表 |
| GET | `/api/entities/{key}` | 主体聚合视图（资质矩阵） |
| GET | `/api/entities/{key}/licenses` | 该主体全部资质记录 |
| GET | `/api/observations/{id}` | 单条证据详情（含原始响应下载） |
| GET | `/api/sources` | 源能力矩阵 + 近期健康度 |
| POST | `/api/sources/{id}/warmup` | 预热会话（人工过码入口） |
| GET | `/api/settings` / PUT | 代理、并发、TTL、导出开关 |
| POST | `/api/watch` | 创建监测规则（Phase 3） |
| GET | `/api/cache/stats` / DELETE `/api/cache` | 缓存条目统计与清理 |

### 8.2 请求/响应示例

```jsonc
// POST /api/query
{
  "target": { "value": "baidu.com" },        // 类型自动识别，也可显式 {"kind":"domain"}
  "sources": "all",                           // 或 ["miit_icp","cac_filing"]
  "mode": "cache_then_refresh",
  "options": { "include_evidence": true }
}

// 202
{ "job_id": "j_01J...", "resolved_target": {"kind":"domain","normalized":"baidu.com"},
  "planned_sources": ["miit_icp","cac_filing"], "cache_hits": 0 }

// SSE: GET /api/jobs/{id}/events
event: source
data: {"source_id":"miit_icp","state":"running","attempt":1,"captcha":"slider_gap"}

event: source
data: {"source_id":"miit_icp","state":"ok","records":3,"cached":false,"ms":8421}

event: done
data: {"job_id":"j_01J...","state":"partial","failed":["gsxt"],"reason":"blocked"}
```

**错误分类必须结构化**（`blocked` / `captcha_failed` / `timeout` / `parse_error` / `not_found` / `unsupported_target`），前端才能给出可操作的提示，而不是一句"查询失败"。

---

## 9. 前端结构（apps/web）

### 9.1 双入口（产品结构的分水岭）

一个聚合工具最容易犯的错：把「查一条备案」这种 5 秒需求，也塞进「作业队列 + SSE + 进度卡」的重型流程里。所以前端从信息架构上就分成两条互不干扰的路径：

| | **速查**（默认首屏） | **工作台** |
| --- | --- | --- |
| 面向场景 | 只想查一条：某个网站备了没、某个证有没有 | 批量核对、多口径、多来源、导入导出 |
| 入口 | `/quick` 机构卡片墙 → `/quick/:institutionId` | `/console` |
| 交互 | 选机构 → 选口径 → 输一次 → **同步出结果** | 发起作业 → 看进度 → 收结果 |
| 后端 | `POST /api/quick/{inst}/{ch}` 同步返回 | `POST /api/query` + `GET /jobs/{id}/events` |
| 技术特征 | 不建 Job、不推 SSE、走缓存可 0 秒返回 | 持久化、可重试、可断点续跑 |

两条通道**共用适配器与缓存**（缓存键靠 `Adapter.default_params()` 对齐，见 §4.3），所以不存在"速查查过的，工作台还要重查一遍"这种浪费。

### 9.2 页面

| 路由 | 页面 | 归属 | 核心内容 |
| --- | --- | --- | --- |
| `/quick` | **机构速查** | 速查 | 8 个机构卡片；未接入的显示灰色「未接入」占位，点击说明 roadmap |
| `/quick/:institutionId` | **单条速查** | 速查 | 口径切换 + 大输入框 + 同步结果 + 耗时/来源/缓存标签 + 「转到工作台」 |
| `/console` | **查询台** | 工作台 | 单输入或批量文本域、源勾选、模式切换、导入导出、作业进度 |
| `/entity/:key` | **主体详情** | 共享 | 企业信息卡 + 资质矩阵（行=类别，列=状态/编号/有效期/来源）+ 行展开看证据 |
| `/jobs` | **任务队列** | 工作台 | 历史作业、per_source 成败、失败原因分类、一键重试失败源 |
| `/sources` | **数据源面板** | 工作台 | 每源的健康度、通道（index/lookup）、TTL、已知 caveats |
| `/history` | **查询历史** | 工作台 | 关键词、结果数、原始 payload 抽屉、单条删除/清空 |
| `/settings` | 设置 | — | 代理、并发、TTL、认证、主题 |

`/sources` 面板容易被忽略但价值很高：它把"这个项目到底有多少个源、各自活不活"变成可见事实，也是项目主页最好的截图素材。

### 9.3 关键交互约定

- **长任务不用 loading 转圈**：SSE 逐源回填，用户 3 秒内能看到第一个源的结果；
- **`cached` 与 `observed_at` 必须显著**：用 `n-tag` 标"缓存 30 天前"，避免误导；
- **失败可操作**：`blocked` → 提示"该源当前受限，可稍后重试或开启代理"；`captcha_failed` → 提示"需人工过码一次，点此打开窗口"；
- **矩阵表默认只显示"有/无"**，点击行展开细节——降低首屏信息密度。

### 9.4 技术选型细节

- `vue-router` + `pinia`（作业状态与 SSE 连接放 store，切页不中断）；
- SSE 用原生 `EventSource`（**不用** WebSocket：单向推送够用，且无需额外协议处理）；
- `naive-ui` 按需引入 + 主题变量调优，深色模式跟随系统；
- 构建产物由 FastAPI `StaticFiles` 托管到 `/`，`/api/*` 优先后端路由，**单端口部署**（D2）。

### 9.5 主题（石青 · 铜）

默认的 NaiveUI 绿（`#18A058`）+ 黑白是最"没设计过"的组合，而 UI 是这类工具在社区传播的第一触点。取一套中式颜料命名、但落到界面不土的双色系统：

| 角色 | 浅色 | 深色 | 用途 |
| --- | --- | --- | --- |
| primary（石青） | `#2C6E8F` | `#4C97B8` | 主操作、链接、选中态、进度 |
| primaryHover | `#39849F` | `#63AECB` | — |
| primaryPressed | `#21536D` | `#3B83A2` | — |
| accent（铜） | `#BF8A45` | `#D8A55F` | 高亮、徽章、选中卡片描边，**不做大面积按钮** |
| success | `#2E7D5B` | `#4FA57E` | 有效、命中 |
| warning | `#B57A1E` | `#D6A244` | 缓存过期、需人工过码 |
| error（朱砂） | `#C0453A` | `#D9594B` | 失败、已撤销 |
| 页面底 | `#F5F7F8` | `#0D1216` | — |
| 卡片 | `#FFFFFF` | `#151E24` | — |
| 边框 | `#E1E7EA` | `#24323B` | — |
| 主文 | `#16202A` | `#E6EDF1` | — |
| 次文 | `#5A6C78` | `#8FA2AE` | — |

约定：所有颜色收敛到 `theme.ts` 常量，页面里不出现裸 hex；图标一律用 `@vicons/ionicons5` + 统一的 `AppIcon` 包装，不自绘 SVG、不用 emoji 充当图标。

---

## 10. 目录结构

```
QualiQuery/
├─ pyproject.toml                # 项目元数据 + extras: dev / browser / ocr
├─ README.md
├─ docs/
│  ├─ DESIGN.md                  # 本文
│  ├─ adapter-guide.md           # 加源的 30 分钟指南（P1 补齐）
│  └─ research/sources-recon.md  # 数据源侦察原始报告
├─ src/qualiquery/
│  ├─ main.py                    # app factory + CLI(serve / query / mcp)
│  ├─ api/                       # routes: query / jobs / entities / sources / settings
│  ├─ core/
│  │  ├─ config.py               # pydantic-settings，支持 config.yml 覆盖
│  │  ├─ db.py                   # SQLAlchemy 2.0 async engine + 迁移
│  │  ├─ models.py               # Entity / LicenseRecord / Observation / Job
│  │  ├─ router.py               # target 归一化 + 源路由
│  │  ├─ scheduler.py            # worker pool + 限速 + 退避
│  │  └─ ratelimit.py            # 令牌桶（按 host）
│  ├─ net/
│  │  ├─ transport.py            # curl_cffi 会话封装 + 三级降级
│  │  ├─ cookie_bridge.py        # L2 浏览器过挑战 → cookie 注回
│  │  └─ ipv6_pool.py            # 移植 ICP_Query 的地址池思路
│  ├─ captcha/
│  │  ├─ base.py                 # Solver Protocol + registry
│  │  ├─ slider.py               # 缺口滑块（P0）
│  │  ├─ char_ocr.py             # 字符 OCR（P2）
│  │  └─ click_word.py           # 点选坐标（P2）
│  ├─ adapters/
│  │  ├─ base.py                 # Adapter Protocol + LicenseRecord 构造助手
│  │  ├─ registry.py             # 自动发现注册
│  │  ├─ miit_icp/               # P0
│  │  ├─ cac_filing/             # P1（四合一）
│  │  ├─ mps_beian/              # P1
│  │  ├─ gsxt/                   # P2
│  │  └─ ...
│  └─ evidence/store.py
├─ apps/web/                     # Vue3 + Vite + TS + NaiveUI
├─ tests/
│  ├─ fixtures/<source>/         # 回放样本（脱敏后的真实响应）
│  └─ adapters/                  # 每源契约测试
└─ data/                         # SQLite / evidence / failed_captcha（gitignore）
```

---

## 11. 风险登记册

| # | 风险 | 影响 | 应对 | 触发信号 |
| --- | --- | --- | --- | --- |
| R1 | 目标站接口/签名变更，适配器集体失效 | 高（功能直接不可用） | 每源 fixture 契约测试进 CI；`adapter_version` 入库，解析失败立即分类为 `parse_error` | 测试红 / 线上 `parse_error` 突增 |
| R2 | 521/437 挑战升级（引入需真人行为的验证） | 高 | L2 Cookie 桥 + L3 人工兜底；源健康度面板暴露真实状态 | `blocked` 率超过阈值 |
| R3 | 极验行为验证无法稳定自动化 | 中 | 承认并降级：`partial` + 明确提示，不假装成功 | gsxt 源持续 `captcha_failed` |
| R4 | 出口 IP 被封 | 中 | IPv6 池 / 代理 / 退避冷却 | 同域连续 `blocked` |
| R5 | 数据不准确被当成官方核验 | 中（法律/声誉） | 每条记录标观测时间 + 非官方声明；confidence 规则公开可查 | 用户反馈"用了这个判断错了" |
| R6 | 被认定为攻击性爬虫 | 中 | 默认频控 + 缓存优先 + 明确边界；不使用打码平台作为默认路径 | 收到站点投诉 |
| R7 | 企业名匹配错误导致张冠李戴 | 中 | USCC 优先；名称近似只用于候选排序，不自动断言 | `confidence < 0.6` 记录增多 |
| R8 | Playwright/OCR 依赖把项目变得臃肿 | 低 | 全部作为 optional extra；核心路径零浏览器依赖 | `pip install` 体积告警 |

---

## 12. Phase 计划与验收标准

验收标准全部可观测，避免"看起来能跑"。

### P0 骨架（目标：打通一条完整链路）

范围：FastAPI + Vue + SQLite + Job/SSE + `miit_icp` 适配器 + `slider_gap` 求解器 + **L2 Cookie 桥** + 证据落库。

验收：
- [x] `curl POST /api/query -d '{"target":{"value":"baidu.com"}}'` 返回 `job_id`，SSE 能收到 `snapshot` / `source` / `done`；
- [x] ~~Cookie 桥先成立~~ → **不需要了**：实测接口域 `hlwicpfwc.miit.gov.cn` 不在创宇盾后面，`auth` 直接 200，
      绑定的是 `beian.miit.gov.cn`（网页层）。纯 HTTP 即可完成，L2 降级为"备而不用"；
- [x] 数据库出现 `Observation` 与 `LicenseRecord`，`response_sha256` + gzip 证据落盘；
- [x] 前端 `/entity/:key` 渲染矩阵表：1 行真实 ICP 记录 + 14 个「未接入」占位，
      `apps/web/dist` 由 FastAPI 单端口托管（`GET /`、`/assets/*`、深链回退均 200）；
- [x] 双入口前端落地：`/quick`（机构卡片墙 8 机构 / 5 可用口径）+ `/quick/:id`（同步速查，带耗时·来源·缓存标签）+ `/console`（作业工作台）；
      `/` 与 `/query` 重定向到 `/quick`；`/quick/:id?value=xxx` 可分享结果链接；
- [x] `mode=cache_only` 二次查询 0 次外网请求（`query_cache` 命中，`elapsed_ms=0`、`records[].cached=true`；
      未命中时如实报 `cache_miss`，**不伪装成"查无此证"**）；
- [ ] 求解器在 20 组历史图上成功率 ≥ 90%（目前只有 3 次真实验证全部成功，尚无批量 fixture 基线）。

**P0 实测记录（2026-12-19）**

| 检查 | 结果 |
| --- | --- |
| `POST /api/query` → job `done` | 通过，单源 9.5s，`records=1`，`confidence=0.95` |
| 直通接口 `GET /api/icp/web?search=baidu.com` | 通过，`code=200`，`params.list` 有值，写入 history |
| 证据落库 | 通过，`Observation.response_sha256` 与磁盘 gz 一致，`bytes=254` |
| 主体聚合 `GET /api/entities/n_79a1…` | 通过，3 条记录、`sources_hit=[miit_icp]`、14 个类别显示"未接入" |
| CLI | `qualiquery version` / `qualiquery sources` 正常 |
| 测试 | `pytest` 22 passed（归一化、配置、适配器解析） |
| 前端 | `pnpm build` exit 0；`GET /` 473 B 骨架 + `/assets/index-*.js` 376 KB 200；7 路由渲染 0 异常 |
| 健康度 | `SourceState` 已随作业落库：`total=1 ok=1 rate=1.0`，`/sources` 面板不再显示 0 次观测 |

### P1 索引层（零验证码批量源，D8）

范围：`Indexer` 通道 + 本地索引表 + 两个可枚举的 0 档源：网信办 v3 五类（~1.6 万条）、广电 XLSX 名录。文旅 `gs.ccm.mct.gov.cn/lic/{id}` 只做**详情页解析器**（枚举入口待解，见 §13 Q8），不列入本阶段验收。`/sources` 面板区分 index / lookup 通道。

验收：
- [ ] `qualiquery index refresh cac` 全量拉取五类，≤1 req/s，幂等可重跑，中断可续；
- [ ] **断网状态下**按公司名检索本地索引，返回 cac 四类记录且 0 次外网请求（mock transport 断言）；
- [ ] 索引记录与批次公告 PDF 抽样 20 条对账，`recordNo` 完全一致；
- [ ] `/sources` 面板显示每源的通道、水位线时间、caveats；
- [ ] 业务状态为 `partial` 时 SSE 原因分类正确（`blocked` / `captcha_failed` / `timeout` / `parse_error` / `not_found`）。

### P2 图像题通道（AJ-Captcha）

范围：`mps_beian`（clickWord）+ `cac_filing` 精确检索（blockPuzzle）+ 求解器注册表扩容。

验收：
- [ ] `aj_puzzle` 在 20 组 fixture 上位移求解成功率 ≥ 90%（不联网回放）；
- [ ] `aj_click_word` 在 20 组 fixture 上坐标命中率 ≥ 70%（允许一次重试）；
- [ ] 会话复用：8 小时内同一源重复查询 10 次，验证码请求 ≤ 2 次；
- [ ] 求解失败时返回 `None`，作业转 `partial` 并提示"需人工过码一次"，**不得静默返回错数据**。

### P3 硬骨头 + 交付

范围：`gsxt`（逐省探测验证码模式）、NMPA、海关；增值电信批次名单（`tsm` 公告 + 省局 PDF）；变更监测与通知；MCP server；Tauri 薄壳。

验收：
- [ ] 至少 3 个 gsxt 省站完成模式探测（online / offline / 点选），结果写入 `docs/research/gsxt-provinces.md`；
- [ ] `docker run` 单命令可用；`uvx qualiquery serve` 可用；
- [ ] MCP 客户端（Claude Desktop）能调 `quali_query` 拿到结构化结果；
- [ ] Tauri 壳 webview 指向内嵌启动的 FastAPI，**前端零改动**；
- [ ] `ChangeEvent` 能在资质变化时产生通知。

---

## 13. 待验证清单（Open Questions）

这些是设计阶段**没有证据**的部分，实现前必须先取证据，不得按假设编码：

~~1. `beian.cac.gov.cn` 是否有可枚举 JSON 接口~~ → **已答**：`GET /api/v3/index/{alg-ngs|alg-gs|bc|llm|llmr}`，无验证码，五类 ~1.6 万条（见侦察报告）。
~~2. `beian.mps.gov.cn` 是否强制登录~~ → **已答**：公共查询免登录，AJ-Captcha `clickWord` 是唯一卡点。

仍待验证：

3. **公安备案与 ICP 备案的主体关联键**是域名还是主体名称？能否自动 join？（这决定矩阵能不能把"同一个网站的备案与公安备案"合成一行）
4. **企业名 → USCC 的可靠映射**——这是整个矩阵的 join key，也是当前最大缺口。gsxt 恰好是最难打的源，形成"要主键就得过最硬的墙"的悖论，需要单独找路子（如企业名称与代码出现在同一份批次名单里）。
5. **各省药监/市场监管站的验证码分布**：多少纯字符码、多少滑块、多少裸 IP 直链？（`spaqjg.e-cqs.cn` 的 `index.js` 里硬编码了一批省级 IP，需逐个探活）
6. **`credit.customs.gov.cn` 的 437 判定依据**：UA 判定、TLS 指纹，还是必须执行动态 JS？（决定能否用 `curl_cffi` 过而不启浏览器）
7. **`gsxt` 省站验证码模式清单**：主站与各省站分别属于 online / offline / 点选哪一档？必须逐省实测，不能用"gsxt 一律极验 online"概括（历史记录里 `sh.gsxt.gov.cn` 曾走 offline 模式 `version 3.3.0`）。
8. **文旅检索入口**：`gs.ccm.mct.gov.cn/lic/{id}` 只能按 ID 直取，公开检索入口在哪？（`ccm.mcprc.gov.cn` 已 DNS 失效，实际域名为 `ccm.mct.gov.cn`）
9. **各源 robots.txt 与实际频控阈值**（侦察给了第三方经验值：ICP query 5 次/分钟、黑名单 3 次/分钟，实测未复现，需自测）。

---

## 14. 与参考项目 ICP_Query 的关系

借鉴与重写的边界要说清，避免"抄了一个项目"式的指责，也避免把它的债务搬过来：

| 方面 | ICP_Query | QualiQuery |
| --- | --- | --- |
| 形态 | 单站点（工信部 ICP）查询服务 | 多源聚合层 |
| Web 框架 | aiohttp + Jinja2 + 单文件 14 万字符 HTML | FastAPI + Vue3 SPA |
| 验证码 | 缺口滑块（颜色行程算法，已验证） | 注册表 + 5 类求解器（滑块移植重写 + AJ-Captcha 图像题 + 字符 OCR + 极验） |
| 并发 | `detail_concurrency` 全局固定 | 按 host 分桶 + 抖动令牌桶 |
| 缓存 | 可选历史库 | 缓存优先，按类别 TTL |
| 证据 | 无 | Observation + sha256 + 变更 diff |
| 许可 | 见原仓库 | MIT |

原则：**算法思路可以移植，代码结构不复用**。ICP_Query 的 `ymicp.py` 是 743 行单类，直接搬进来会立刻变成技术债。

---

## 15. 移植参考实现的已知陷阱

来源：`docs/research/icp-query-port-spec.md`（对参考项目逐模块取证，含实测）。这些在重写时**不要照搬**：

| 模块 | 参考实现的真实行为 | 我们的处理 |
| --- | --- | --- |
| 批量进度 | `/query/task` 被先注册的 `/query/{path}` 吞掉（aiohttp 按注册顺序匹配），实测返回 `{"code":102}`；且 `curpro` 只在成功时 +1，`progress` 永远到不了 100，前端 `>=100` 才退出 → 有失败项即死循环 | 不复活该路径。进度用 `core/events.py` 的 SSE + 子作业状态聚合 |
| IPv6 池 | `app['ipv6_pool']` 全仓只有自己引用；`beian` 构造时快照地址表，池子补的地址对出口零影响 | 池子必须与传输层同源：`Transport` 需支持绑定出口。注意 curl_cffi 没有 `local_addr`，只有 `interface`（=CURLOPT_INTERFACE），IPv6 字面量跨平台行为未验证，需双平台实测后再上 |
| 代理池 | `getproxy()` 是 `random.choice` 不是轮换，`num` 形参未使用；`auto_maintenace` 不是"要不要维护"，而是"池化取用 vs 每次现取"；仅在 `ipv6=false 且 tunnel 为空 且 extra_api 有效` 时启动 | 只保留"池化取用"，语义写进配置注释；剔除代理不要用 `proxy[7:]` 切片（换代理串形态会静默失效） |
| 任务管理 | 没有"两次 Ctrl+C"计数器。真正生效的是 aiohttp `run_app(handle_signals=True)` 在 Linux 上的 `add_signal_handler`；Windows 才落到自定义 handler（第一次就退出） | 不移植该叙事；uvicorn 自身的信号处理已足够 |

---

## 16. MCP 工具

MCP 走 `core/service.py` 的同一份实现，所以「AI 客户端查到的」和「网页查到的」不会分叉。

| 工具 | 入参 | 返回 |
| --- | --- | --- |
| `quali_sources` | 无 | 已注册源的能力矩阵（通道、TTL、caveats、adapter_version） |
| `quali_institutions` | 无 | 机构与查询口径（含 `available:false` 的占位） |
| `quali_query` | `value`, `institution="miit"`, `channel="icp_web"`, `mode="auto"` | 与 `POST /api/quick/...` 完全一致的结构 |
| `quali_entity` | `key` | 主体资质矩阵（记录 + 命中来源 + 未接入类别） |

启动：`qualiquery serve` 在 `mcp.enable=true`（默认）时同进程内嵌 streamable-HTTP（`127.0.0.1:16182/mcp`，可在设置页实时开关/改端口，由 `/api/config` 热应用）；也保留 `qualiquery mcp`（stdio）/ `qualiquery mcp-http`（独立进程，默认 `127.0.0.1:16182`）。

**实现注意**：当前环境是 mcp 2.x，入口类是 `MCPServer`（`from mcp.server.mcpserver import MCPServer`），v1 的 `FastMCP` 已改名——按旧文档写会直接 `ModuleNotFoundError`。

## 17. 出口与限速（本轮补齐）

| 组件 | 位置 | 要点 |
| --- | --- | --- |
| 传输工厂 | `net/factory.py` | 显式代理 → 隧道 → 代理池 → IPv6 池 → 直连，**两条通道共用**，避免出口策略分叉 |
| 代理池 | `core/proxy_pool.py` | `random.choice` 取用（不是轮换）；按 `timeout_drop` 过期；`normalize_proxy` 处理带/不带 scheme 两种形态（参考项目直接拼 `http://` 会拼出 `http://http://…`） |
| IPv6 池 | `net/ipv6_pool.py` | 通过 `interface` 绑出口；被拦地址冷却 300s；**默认关闭**，因为 `interface` 传 IPv6 字面量的跨平台行为未验证，失败时降级直连 |
| 限速 | `core/ratelimit.py` | 速查档 `(0.25, 0.6)`；批量/索引应另走慢档 |

---

## 18. 增值电信验证码：为什么保持「人工一次」

### 18.0 复核结论（2026-12-21）

用户指出「验证码是 7 位」。实测 20 张图后确认：**固定 7 位、字母数字混合、区分大小写**
（早先按 6 位提交，长度猜错本身就决定了必错）。据此把 `extra.length` 改成 7、hint 写明 7 位，
并让输入去掉所有空白（粘贴常带空格）。

在长度修正后**又做了一轮带 oracle 的实测**（每张图都用真实站点校验，不是离线猜）：

| 手段 | 结果 |
| --- | --- |
| 默认模型 + beta 模型 + 拼接 | **0/10 通过**，输出里混着汉字（「一」「中」）与连字符 |
| 右/两侧补白（4/8/14px） | 长度仍是 5–6，第 7 位始终丢失 |
| 放大 2×/4×/8× + 自动对比度 | 同上 |
| 色度掩膜（字符是彩色、噪声是灰） | 笔画被割碎，反而更难认 |
| 人工按 8× 放大目视 | 我自己读的 `loqXU6W` 也判错 —— 23px 高 + 波浪线重叠，人也不稳 |

累计 OCR 尝试：历史 59 次 + 本轮 10 次，**0 通过**。同一张图重复提交也一律「验证码错误」，
说明错误码会即时判负、码位不可复用。

**结论**：这条码不适合用现成 OCR 硬解。要真正自动化，只有两条路——
拿几百到上千张**人工标注**样本训练专用模型，或者接第三方打码服务（要付费）。
两者都超出当前项目的边界（不花钱、不破解），因此保持 `MANUAL_ONCE`。

接口链路已摸通（`getCode` → `getcorpinfocount.wf` → `getcorpinfo.wf`）。早期观察到的验证码为
6 位混合大小写字符 + 波浪干扰线（140×23 像素）；当前实时源可能发 7 位，验证码长度应以源站
实际图片为准。客户端输入上限为 8 个字母/数字，后端不按固定长度截断或改写用户输入。

历史 OCR 测试共 59 次识别提交、0 次通过（默认/beta 模型、色彩/背景掩膜及字符切分）。OCR 猜测还会
消耗源站挑战次数、增加请求时延并可能触发限流，因此已从运行路径和可选依赖中移除；不使用打码服务
或浏览器自动化绕过源站挑战。

目前通过 `Capability.MANUAL_ONCE` 实现**服务端持会话 + 用户输码**：取图后返回 ticket，错误时保留
同一 ticket 供重试，过期后重新取图。重庆信用中国不再作为增值电信实时查询的备用数据源；它仍可用于
本身覆盖重庆主体的其他行政许可查询口径。

```
POST /api/quick/miit/vatsc {value}
→ 200 {ok:false, error:{kind:"captcha_required",
                        extra:{ticket, image(dataURL), length:8, hint, query}}}
POST /api/quick/miit/vatsc {value, ticket, code}
→ 200 {ok:true, records:[...]}
```

关键实现细节：ticket 绑定同一个 Transport 实例及其 cookie；输错时 ticket 保留并刷新时效，允许同一张图
重试；ticket 3 分钟过期、最多保留 64 个，进程重启即失效。
## 19. 实时优先，索引兜底（含"索引怎么更新"）

### 19.1 判定顺序

每接一个源，先按这个顺序试，**能实时就不存快照**：

1. **有没有免验证码的实时接口？** 有就做成 LOOKUP，永远是最新数据，没有维护成本。
   例：网信办 v3 接口支持 `keyword` 过滤（实测 `k`/`name`/`subjectName` 都不生效，只有 `keyword` 生效），
   五类备案各一次 GET 就能答「这家公司有没有备案」。
2. **验证码能不能程序化？** 拼图（AJ-Captcha blockPuzzle）和缺口滑块都行；字符码看难度。
3. **有没有公开的"枚举/分页"接口？** 有就是普通分页拉取（见 19.2）。
4. **只剩批次公告/附件？** 才做 INDEX 快照（见 19.3）。
5. **连批次都没有，且必须过行为验证？** 退到 `MANUAL_ONCE`，并如实写 caveats。

### 19.2 两种"全量"是不同机制

| 形态 | 例子 | 怎么遍历 | 终止条件 |
| --- | --- | --- | --- |
| **分页接口** | 网信办 `GET /api/v3/index/{path}?page=&pageSize=` | 按 `page` 递增 | `dataList` 为空 **且** `page >= totalPage`（越界返回 200+空数组，不是错误） |
| **id 空间扫描** | 工信部发放名单 `help/noticeDetail.jsp?id=N` | 从大往小线性扫，按响应体大小/许可证号正则判定有效页 | 扫到下限；单个 id 500 只跳过，不中断整轮 |

分页接口的三个坑（实测）：`pageSize` 超过 50 会被**静默截断**（不报错）；`page` 从 1 开始，传 0 被夹回第 1 页；
`totalPage` 才是权威页数，不能拿自己请求的 pageSize 去算。

id 扫描的关键是**稀疏度**：571/575/569 有内容（200–800 KB），572/570/560 是 8 KB 空壳。
所以判定规则必须是「大小 + 许可证号命中数」，不能只看状态码（全是 200）。

### 19.3 索引怎么更新（不需要单独开仓库）

`index_cursors` 表存每个 INDEX 源的水位线，语义由适配器解释：

- 发放名单：`cursor` = 已覆盖到的**最大公告 id**。下次刷新只扫它之上的新公告，通常 1–2 个请求、秒级完成；
- `qualiquery index --source vatsc_batch` 走增量；`--full` 忽略水位线重扫；
- 数据落在用户本地 SQLite（`data/qualiquery.db`），跟服务一起走。

如果要把数据作为开放数据集发布（`qualiquery-data` + GitHub Actions 每日增量产出 CSV/SQLite release），
那是**另一个产品决定**：需要标注来源与更新时间，不能当官方数据售卖。在没这个需求之前，不建第二个仓库。

### 19.4 快照不是实时

索引通道在矩阵里一律标「快照（可增量刷新）」，不标实时。原因见 §18 对面渠道的拆分：
「历史上批过」和「现在还有效」是两个问题，前端必须分开呈现，用户才不会把 2019 年的发证记录当成当前有效。

---

## 20. 全量接入结果（2026-12-20）

8 家机构 / 21 个口径全部可用，能力矩阵由 `scripts/capability_matrix.py` 从适配器声明生成（[`docs/CAPABILITY.md`](CAPABILITY.md)）。

### 20.1 每源的最终形态与关键发现

| 源 | 形态 | 验证码 / 反爬 | 关键发现 |
| --- | --- | --- | --- |
| `miit_icp` | 实时 | 缺口滑块（程序化） | 接口域 `hlwicpfwc` 不在创宇盾后面，全程无需浏览器 |
| `mps_beian` | 实时 | AJ-Captcha 拼图 | 同一接口同时支持 `blockPuzzle`/`clickWord`，选拼图免 OCR；`captchaVerification` 服务端不回传，要客户端 `AES-ECB(token---{x,y})` 自算 |
| `cac_filing` | 实时 | 无 | **`v3` 支持 `keyword`**，五类各一次 GET；`pageSize` 静默截断在 50 |
| `vatsc` | 实时 | 6 位字符码 | 真人也难（§18）；落地为「服务端持会话 + 人工输码」ticket |
| `vatsc_batch` | 快照 | 无 | 公告 id 稀疏，按区间扫描；57,392 条；水位线增量 |
| `mct_culture` | 实时 | 无（但参数 **SM4 加密**） | 站点用的是一份非标准 SM4（ROTL 用算术右移），标准实现会被判 500 |
| `nrta_radio_tv` | 快照 | 无 | 总局侧无实时查；仅年度名录（在京中央单位 97 条） |
| `samr_food` | 实时 | 无（生产）/ 字符码（经营） | 国家级"平台"是省级直链；仅甘肃是"纯 HTTP + 无码 + SSR 表格" |
| `nmpa_device` | 实时 | 无（瑞数） | 瑞数第二层是页面内 JS 算的 `sign`；不逆签名，改为**在站点页面上下文里发请求**（`page_session`） |
| `customs_credit` | 快照 | 无（瑞数） | 同 NMPA：瑞数给每个 XHR 现算随机参数，cookie 复现不了；页面内 `$.ajax` + 站点自带 AES 解密 |
| `cq_credit` | 实时 | 无 | 重庆信用中国分站的行政许可 GET，带有效期与当前状态；覆盖面仅重庆、需 USCC、有频控 |

### 20.2 Cookie 桥的真实边界（重要）

只用 `bridge()` 拿 cookie 再走纯 HTTP，**对页面成立、对 XHR 不一定成立**：
瑞数会给每个 XHR 现算一次性参数（海关叫 `cw2qEsfh`、NMPA 是 `sign`+`timestamp`），cookie 复现不了。
所以桥有两种用法：

1. **`bridge()`** —— 只要 HTML 或普通接口：拿 cookie + 渲染后的 HTML，回到 `curl_cffi`；
2. **`page_session()`** —— 接口带动态签名时：把请求放进页面上下文里发，让站点自己的 JS 算参数，
   再用站点自带的解密函数处理响应。代价是起浏览器（单次 8–19 s）。

### 20.3 没做到的部分（不假装）

- **企业信用信息**：已按用户要求移除（极验点选无法稳定自动化）。
- **食品经营（全国口径）**：总局是拼图滑块、山东是 4 位字符码、国家级是字符码——都没有接通，
  目前只有重庆便民接口这一条，`caveats` 写死覆盖面。
- **食品生产**：只有甘肃是免验证码的 SSR 表格，换省=换实现。
- **广电**：无实时入口，只有年度名录快照。

---

## 21. 信息架构：部门 → 查询口径 → 数据源（渠道）

### 21.1 为什么是三层的

早期只有两层（机构 → 渠道），把「口径」和「数据源」混在一起，结果是：

- 同一个口径的两个来源被迫拆成两个「渠道」，用户在卡片墙上看到「增值电信许可」「增值电信（重庆）」
  这类重复项，不知道区别；
- 前端拿不到「这个口径还有没有别的渠道」这种信息，无法做渠道切换。

现在三层各司其职：

| 层 | 归属 | 用户是否选择 | 例子 |
| --- | --- | --- | --- |
| **部门** | 用户分类 | 只在卡片墙上 | 工信部 / 网信办 / 市场监管 |
| **查询口径** | 用户要做的事 | **是**（tab） | 网站备案 / 增值电信许可 / 算法备案 |
| **数据源（渠道）** | 实现 | 默认首选，可切换 | 工信部实时接口 / 重庆信用中国 |

代码里是 `Institution → Channel → SourceSpec`（`core/institutions.py`），
`Channel.primary()` 取第一个可用渠道，`find_source(inst, channel, source)` 支持显式指定。
`/api/institutions` 同时保留 `source_id`（首选渠道）以兼容旧前端。

### 21.2 结果表为什么要「按类别 + 按渠道」定义列

实测的教训：ICP 的通用列套到算法备案上，会出现「域名」为空、「算法名称」不显示、
编号被截断——**用户看到的是一张错的表**。所以列定义放到后端（`core/category_fields.py`），
由 `/api/schema` 暴露，规则是：

1. **类别级**：`CATEGORY_SCHEMA[category].columns`；
2. **渠道级覆盖**：`VARIANT_COLUMNS[category][source_id]`——同类别不同源的字段名可能完全不同
   （增值电信：工信部 `license_no` vs 发放名单 `payload.item` vs 重庆 `PERM_CONTENT`）；
3. **前端取列顺序**：`variants[record.source_id]` → `columns` → 通用兜底；
4. **全空列自动隐藏**（抽屉里仍展示），避免一屏「—」；
5. `wrap:true` 的列**禁止 ellipsis**，其余列截断必须带 tooltip。

这套机制的证据是 `docs/FIELD-COVERAGE.md`：22 个真实调用、逐列解析率，
空列数从 12/125 降到 8/122（剩下的都是「该源本来就没这个字段」）。
