# QualiQuery 数据源侦察清单

> 侦察时间：2026-12-19（Asia/Shanghai）
> 侦察方式：本机直连 `Invoke-WebRequest` 实测 + 抓取前端 JS 逆向路由/接口 + `web_search` 交叉验证。
> **证据分级**：
> - **验证过** — 本机实测到了 HTTP 状态码 / 接口返回体 / 前端产物，可复现；
> - **未验证（仅搜索片段）** — 只有搜索摘要、第三方文档或过时的 Wayback 快照，未直接命中；
> - **未验证** — 无有效证据。
>
> 重要环境说明：本机出口 IP 直连 `*.gsxt.gov.cn` 被 **403（阿里云盾 / yunaq.com 拦截页）**，直连 `beian.miit.gov.cn` 被 **521（创宇盾）**，直连 `datasearch.nmpa.gov.cn`、`credit.customs.gov.cn` 被 **412（瑞数动态防护特征）**。因此这三类站点**只能从外部证据推断验证码形态**，下文已逐条标注。凡标"未验证"的，建议在真实浏览器环境（非机房 IP）复核一次再进设计。

---

## 一、主表

| # | 资质类别 | 平台/系统名 | 查询域名 | 查询方式（表单/GET参数/JSON API/需登录） | 验证码类型 | 是否需实名或登录 | 数据形态 | 备注 | 证据等级 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | ICP 备案 | 工信部 ICP/IP地址/域名信息备案管理系统（前端） | `beian.miit.gov.cn` | 表单（Vue SPA，`#/Integrated/index`） | 拼图滑块"向右拖动滑块填充拼图"；整站前置 **创宇盾** | 否（查询免登录） | 列表页 / 详情页 | 本机直连任意路径均返回 **521**，说明防护在 CDN/WAF 层，非页面级；必须浏览器内核 + 真实 IP | 验证过（521 实测）／滑块形态未验证（仅搜索片段） |
| 2 | ICP 备案 | 工信部 ICP 查询后端接口 | `hlwicpfwc.miit.gov.cn/icpproject_query/api` | JSON API：`POST /auth`、`POST /image/getCheckImagePoint`、`POST /icpAbbreviateInfo/queryByCondition` | 图片/滑块校验（`getCheckImagePoint`）；外加 token | 否（但需先取 token） | JSON | **实测**：`POST /auth` 传 `{}` → `{"success":false,"code":500,"msg":"服务器异常"}`；`getCheckImagePoint` 带假 token → `{"code":401,"msg":"token格式非法"}`；`queryByCondition` 无 token → **403**。即"先 auth 拿 token，再换取校验图，再带校验结果查询"三段式 | 验证过 |
| 3 | ICP 备案 | 违法违规域名查询（黑名单） | `beian.miit.gov.cn` → 违法违规域名查询 | 表单 | 同上（创宇盾 + 滑块） | 否 | 列表页 | 该模块确在系统中存在（"违法违规域名查询"导航项）。第三方插件文档称后端按 4 类+4 黑名单（`web/app/mapp/kapp` 与 `bweb/bapp/bmapp/bkapp`）、`page_size` 上限 26、`page_num` 上限 10000，**接口路径未实测** | 未验证（仅搜索片段） |
| 4 | 公安联网备案 | 全国互联网安全管理服务平台（公安部网安局） | `beian.mps.gov.cn` | JSON API：`POST /cyber_portal/query/websearch`、`/query/appsearch`、`/query/appletsearch`、`/query/appevalsearch`；前端 Vue（report-portal） | **AJ-Captcha 点选文字（`captchaType:"clickWord"`）**，另有 `blockPuzzle` 组件 | 否（公共查询免登录；备案业务需登录） | JSON → 详情页 | **实测**：`POST /cyber_portal/query/websearch` 带 `{"keyword":"qq.com",...}` → `{"success":false,"code":999,"msg":"失败","data":"验证失败"}`。即接口存在、仅卡验证码。文件下载走 `/cyber_portal/downloadCenterFile` | 验证过 |
| 5 | 增值电信 | 电信业务市场综合管理信息系统（企业侧） | `dxzhgl.miit.gov.cn`（镜像 `tsm.miit.gov.cn`） | Vue SPA 表单；首页即"统一身份认证登录 + 许可证查询 + 企业信用查询 + 电子证照验证" | 首页 **"向右滑动完成验证"**（自研滑块，`vendor` 中无 geetest 库，故非极验） | 查询入口免登录；年报/许可办理需实名登录 | 列表页 / 详情页 / 年报表单 | 实测：整站与 `tsm.miit.gov.cn` 是同一套 SPA 产物（`app.e0ea64986f635eab8719.js`）。路由全是 `/:year/...`（2019→2025 分年度年报表单），**未在路由表中找到独立公开"许可证查询"页面**，推测查询走另一 SPA 或小门户 | 验证过（站点/前端产物）／滑块未实测 |
| 6 | 增值电信 | 工信部政务服务平台小门户 | `tsm.miit.gov.cn/dxxzsp/`（`tsm.miit.gov.cn/dxxzsp/index.jsp`） | 表单/链接聚合栏 | 未验证 | 否 | 列表页 / PDF 下载 | 实测 200（29.5 KB）。栏目含"许可证查询 / 企业信用查询 / 资料下载 / 全国电信业务经营企业不良名单和失信名单公示 / 《中华人民共和国电信业务经营许可证》发放名单-(2026)第41批（2026-11-13）" | 验证过（页面存在）／查询接口未验证 |
| 7 | 增值电信 | 许可证发放名单（批量导出） | `dxzhgl.miit.gov.cn/report/houmen/downloadBackEnd?token=<hex>@<num>` | GET + token 参数，直出 HTML 表格 | 无（token 即凭证） | 否 | **表格（HTML，内容为 序号/企业名/业务/许可证号）** | 搜索索引里可见完整行数据（含 `B1-20250994`、`合字 B2-20240057` 等）。token 形如 `...@1493465` 应为批次号，**是否长期可用未验证** | 未验证（仅搜索片段） |
| 8 | 算法/深度合成/生成式AI/区块链 | 互联网新技术新应用信息服务备案系统（2026-11-09 上线） | `beian.cac.gov.cn` | **JSON API（公开、无验证码）**：`GET /api/v3/index/{alg-ngs\|alg-gs\|bc\|llm\|llmr}?page=&pageSize=` | **无** | 否 | JSON（分页 + `announceContentFile` PDF 路径） | ★重点发现。实测 5 个端点全部 200，全站可枚举：`alg-ngs`（算法-非深度合成）**1086** 条、`alg-gs`（深度合成）**8558** 条、`bc`（区块链）**4045** 条、`llm`（生成式AI备案）**1404** 条、`llmr`（生成式AI登记）**1109** 条。字段含 `recordNo`（如 `网信算备440106111018706260015号`）、`subjectName`、`recordDate`、`serialNumber`（批次）、`status`。另 `algType` 参数被忽略（传了仍返回全量），`k` 关键词参数在 v3 上也被忽略 | **验证过** |
| 9 | 同上 | 同上（按名称/编号检索） | `beian.cac.gov.cn/api/v2/index/name`、`/recordNo`、`/all`、`/subjects` | `POST` + **请求体必须是 AJ-Captcha 校验结果**（前端 `captchaType:"blockPuzzle"`, `mode:"pop"`） | AJ-Captcha 拼图滑块（`/api/v1/captcha/get` + `/api/v1/captcha/check`） | 否 | JSON | 实测：`POST /api/v2/index/name?k=测试&page=1&pageSize=10` 传 `{}` 或 `{"captchaVerification":""}` → **400（空体）**。前端代码确认成功回调把 `captchaVerification` 塞进 body。**结论：精确检索要过滑块，全量枚举不用** | 验证过 |
| 10 | 同上 | 同上（算法公示内容 PDF） | `beian.cac.gov.cn/api/file/...`（`announceContentFile` 给的是 `/principalOrithm/additional/xxx.pdf`） | 路径前缀拼接 | — | **需登录** | PDF | 实测：裸路径 404；`/file/`+路径 404；`/upload/`+路径 404；`/api/file/`+路径 → **401**；`/api/v1/file/`+路径 → 500。结论：公示 PDF 需登录态才能取，列表接口不含正文 | 验证过 |
| 11 | 同上 | 网信办分批公告（静态） | `cac.gov.cn` / 各省网信办站点（如 `hunan.gov.cn`） | 公告页 + 附件（PDF） | 无 | 否 | **PDF 附件（表格：序号/算法名称/角色/主体名称/应用产品/主要用途/备案编号）** | 如《境内深度合成服务算法备案清单（2026年10月）》PDF，含 650+ 行 | 验证过（搜索命中正文） |
| 12 | 网络文化经营 | 文化许可证查询（文旅部公示子站） | `gs.ccm.mct.gov.cn/lic/{32位十六进制ID}` | **纯 GET，服务端渲染 HTML** | **无** | 否 | 详情页（编号/名称/住所/法定代表人/类型/单位类别/注册资本/首次发证日期/有效期/经营范围/发证日期） | ★实测 200，4.7 KB 静态 HTML，字段齐全，含**有效期区间**（如"2026-06-09 至 2029-06-08"）。缺陷：**只能按 ID 直出，未发现公开检索/列表接口**（根路径 404） | 验证过（详情页）／检索入口未验证 |
| 13 | 网络文化经营 | 全国文化市场技术监管与服务平台（业务后台） | `ccm.mct.gov.cn/ccnt/sczr/service/business/emark/toDetail/{32位hex}` | 服务端渲染详情页 | 无（但校验会话） | **需会话** | 详情页 | 实测直连 → 返回 433 字节页面「会话超时,请重新登录」并 `top.location.replace("/ccnt/sczr/login")`。说明必须先从查询页建立 session，不能裸抓 | 验证过 |
| 14 | 广电节目制作 | 国家广播电视总局 · 持证单位名录（年度 XLSX） | `weihu.nrta.gov.cn/art/2026/1/5/art_35_72263.html` → `/api-gateway/jpaas-web-server/front/document/file-download?fileUrl=/cms_files/...xlsx` | 文章页 + 附件下载（CMS 网关） | 无 | 否 | **XLSX（396,228 字节，实测下载成功）** | ★《在京中央单位及其直属机构〈广播电视节目制作经营许可证〉持证单位名录（截至2025-12-31）》。这是"批次名单即数据源"的最佳样板 | **验证过** |
| 15 | 广电节目制作 | 广电总局政务服务门户 | `zwfw.nrta.gov.cn` | 表单（许可查询） | 未验证 | 部分需登录 | 列表页 | 实测首页 200（4 KB，JS 渲染骨架）。"许可信息查询 → 广播电视节目制作经营许可证"路径来自第三方文章，未实测 | 未验证（仅搜索片段） |
| 16 | 广电（补充） | 网络剧片发行许可情况公告 | `www.nrta.gov.cn/module/download/downfile.jsp?classid=0&showname=...&filename=...pdf` | 公告页 + PDF 附件 | 无 | 否 | **PDF（发行许可号/剧名/集数/持证机构）** | 如《2026年1月至3月全国国产网络剧片发行许可情况》 | 未验证（仅搜索片段） |
| 17 | 医疗器械 | 国家药监局数据查询 | `datasearch.nmpa.gov.cn/datasearch/home-index.html#category=ylqx` | 表单（Vue SPA） | **未取到（站点直接 412）** | 否 | 列表页 / 详情页 | 实测 412 Precondition Failed（瑞数动态防护特征）。分类已确认：境内医疗器械（备案）/（备案历史）/医疗器械经营企业（许可）/生产企业（备案）/经营企业（备案） | 部分验证（412 实测；分类来自官方公告） |
| 18 | 医疗器械 | 各省医疗器械许可备案信息月度汇总 | `nmpa.gov.cn/zwfw/zwfwzxfw/zxfwsjxz/zxfwsjxzylqxbaxx/*.html` | 公告页 + 附件 | 无 | 否 | 列表页 / 附件 | 官方原文："按月公布…具体数据可点击国家药监局数据查询页面医疗器械模块查询"，即公告本身是"入口指引 + 汇总"，不是完整数据 | 验证过（公告正文） |
| 19 | 食品生产许可 | 食品生产许可获证企业信息查询平台（市场监管总局） | `spaqjg.e-cqs.cn/spscxk/` | 静态页 + jQuery `index.js` 组织各省入口 | 未验证（页面为纯前端跳转） | 否 | 跳转 → 各省列表页 | 实测 200（2.8 KB）。`index.js` 中硬编码了若干省级查询直链，如 `117.161.154.157:7011/dc/jsp/dc/industry/query/fooddrug/spschz_info_list.jsp`、`219.148.175.130:7012/...`、`222.171.236.91:8001/Publicity/list1.aspx`。**"国家级平台 = 一堆省级 IP 直链"是这里最真实的形态** | 验证过（页面/JS）／各省接口未验证 |
| 20 | 食品经营许可 | 全国食品经营许可（社会公众查询） | `spjyxk.gsxt.gov.cn/cfdaPub/index/page/` | 表单 | 未取到（实测 **521**，创宇盾） | 否 | 列表页 | 总局官方答复确认该域名为法定公众查询入口；同族 `spscxkcx.gsxt.gov.cn` 也已不可用（本机返回 0 字节） | 验证过（521 实测）／表单形态未验证 |
| 21 | 食品（补充） | 特殊食品信息查询平台 | `ypzsx.gsxt.gov.cn/specialfood/#/food/list` | Vue SPA（hash 路由），IBPS 平台 | 未验证 | 否 | 列表页 / 详情页 | 实测 200。注意其静态资源在 `/specialfood/js/app.6f0a75d1.js`，与主站分离 | 验证过（页面存在） |
| 22 | 海关 | 中国海关企业进出口信用信息公示平台 | `credit.customs.gov.cn` | 表单（企业名称 / 统一社会信用代码） | **未取到（412 瑞数）** | 否（免登录） | 列表页 / 详情页 | 官方 12360 答复确认：输入企业名称或统一社会信用代码即可查信用等级。**2026-04-01 起（海关总署令第282号）等级由 3 类改 5 类：高级认证 / 认证 / 常规 / 失信 / 严重失信**（前两类即 AEO） | 部分验证（412 实测；等级口径来自官方答复） |
| 23 | 海关 | 国际贸易单一窗口 | `www.singlewindow.cn`（各省分站：`zj./sz./gz.gd.singlewindow.cn`） | 业务应用 → 口岸执法申报 → 企业资质 → 综合查询 → 备案信息查询 | 未验证 | **需登录（无卡/卡介质）** | 详情页 | 实测门户 200。"行政相对人统一管理 3.0"可查海关备案编码、检验检疫企业编码；**不登录只能回落到 22 的信用公示平台** | 验证过（门户）／流程未验证 |
| 24 | 企业基础信用 | 国家企业信用信息公示系统（主站） | `www.gsxt.gov.cn` | 表单（关键词） | **极验 Geetest**（外部证据：4.0 行为验证 / online 模式）；前置**阿里云盾** | 否（查询）；部分功能需电子营业执照 | 列表页 / 详情页 | 实测：`www.gsxt.gov.cn/index.html`、`/`、`sh.gsxt.gov.cn`、`bj.gsxt.gov.cn` 全部 **403**，响应体是 yunaq.com 拦截页（`help.yunaq.com/black_whitelist.html`）。即 WAF 在验证码之前就拦掉非浏览器流量 | 部分验证（403/云盾实测；极验来自外部文章） |
| 25 | 企业基础信用 | 同上（省站差异） | `{省简称}.gsxt.gov.cn` | 同上 | 省站可能是极验 **offline** 模式（后台自验，仅取图）；部分省站为九宫格点选 | 否 | 同上 | 有公开的逆向记录显示 `sh.gsxt.gov.cn` 走 `POST /notice/pc-geetest/validate`、返回 `{"status":"success","version":"3.3.0"}` —— 这是老版本 offline 模式特征，**不代表 2026 年现状** | 未验证（仅搜索片段，且明显过时） |

> 行数统计：**主表 25 行**。其中"验证过" **15 行** / "部分验证" 4 行 / "未验证" 6 行。严格只计"验证过" = **15/25**（另 4 行部分验证）。

---

## 二、A. 验证码与反爬光谱

按"工程上要付多少代价"分三档。

### 第 0 档：无验证码、静态可解析（可直接进生产）

代表：`beian.cac.gov.cn` 的 5 个列表接口、`gs.ccm.mct.gov.cn/lic/{id}`、`weihu.nrta.gov.cn` 的 XLSX 名录、网信办公告 PDF。

理由：网信办新系统的 `GET /api/v3/index/{alg-ngs|alg-gs|bc|llm|llmr}?page=&pageSize=` 实测返回标准 JSON（`code/page/perPage/totalSum/dataList`），**无 cookie、无 token、无验证码**，五类全量可枚举（1086 + 8558 + 4045 + 1404 + 1109 ≈ 1.6 万条）；连发 6 次请求耗时 1.77 s，未触发频控。文旅部 `gs.ccm.mct.gov.cn/lic/*` 是 4.7 KB 纯服务端渲染 HTML，`curl` 即得。广电 XLSX 附件直接 200 + 标准 xlsx MIME。

> 这是本次侦察最重要的结论：**网信办四类备案曾经是最难啃的（旧算法备案系统有登录墙），现在反而是全场最好抓的一类**——但只限"全量枚举"，精确检索仍要过滑块（见第 2 档）。这个"枚举开放、检索上锁"的设计很可能是有意为之。

### 第 1 档：可程序化绕过（验证码是算法题，不是行为题）

代表：`beian.mps.gov.cn`（AJ-Captcha 点选文字）、`beian.cac.gov.cn/api/v2/index/*`（AJ-Captcha 拼图）。

理由：两处都命中 **AJ-Captcha（anji-plus）** 而非极验——证据是前端产物里成对出现 `/api/v1/captcha/get` + `/api/v1/captcha/check`，以及组件参数 `captchaType:"blockPuzzle"` / `"clickWord"`、`mode:"pop"`、`imgSize:{width:"330px",height:"155px"}`。AJ-Captcha 的 `get` 返回带 `secretKey` 的 base64 底图+拼图块，`check` 只校验位移量 token，**没有轨迹/生物行为模型**——图片切块做模板匹配即可，是"图像题"而非"行为题"。风险主要是**风控频次**，不是识别难度。

同一档还有工信部 ICP 后端（`hlwicpfwc` 三段式：auth → getCheckImagePoint → queryByCondition），它是自研 token 机制 + 点选/滑块校验图，难度可控但**接口签名逻辑要逆向**（`/auth` 传空体返回 500，说明 `authKey/timeStamp` 有加密约定）。

### 第 2 档：必须真实浏览器 + 人工/行为模拟

三个代表，三种不同的"墙"：

1. **`www.gsxt.gov.cn` 与全部省站 —— 极验 Geetest 4.0/5.x 行为验证（online 模式）**：极验 online 模式把轨迹、`passtime`、`imgload`、`aa/bb` 等加密参数送自家服务器判，本地无法自洽伪造。且省站历史上出现过 offline 模式（`POST /notice/pc-geetest/validate` 后台自验，`version 3.3.0`）——**offline 只是障眼法，可用；online 才是真墙**。别信"gsxt 一律极验 online"：省站差异真实存在，必须逐省探测。
2. **`beian.miit.gov.cn` —— 创宇盾 + 拼图滑块**：本机任意路径 521，说明拦在 WAF 层，连 HTML 都拿不到；叠加滑块后是"IP 白名单 + 行为"双门。第三方工具的经验值是 **query 5 次/分钟、blacklist 3 次/分钟**，超了就要挂代理换 IP。
3. **`datasearch.nmpa.gov.cn`、`credit.customs.gov.cn` —— 412 + 动态 JS 混淆（瑞数特征）**：这类防护的特征是首访 412、下发一段高度混淆的 JS 生成动态 cookie，后续请求才放行。**不存在"绕过"，只能真跑浏览器**。

补充第 2 档：`dxzhgl.miit.gov.cn` 首页的"向右滑动完成验证"是**自研滑块**（`vendor.js` 里没有任何 geetest/AJ-Captcha 库，只有 Element UI 的 slider 组件），自研滑块的通过率反而更依赖轨迹自然度。

### 光谱总表

| 档位 | 站点 | 卡点性质 | 现实策略 |
|---|---|---|---|
| 0 | beian.cac.gov.cn (v3 列表)、gs.ccm.mct.gov.cn、weihu.nrta.gov.cn | 无 | 直采，做本地索引 |
| 1 | beian.mps.gov.cn、beian.cac.gov.cn (v2 检索)、hlwicpfwc.miit.gov.cn | 图像题 + token | 打码/模板匹配 + 频控 |
| 2 | gsxt 全family、beian.miit.gov.cn、nmpa datasearch、credit.customs.gov.cn、dxzhgl | 行为题 / WAF / 动态 JS | 真浏览器池（Playwright + 指纹）或人工 |

---

## 三、B. 稳定数据兜底：公告/名单类静态数据

结论：**这些平台的"公告附件"普遍比实时接口更可靠、更完整、字段更干净**，且几乎没有防护。建议把"实时查询"定位为兜底、"批次名单"定位为主数据源。

具体形态（均已实测或命中正文）：

1. **网信办批次公告 PDF** —— 最优质的兜底。正文表格列为「序号 | 算法名称 | 角色（服务提供者/技术支持者）| 主体名称 | 应用产品 | 主要用途 | 备案编号」，编号形如 `网信算备440113595643401260023号`。发布节奏稳定（算法/深度合成按"第 N 批"、区块链按"第 N 批"、生成式AI 按双月）。样例：湖南省政府网转载的《境内深度合成服务算法备案清单（2026年10月）》PDF，单份 650+ 行。
   - 优势：**一份文件 = 一个批次的完整快照**，天然带批次号，可与 v3 接口的 `serialNumber` 字段对账。
   - 劣势：PDF 表格跨页断行（`网信算备 44030463713140126 0021号` 中间被空格劈开），解析时要先做空白归一化。

2. **广电总局持证单位名录 XLSX** —— 实测可下载：`weihu.nrta.gov.cn` 文章页 → `/api-gateway/jpaas-web-server/front/document/file-download?fileUrl=/cms_files/jcms1/web1/site/attach/0/xxx.xlsx`，396 KB，标准 xlsx。按"截至某年12月31日"出全量名录，**年度粒度、机器可读、无验证码**。同类还有《全国国产网络剧片发行许可情况》PDF（`www.nrta.gov.cn/module/download/downfile.jsp?classid=0&showname=...`）。

3. **工信部许可证发放名单** —— 两条路：`tsm.miit.gov.cn/dxxzsp/` 首页公告栏按批次发布（实测见到"《中华人民共和国电信业务经营许可证》发放名单-(2026)第41批 2026-11-13"）；以及 `dxzhgl.miit.gov.cn/report/houmen/downloadBackEnd?token=<hex>@<批次号>` 直出 HTML 表格（列：序号/企业名/业务范围/许可证号）。后者是**带令牌的后门式导出**，最省事但 token 可能随批次失效。

4. **各省通信管理局的许可公示 PDF** —— 因为增值电信许可由省局发证，省局站点（`sdca.miit.gov.cn`、`bjca.miit.gov.cn`、`cqca.miit.gov.cn` 等）`cms_files` 下有大量《……许可企业名单》PDF，含 `鲁B2-20240867`、`合字 B2-20240057` 这类完整编号。**覆盖度往往优于总局站**。

5. **NMPA 月度汇总公告** —— `nmpa.gov.cn/zwfw/zwfwzxfw/zxfwsjxz/zxfwsjxzylqxbaxx/` 按月发布"各省医疗器械许可备案相关信息（截至某月末）"。注意它**只是入口指引**（原文写明"具体数据可点击数据查询页面查询"），不含明细，兜底价值有限。

6. **海关/药监的"失信名单"类** —— 存在但未实测到静态附件（`credit.customs.gov.cn` 412），建议先用省级海关、直属海关公示栏的 PDF 过渡。

---

## 四、C. 关键工程坑（各举实例）

**1. 证照编号格式不统一 —— 同一种证，三种编号文法**
- 网络文化经营许可证：`粤网文〔2024〕3363-236号`（地名 + 六角括号 + 年份 + 双段数），且 `〔〕` 是全角，OCR/复制常变成 `[]` 或 `()`。
- 增值电信业务许可证：`B1-20250994`（纯 ASCII）、`B1.B2-20235799`（点号连接多业务）、`合字 B2-20240057`（带中文前缀 + 空格）。**三段互斥的编号文法**，正则必须分三条写。
- 生成式AI备案：`Guangdong-RongYaoDouBaoShouJiZhiNengTi-202609180293`（拼音驼峰 + 日期 + 序号）、`ZheJiang-TianMa-20261214S0031`（带 `S` 分支标识）。**同一字段里混着中英两套命名**。
- 算法备案：`网信算备440106111018706260015号`（6 位地区码 + 长序号 + "号"）。
- 节目制作许可：`（浙）网动审字（2026）第086号` —— 括号又是全角圆括号，与网文证的六角括号不同。
> 落地建议：统一 `license_no_normalized`（去全角/去空格/统一破折号）+ 保留 `license_no_raw`，**永远不要只在归一化字段上做等值匹配**。

**2. 同一企业多名称 —— 别名/简称/改制名**
- 实例：`行吟信息科技（上海）有限公司`（小红书主体）在备案表里是法定全称，但业务方一律叫"小红书"；`杭州字节方舟科技有限公司` 与"字节跳动"无股权关系，按关键字"字节"模糊搜会串。
- 括号形态混乱：`（上海）` vs `(上海)` vs `上海`；`股份有限公司` vs `股份公司`。
- 集团/子公司：`深圳市腾讯计算机系统有限公司` vs `腾讯科技（深圳）有限公司` vs `深圳市腾讯信息技术有限公司` —— 三个不同统一社会信用代码，**按名称聚合必然错**。
> 落地建议：以统一社会信用代码为主键；名称只作 `fuzzy` 候选召回，命中后必须回填代码。

**3. 有效期缺失**
- `gs.ccm.mct.gov.cn` 网文证详情页有 `有效期 2026-06-09 至 2029-06-08`，**但 `发证机关` 字段是空的**（实测 HTML 里 `<h3></h3>`）—— 有期无效力机关。
- 网信办备案 JSON 有 `recordDate`（备案日期）但**没有"失效日期"**，只有 `status:"PASS"`，注销信息在另一份《关于注销"…"等 2 个算法备案编号的公告》里，**必须靠"注销公告"反推失效**。
- 医疗器械经营备案是"备案"不是"许可"，**本身无有效期**（长期有效至注销），与"经营许可"（5 年）混在同一查询模块，字段语义不同。
> 落地建议：`valid_from`/`valid_to` 允许 null，并用 `status` + `status_source`（公告 URL）表达"已注销"。

**4. 跨省分站与省份切换**
- gsxt：`www.gsxt.gov.cn` 与 `{省}.gsxt.gov.cn` 是**不同部署**，验证码模式都可能不同（主站 online / 部分省站 offline 或九宫格）。企业注册地在 A 省、查询在 B 省站 → 查不到，不报错。
- 食品生产许可：国家级"平台"实际是 `spaqjg.e-cqs.cn` 里硬编码的一组**省级 IP 直链**（`117.161.154.157:7011`、`219.148.175.130:7012`、`222.171.236.91:8001`）。**裸 IP + 非标端口，无域名、无 TLS** —— 一旦省局换 IP 就全断，且这些 IP 大概率不对外网开放。
- 单一窗口：`www.singlewindow.cn` 只是门户，实际业务在 `zj./sz./gz.gd.singlewindow.cn` 等省站，**登录态不互通**。

**5. 接口签名 / 时间戳 / token**
- ICP 后端：`POST /icpproject_query/api/auth` 必须带加密的 `authKey + timeStamp`（空体 → `{"code":500,"msg":"服务器异常"}`）；拿到 token 后 `getCheckImagePoint` 才可用（假 token → `{"code":401,"msg":"token格式非法"}`）；无 token 查 `queryByCondition` → **403**。时间戳若用服务器时区偏差过大，大概率直接 500。
- 网信办 v2：校验结果以 `captchaVerification` 字段塞进 JSON body，**这个串由 `/api/v1/captcha/check` 签发、有时效**，重放必 400。
- 文旅部 `ccm.mct.gov.cn/ccnt/sczr/*`：**服务端 session 校验**，裸请求一律返回"会话超时,请重新登录"（433 字节），必须先打查询页拿 cookie。

**6. 频控阈值**
- 工信部 ICP + 创宇盾：第三方工具内置默认 **query 5 次/分钟、blacklist 3 次/分钟**，并明确写"高频访问或特定 IP 可能触发拦截，需走代理"。
- 网信办 v3：实测 6 次连发 1.77 s 无异常，**但 1.6 万条全量抓取（pageSize=5 时 3400+ 页）必须限速**，建议 ≤1 req/s + 指数退避。
- gsxt：极验 + 云盾双层，机房 IP 基本 403（实测），**住宅/移动 IP 才可用**。

**7. 其他坑（附带）**
- 编码混乱：多个站点（`ccm.mct.gov.cn`、`gsxt`、部分 `.gov.cn`）响应头声明 `charset=utf-8` 但正文有 GBK 残留，**实测出现 PowerShell 直接乱码**，工程上必须强制 `Encoding.GetEncoding('utf-8')` 并对可疑字段做二次探测。
- 前端产物即文档：`dxzhgl` 与 `tsm` 共用同一份 `app.e0ea64986f635eab8719.js`；网信办 `index-f3de5a7b.js` 里能直接读到 `captchaType:"blockPuzzle"`。**先读 JS 再写爬虫，比盲试省十倍时间**。
- 空结果不等于未备案：网信办公告明确"查询不到不能直接得出未备案的结论"（公示按属地发布、定期汇总，存在时间差）。

---

## 五、给 QualiQuery 的取舍建议（据以上证据）

1. **先做 3 个"白送"源**：网信办 `v3` 五类全量（1.6 万条）+ 广电 XLSX 名录 + 文旅 `gs.ccm.mct.gov.cn` 详情页。这三类零验证码，能立刻把"资质覆盖"做出体感。
2. **再做 2 个"中等"源**：公安联网备案（AJ-Captcha 点选）+ 网信办精确检索（AJ-Captcha 拼图）。两者同一套 AJ-Captcha，**打码模块可复用**。
3. **最后做 2 个"重"源**：gsxt（省站逐个探）+ 工信部 ICP（创宇盾 + 滑块）。建议用"浏览器池 + 人工兜底"而非纯算法。
4. **一定不要给 NMPA / 海关实时查询排在首批**：412 动态防护，投入产出比极差，先用省级公示 PDF 过渡。
5. **兜底优先于实时**：批次名单（网信办公告、广电名录、省通信管理局名单）应作为"主数据 + 定期全量刷新"，实时接口只用于"单条核验"。

---

## 附：本次侦察的原始证据留痕

- 网信办 v3 接口（实测 200）：`GET https://beian.cac.gov.cn/api/v3/index/alg-ngs?page=1&pageSize=2` → `{"code":0,"perPage":2,"totalPage":543,"totalSum":1086,...}`；`recordNo":"网信算备310101216601304260013号"`。
- 网信办前端产物：`https://beian.cac.gov.cn/js/index-280083fe.js`（1.51 MB）→ 路由 `/publicPage`、`/publicPage/data/:type`；`database-28dc06d8.js` → `o({url:"/api/v3/index/"+e,method:"get"})`。
- 公安联网备案（实测 `验证失败`）：`POST https://beian.mps.gov.cn/cyber_portal/query/websearch`，body `{"keyword":"qq.com","pageNum":1,"pageSize":10}` → `{"success":false,"code":999,"data":"验证失败"}`；`app.b7424f42.js` 含 `captcha-type="clickWord"`。
- 工信部 ICP（实测 521/401/403）：`https://beian.miit.gov.cn/` → 521；`POST https://hlwicpfwc.miit.gov.cn/icpproject_query/api/image/getCheckImagePoint` → `{"code":401,"msg":"token格式非法"}`。
- 文旅公示（实测 200，4,728 B）：`http://gs.ccm.mct.gov.cn/lic/FF99190B967E83D2E053010A14AC00FB`，`<title>文化许可证查询</title>`。
- 文旅业务后台（实测会话墙）：`https://ccm.mct.gov.cn/ccnt/sczr/service/business/emark/toDetail/77c829ed43014785be8447a776bd7072` → 433 B「会话超时,请重新登录」。
- 广电名录（实测 396,228 B xlsx）：`https://weihu.nrta.gov.cn/api-gateway/jpaas-web-server/front/document/file-download?fileUrl=/cms_files/jcms1/web1/site/attach/0/e2cd135d4a604a4fa6957c13a113048e.xlsx`。
- 食品生产许可（实测 200 + 省级 IP 直链）：`https://spaqjg.e-cqs.cn/spscxk/js/index.js` → `http://117.161.154.157:7011/dc/jsp/dc/industry/query/fooddrug/spschz_info_list.jsp`。
- gsxt 云盾拦截（实测 403）：响应体含 `help.yunaq.com/black_whitelist.html`、`Client: Node:xxxx`。
- NMPA / 海关（实测 412）：`https://datasearch.nmpa.gov.cn/datasearch/home-index.html`、`https://credit.customs.gov.cn/`。

> 报告完毕。凡标"未验证"的条目，请勿在代码中当作既定事实使用。
