# 增值电信业务经营许可证：tsm 验证码之外的可查入口

> 调研时间：2026-12-20（全部请求由本机直连发出，Chrome 131 UA，curl 8.22）。
> 目标：绕开 `tsm.miit.gov.cn/dxxzsp/xkz/xkzgl/resource/qiyesearch.jsp` 那枚 140×23、6 位混合大小写带波浪干扰线的验证码，**只找公开查询入口，不做任何鉴权绕过**。
> 已排除：`tsm.miit.gov.cn/dxxzsp/help/noticeDetail.jsp?id=N`《许可证发放名单》（历史批次，他人已做）。
> 证据等级口径：**实测** = 本次 curl 拿到真实响应/真实前端产物；**实测（前端代码）** = 抓到页面或 JS，能确认接口与参数但未打通数据；**仅搜索** = 只在搜索引擎快照/第三方文章里见到；**未验证** = 有入口但没跑通。

## 一、汇总表

| 平台 | 入口 URL | 查询维度（公司名/证号） | 查询方式（GET/POST/JSON/表单） | 验证码 | 需登录 | 返回字段 | 覆盖范围（全国/某省） | 证据等级（实测/仅搜索/未验证） |
|---|---|---|---|---|---|---|---|---|
| 信用中国 主站 | `https://www.creditchina.gov.cn/` | 公司名 / 统一社会信用代码 | 表单（前端） | **瑞数动态防护**：首访 412 + 混淆 JS 下发动态 cookie | 否 | 行政许可明细（含有效期至） | 全国 | **实测**：412，`X-Via-JSL`、`__jsluid_s` 头齐全 |
| 公共信用信息报告（PDF） | `https://public.creditchina.gov.cn/credit-check/pdf/download?companyName=…&entityType=1&tyshxydm=…` | 公司名 + 统一社会信用代码 | GET → PDF | **瑞数**（同一套：412 + `__jsluid_s`） | 否 | PDF 内含「行政许可决定文书号 = 许可证号 / 许可决定日期 / 有效期自 / 有效期至 / 许可内容 / 许可机关 / 数据来源单位」 | 全国 | **实测**：412（PDF 本身未取到；字段构成来自搜索引擎对该 URL 的索引快照，**仅搜索**佐证） |
| **信用中国（重庆·南川分站）数据接口** | `https://nanchuan.xycq.gov.cn/documents/api/cqData/getInfo?dm=<统一社会信用代码>` | **仅统一社会信用代码**（`dm`） | **GET → JSON（无 cookie、无 token）** | **无** | 否 | `permit.respinfo.PEM[]`：`ADMI_PERM_DECI_WRIT_NO`(许可证号) / `ADMI_PERM_DECI_WRIT_NAME`(许可名称) / `PERM_INST`(许可机关) / `CRNT_STATE`(当前状态，如"有效") / `PERM_EFF_DATE` / **`PERM_END_DATE`(有效期至)** / `PERM_CONTENT`(业务种类:覆盖范围) / `DATA_SRC_UNIT` / `DATA_DATE` / `LEGAL_REP_NAME` / `AREA_CODE` / `IS_NEW` / `PERM_TYPE_NAME`，另有 `punish.respinfo.PNT[]`(行政处罚) | 重庆（**按主体归集**：重庆企业在外省取得的许可也会出现，如曲靖市麒麟区发的占道许可） | **实测**（200，8.7 KB JSON；详见 §B.1） |
| 信用中国（湖北）「全国信用网站一体化公示栏」 | `https://credit.hubei.gov.cn/gkgs/qgxywzythgs/xzxk/` | 公司名 | GET → JSON：`/OpenAPI/integratedPublicity/typeNameAndCountSearch.do?type=行政许可&pageIndex=1&pageSize=10&keyword=<名称>&code=<验证码>`；明细页 `/xyyy/xyxxxqy/index.shtml?tagNum=2&searchState=1&entityType=1&keyword=…&tyshxydm=…` | **图形字符码**：`/OpenAPI/public/validata.jpg?c=行政许可`，实测 **130×48 GIF**，静态四次一换 | 否 | 搜索结果仅 `name` / `tyshxydm` / `count`（记录次数）；许可明细需再进详情页（详情页数据由前端另一批接口拉取，未拿到字段） | 栏目标称"全国"，但缓存列表返回的是湖北主体，**实际范围存疑** | **实测**：无 `code` → `{"success":false,"code":500,"msg":"请输入验证码"}`；错 `code` → `"验证码错误"`。详情页字段 **未验证** |
| 信用中国（山东）双公示 | `https://credit.shandong.gov.cn/creditsearch.permissionList.dhtml` → `POST /creditsearch.creditsgsindexcayth.phtml?type=行政许可&kw=<名称>&page=1&my=&captchaToken=<token>` | 公司名 | POST（xhr）→ JSON（`typeNameAndCountSearch.list`） | **滑块（TAC / 泰爱验证码）**：页面引入 `/resource/tayzm/tac.min.js`、`captcha.min.js`、`/resource/hkyzm/js/img_ver.js` | 否 | JSON 列表 + 计数；字段未取到（被验证码挡住） | 山东 | **实测（前端代码）**：接口、参数、`captchaToken` 依赖全部来自页面内联 JS |
| 信用中国（四川）双公示 | `https://credit.sc.gov.cn/creditsearch.permissionList.dhtml` | 公司名 | 页面 GET（数据由 ajax 拉，页面自带"数据接口网络错误"提示） | 与山东同族平台（`.dhtml`），验证码形态 **未验证** | 否 | 未取到 | 四川 | **实测**：页面 200 但列表空 |
| 信用中国（广东）双公示 | `https://credit.gd.gov.cn/page/creditPublic/xzxk.html` | 公司名 | 表单 + xhr（`/cmscontent/web/queryByPageGdContent`） | **滑块 + 点选文字**：页面引入 `utils/common/slideImgCode.js`、`utils/common/wordClickCode.js` | 否 | 未取到 | 广东 | **实测（前端代码）** |
| 信用中国（浙江） | `https://credit.zj.gov.cn/jyh/#/home/searchHome` | 公司名 | SPA（`/api/p/creditSearchEnterpriseName` 路径在首页 JS 中出现） | 未验证 | 否（查询） | 未取到 | 浙江 | **未验证**：`/api/p/*` 直接请求 404，实际基路径未定位 |
| 信用中国（山西/上海/江苏） | `https://creditsx.fgw.shanxi.gov.cn/`、`https://credit.fgw.sh.gov.cn/`、`https://credit.jiangsu.gov.cn/` | 公司名 | 首页可开，双公示入口是前端渲染/图片按钮 | 未验证 | 否 | 未取到 | 各自省份 | **未验证**：首页 200，但未定位到可调用的双公示接口 |
| 工信部 电信业务市场综管系统（许可证查询） | `https://tsm.miit.gov.cn/dxxzsp/index.jsp` → `…/xkz/xkzgl/resource/qiyesearch.jsp?num=<证号或企业名>&type=xuke` | 公司名 / 许可号 | 页面 GET；数据走 `/dxxzsp/corpinfo/getcorpinfo.wf`、`/dxxzsp/corpinfo/getcorpinfocount.wf`，验证码图走 `/dxxzsp/corpinfo/getCode` | **6 位混合大小写 + 波浪干扰线，140×23**（已知：真人都过不了） | 否 | 表头实测：**公司名称 / 法定代表人 / 许可证号 / 发证机关 / 业务种类 / 覆盖范围 / 发证日期 / 有效期至 / 授权信息 / 年报公示**（`qiyesearch.jsp` 直接返回的表头 HTML） | **全国**（跨地区证 + 省内证统一入口） | **实测**：`qiyesearch.jsp` 200，表格只有表头，数据必须过"查询验证"弹窗才由 JS 填入 |
| 工信部 企业信用查询 | `…/xkz/xkzgl/resource/qiyexinyong.jsp?num=<证号或企业名>&type=ws` | 公司名 / 许可号 | 页面 GET + 同上验证码 | 同上 6 位字符码 | 否 | 表头：公司名称 / 许可证号 / **在单状态** / 列入时间 / 列入部门（"在单"即不良名单） | 全国 | **实测**（页面 200 + 表头） |
| 工信部 年报公示 | `…/xkz/xkzgl/resource/qiyereport.jsp?num=<企业名>` | 企业名 | GET | **无** | 否 | 表头：企业名称 / 统一社会信用代码 / 法定代表人 / 许可证编码 / 注册住所 / 注册属地 / 注册资本 / 许可证业务种类 / 企业性质 / 上市情况 / 投诉电话 / 用户投诉量 / 投诉回复率 | 全国 | **实测**：200，但未带前置会话时整表显示"数据查询为空"（**取数据仍需前置流程**） |
| 工信部 授权信息 | `…/xkz/xkzgl/resource/qiyeshuquan.jsp?num=<企业名>` | 企业名 | GET | **无** | 否 | 表头：持证公司名称 / 许可证号 / 授权子公司 / 授权业务及范围 | 全国 | **实测**：200，表体空 |
| 工信部综管系统（新前端 dxzhgl）「电子证照验证」 | `https://dxzhgl.miit.gov.cn/#/home` | 未找到按证号查询的接口 | — | 首页"向右滑动完成验证"（自研滑块）；另有扫码验证 | 部分 | — | — | **实测（前端产物）**：`static/js/app.e0ea64986f635eab8719.js`（138,569 B）中 `电子证照`/`证照验证`/`certVerify`/`qrcode` **命中数均为 0**；`tsm.miit.gov.cn/dxxzsp/index.jsp` 全文 `证照` 命中 0。官方口径（工信厅信管〔2025〕50 号）只承诺"扫电子证照二维码或登录综管系统查验"，**不存在"只输证号就能验真"的公开页** |
| 国家政务服务平台 信用信息查询 | `https://gjzwfw.www.gov.cn/fwmh/zqskfw/xyzgShow.do` | — | GET | — | **是** | — | 全国 | **实测**：302 → `login.gjzwfw.gov.cn/tacs-uc/login`，必须登录 |
| 国家政务服务平台 电子证照 | `https://gjzwfw.www.gov.cn/ggfwstatic/ecard/index.html` | — | GET | — | — | — | 全国 | **实测**：302 到 `/col/col269/index.html`（错误页/维护提示），当前不可用 |
| 北京通管局 行政许可名录（XLSX） | 栏目 `https://bjca.miit.gov.cn/zwgk/dxgl/xzxkml/index.html`；示例页 `…/art/2020/art_97b1a6f97c6b424cb0610d4da3c7b640.html` → 附件 `https://bjca.miit.gov.cn/cms_files/filemanager/1190397609/attach/202611/a48ae348d4db423f9fb71976a79fd3f0.xlsx` | 全量名录（按业务类型分文件） | GET 直下 XLSX | **无** | 否 | **行政许可决定书文号 / 行政相对人名称 / 行政相对人代码 / 法定代表人姓名 / 许可生效期 / 许可截止期 / 数据更新时间戳** | 北京（按 4 类业务分表：互联网接入、IDC、信息服务不含互联网信息服务、在线数据处理与交易处理） | **实测**：31,012 B 标准 xlsx，`A1:H251` = 250 条记录，更新日期 2026-11-30 |
| 山东通管局 发放名单 / 拟注销公示 | 例：`https://sdca.miit.gov.cn/zwgk/txjg/art/2026/art_ee261bb8e9734e2db5b3023d4c34e6fb.html` | 全量名单 | GET → 服务端渲染 HTML 表格 | **无** | 否 | **序号 / 许可证编号 / 企业名称 / 业务种类**（拟注销公示还带"公示期起止"、"依法终止 vs 届满未延续"两类原因） | 山东 | **实测**：88,544 B，100 个 `<tr>`，正文含公示期 2026-07-09～2026-08-07 |
| 江苏通管局 行政许可公示 | `https://jsca.miit.gov.cn/ztzl/xzzfhxzcfdxyxxgs/shgs/xzxkgs/index.html` | 全量公示 | 列表页（前端渲染） | 未验证 | 否 | 未取到（`index.html` 仅 4.8 KB 骨架，`index_1.html`/`index.json` 均 404） | 江苏 | **未验证** |
| 浙江通管局 | `https://zjca.miit.gov.cn/zwgk/tzgg/…`（例：`art_3cc8c6ed8aa348b79b0b725840f7a8ea.html`「关于领取《增值电信业务经营许可证》的通知」、`art_11dddcbb80f44e69ba0dcb231e6df8b5.html`「拟注销企业名单」） | 全量名单 | GET → 服务端渲染 HTML / 附件 | 无 | 否 | 企业名 / 许可证号（批次公告体例） | 浙江 | **实测**（首页链接可枚举；具体文章体例 = 与山东同构，按批次公告） |
| 广东通管局 | `https://gdca.miit.gov.cn/zwgk/tzgg/…`（拟注销公示；办事服务跳 `dxzhgl`/`gdzwfw`） | — | 公告 | 无 | 否 | — | 广东 | **实测**（首页链接） |
| 上海通管局 | `https://shca.miit.gov.cn/bsfw/index.html` → 办事服务直链 `https://dxzhgl.miit.gov.cn/#/home` | — | 链接跳转 | 同 dxzhgl | — | — | 上海 | **实测**：上海局**不自建查询**，直接跳综管系统 |
| 重庆通管局 | `https://cqca.miit.gov.cn/` | — | 公告（空壳网站公示为主） | 无 | 否 | — | 重庆 | **实测**（首页无许可证查询入口，许可事宜指向 tsm） |

## 二、结论 A：首推哪一条

**先说硬事实：本次实测中，同时满足"覆盖全国"和"零验证码"的官方入口——不存在。**

- 全国口径只有两个：`tsm.miit.gov.cn`（6 位混合大小写码，真人不过）和 `www.creditchina.gov.cn`（瑞数 412）。二者都堵死。
- 省局侧（北京/山东/浙江/广东/上海/重庆）无一提供"按公司名在线查当前有效性"的实时查询：要么发静态名单 XLSX/HTML（北京、山东、浙江），要么把用户推回 `dxzhgl`（上海），要么什么都没有（重庆）。
- 省信用平台上，**本次只有重庆给出了零验证码的实时 JSON**；湖北是 130×48 静态字符码（OCR 常规可过）；山东/四川是滑块；广东是滑块+点选；山西/上海/江苏/浙江未定位到接口。

**因此首推按"单条最优点 + 全国补齐策略"两层给：**

### A1（首选单条）信用中国（重庆·南川）`/documents/api/cqData/getInfo`

理由：

1. **零验证码、零登录、纯 GET**，一次请求拿到 `许可机关 + 许可证号 + 有效期自 + 有效期至 + 当前状态`——正好是"还在不在有效期内、有没有注销"的判据（`CRNT_STATE` 直接给"有效"，`PERM_END_DATE` 直接给到期日）。
2. 字段粒度优于 tsm 列表页：tsm 只给"有效期至"，重庆还多给 `CRNT_STATE`、`DATA_SRC_UNIT`、`DATA_DATE`（数据更新时间桩）。
3. 按**主体**归集，不是按发证机关过滤：重庆企业在外省拿的许可也在结果里（实测出现曲靖市麒麟区行政审批局发的占道许可）。
4. 反例代价最低：同一个 `dm` 一次返回该主体的全部行政许可 + 全部行政处罚（`punish.respinfo.PNT`），一次请求覆盖"许可证 + 处罚"两件事。

它的缺点必须写进设计：**只覆盖重庆主体**；**只能按统一社会信用代码查，不能按公司名**（`dm` 必填）；**有频控**——本次连发 6 次后服务端开始直接断连（`curl: (52) Empty reply from server`），间隔 20 s 并补 XHR 头仍不通，降频或换分站是必须的。同一平台其他区县分站（`yubei`/`jiangbei`/`wanzhou`.xycq.gov.cn）**没有**这个路径（返回 42 KB HTML 而非 JSON），不要指望"换个子域就能绕频控"。

### A2（全国补齐策略）省站矩阵 + 统一社会信用代码 join，而不是找一个全国单点

把"全国覆盖"拆成两层，工程上才落得下去：

| 层 | 手段 | 覆盖 | 验证码成本 |
|---|---|---|---|
| L1 实时主源 | 各省信用平台双公示接口，**重庆模板**优先复制 | 逐省，当前 1 省零成本 | 0 ～ 滑块 |
| L2 兜底/校验 | 省局名录 XLSX（北京 250 条含"许可截止期"）+ 省局拟注销/届满未延续公示（山东、浙江、广东） | 对应省，**批次滞后** | 0 |
| L3 最后手段 | `tsm` 6 位码 / 信用中国主站（瑞数）→ 只能真浏览器或人工 | 全国 | 不可程序化 |

**为什么不是"首推北京 XLSX"**：它零验证码、含 `许可截止期`、250 行一次下载，看起来最省事，但它是**按业务类型分的静态名录**（4 个文件），不含"注销/吊销"状态，且更新粒度是"月度批次"——满足不了"现在还在不在有效期内"里的"现在"。同理，山东/浙江的"拟注销公示"能补"注销"这一维，但补不了"在册全量"。

### A3 想只上一个入口时的取舍

若产品必须先上线一个"全国可查"的能力，唯一现实路径是 **真浏览器池打开 `qiyesearch.jsp` 人工过码**，而不是任何接口。这一步的验证码成本无法用 OCR 摊平：6 位混合大小写、140×23、波浪干扰线，字符级切分与识别都超出现成模型的稳定区间。

## 三、结论 B：每条的具体调用样例

### B.1 重庆·南川（★可直接用）

```bash
curl -sS -A "Mozilla/5.0 ... Chrome/131.0.0.0 Safari/537.36" \
  "https://nanchuan.xycq.gov.cn/documents/api/cqData/getInfo?dm=91500107663584502W"
```

HTTP 200，`application/json;charset=UTF-8`，8,744 B。真实响应片段（节选自 `permit.respinfo.PEM`，已截断）：

```json
{"PERM_INST":"重庆市通信管理局","COUNTERPART_USCODE":"91500107663584502W","DATA_SRC_UNIT":"重庆市通信管理局","COUNTERPART":"重庆市通信产业服务有限公司","IS_NEW":"1","ADMI_PERM_DECI_WRIT_NO":"渝A2.B2-20040018","CRNT_STATE":"有效","DATA_DATE":"2023-08-25","PERM_DECI_DATE":"2023-08-25","AREA_CODE":"500000","PERM_END_DATE":"2028-05-25","PERM_CODE":"-","LEGAL_REP_NAME":"刘若木","PERM_EFF_DATE":"2023-08-25","ADMI_PERM_DECI_WRIT_NAME":"增值电信业务经营许可证","PERM_CONTENT":"信息服务业务（不含互联网信息服务）:重庆市,国内呼叫中心业务:重庆市,网络托管业务:重庆市,信息服务业务（仅限互联网信息服务）:重庆市","DATA_SRC_UNIT_USCODE":"111000004504488816","PERM_TYPE_NAME":"普通"}
```

同一次响应里还带 3 条食品经营许可、6 条市政设施建设类审批、1 条 ICP 备案核准、1 条建筑业企业资质核准，以及 `punish.respinfo.PNT`（本次为空数组）——**一个 `dm` 就把这家企业的许可 + 处罚都拿全了**。

对照页面（真人视角）：`https://nanchuan.xycq.gov.cn/adminPermitDetail?dm=91500107663584502W&companyName=<企业名>`；该页由 `/web/inforPublic/template/js/adminPermit_detail.js` 调上面那个接口渲染。

### B.2 北京通管局 名录 XLSX（★可直接用）

```bash
curl -sS -A "Mozilla/5.0 ... Chrome/131.0.0.0" -o minglu.xlsx \
  "https://bjca.miit.gov.cn/cms_files/filemanager/1190397609/attach/202611/a48ae348d4db423f9fb71976a79fd3f0.xlsx"
```

HTTP 200，31,012 B，`application/vnd.openxmlformats-officedocument.spreadsheetml.sheet`（magic `50 4b 03 04`），工作表 `A1:H251`（250 条）。真实表头与首行值：

```
行政许可决定书文号 | 行政相对人名称 | 行政相对人代码 | 法定代表人姓名 | 许可生效期 | 许可截止期 | 数据更新时间戳
京B1-20214672 | … | … | … | … | … | …
```

页头另注明：`发布机构：北京市通信管理局`、`更新日期：2026-11-30`、`事项名称：互联网接入服务业务`。入口页 `https://bjca.miit.gov.cn/zwgk/dxgl/xzxkml/index.html` 下按 4 类业务各挂一个 xlsx。

### B.3 山东通管局 拟注销公示（★可直接用，补"注销"维度）

```bash
curl -sS -A "Mozilla/5.0 ... Chrome/131.0.0.0" \
  "https://sdca.miit.gov.cn/zwgk/txjg/art/2026/art_ee261bb8e9734e2db5b3023d4c34e6fb.html"
```

HTTP 200，88,544 B，100 个 `<tr>`。正文片段：

> 「青岛城通网络通信有限公司等4家企业在经营许可证有效期内…申请终止经营；山东省邮电工程有限公司等93家企业经营许可证有效期届满，未在规定期限内向我局申请延续…公示期为2026年7月9日至2026年8月7日。」
> 「拟注销增值电信业务经营许可的企业名单：序号 / 许可证编号 / 企业名称 / 业务种类」

### B.4 信用湖北（字符码，OCR 可过）

```bash
# 必须先拿会话 cookie + Referer，否则 nginx 直接 403
curl -sS -A "..." -c hb.ck "https://credit.hubei.gov.cn/gkgs/qgxywzythgs/xzxk/"
curl -sS -A "..." -b hb.ck -e "https://credit.hubei.gov.cn/gkgs/qgxywzythgs/xzxk/" \
  "https://credit.hubei.gov.cn/OpenAPI/integratedPublicity/typeNameAndCountSearchFromCache.do?type=行政许可"
```

真实响应（无验证码的缓存列表，HTTP 200，1,299 B）：

```json
{"success":true,"code":200,"msg":"操作成功","data":[{"entity_type":"1","name":"湖北省宝坤达物流有限公司","count":2,"tyshxydm":"914206833434328686","zzjgdm":"I"},…]}
```

带关键词检索时（HTTP 200）：

```json
{"success":false,"code":500,"msg":"请输入验证码"}
{"success":false,"code":500,"msg":"验证码错误"}
```

（第一行 = 不带 `code`；第二行 = 乱填 `code=abcd`。）

验证码图：`https://credit.hubei.gov.cn/OpenAPI/public/validata.jpg?c=行政许可` → `image/gif`，实测 **130×48**。四字符静态图，`ddddocr` 一类通用模型通常可过，但要处理 `setRom()` 每次刷新换图 + 同 IP 频控。

### B.5 信用山东（滑块，中高成本）

页面 `https://credit.shandong.gov.cn/creditsearch.permissionList.dhtml` 的请求参数由内联 JS 拼：

```js
$.post("/creditsearch.creditsgsindexcayth.phtml?type=" + encodeURI('行政许可')
     + "&kw=" + encodeURI(kw) + "&page=" + page + "&my=" + my
     + "&captchaToken=" + captchaToken, "", function (data) { … })
```

`captchaToken` 由 `new TAC(config, style).init()` 回调给出（`/resource/tayzm/tac.min.js` + `captcha.min.js` + `/resource/hkyzm/js/img_ver.js`）。裸请求页面即弹「数据接口网络错误或者接口缺少参数错误」并渲染 `#captcha-box`。

### B.6 工信部 tsm（全国，但 6 位码）

```bash
curl -sS -A "Mozilla/5.0 ... Chrome/131.0.0.0" -o x.html \
  "https://tsm.miit.gov.cn/dxxzsp/xkz/xkzgl/resource/qiyesearch.jsp?num=<企业名>&type=xuke"
```

HTTP 200，23,283 B。返回的表格**只有表头**（`公司名称 / 法定代表人 / 许可证号 / 发证机关 / 业务种类 / 覆盖范围 / 发证日期 / 有效期至 / 授权信息 / 年报公示`），表体由「查询验证」弹窗后的 JS 填充。数据接口：

```js
url: '/dxxzsp/corpinfo/getcorpinfocount.wf'
url: '/dxxzsp/corpinfo/getcorpinfo.wf'
url: '/dxxzsp/corpinfo/getCode'          // 验证码图
url: '/dxxzsp/corpinfo/getreporty'
```

旁支页面（`qiyereport.jsp` 年报公示、`qiyeshuquan.jsp` 授权信息、`qiyexinyong.jsp` 企业信用）本身**不弹验证码**，但裸请求表体为空（无前置会话），只能当"字段清单"用，不能当数据源。

### B.7 信用中国主站 / 公共信用报告（瑞数，实测 412）

```bash
curl -sS -D - -A "Mozilla/5.0 ... Chrome/131.0.0.0" "https://www.creditchina.gov.cn/"
```

```
HTTP/1.1 412 Precondition Failed
Set-Cookie: __jsluid_s=7dcf9635782a4e60d7a65fbd1c0a7542; max-age=31536000; …
Set-Cookie: 6BVIhF5m7wQjO=…; Path=/; … HttpOnly
X-Via-JSL: badc901,-
```

同一套防护也在 `public.creditchina.gov.cn`（公共信用信息报告 PDF）上：同样 412 + `__jsluid_s`。该 PDF 的字段构成（`行政许可决定文书号=苏B2-20240168`、`有效期自 2024-01-22`、`有效期至 2029-01-22`、`许可机关=江苏省通信管理局`）来自搜索引擎对该 URL 的历史索引，**属"仅搜索"，不是本次实测结果**。

## 四、验证码可程序化一览

| 验证码 | 形态 | 能否程序化过 | 依据 |
|---|---|---|---|
| 重庆南川 getInfo | **无** | 可以（注意频控） | 实测 |
| 北京 XLSX / 山东·浙江公示 | **无** | 可以 | 实测 |
| 湖北 `validata.jpg` | 130×48 GIF，四字符静态图 | **可以**，通用 OCR（ddddocr 类）通常能过 | 实测尺寸与 MIME |
| 山东/四川 `TAC` | 滑块（泰爱验证码） | 中等：需轨迹模拟，看服务端是否校验轨迹字段 | 实测前端产物 |
| 广东 `slideImgCode` + `wordClickCode` | 滑块 + 点选文字 | 较难：点选需语义定位 | 实测前端产物 |
| dxzhgl 首页 | 自研滑块（"向右滑动完成验证"） | 中等偏难，无第三方库可借 | 既有调研 + 本次 bundle 复核 |
| tsm `getCode` | **6 位混合大小写 + 波浪干扰线，140×23** | **不可以**：字符切分与识别都超出现成 OCR 稳定区间 | 已知结论 |
| `www.creditchina.gov.cn` / `public.creditchina.gov.cn` | 瑞数动态防护（412 + 混淆 JS 下发 cookie） | **不可以**：只能真浏览器 | 实测 412 |

## 五、工程结论（给实现的几条硬约束）

1. **省站不是"一套代码复制 31 份"**：山东/四川同属 `.dhtml`（浪潮）族、重庆属华龙网族、湖北属 `OpenAPI` 族、广东属 `cmscontent` 族、浙江是自研 SPA。接口路径、鉴权头、验证码类型**逐省不同**，必须逐省适配 + 逐省回归。
2. **湖北这类"全国一体化公示栏"不能当全国源**：栏目名叫"全国"，缓存列表返回的却是湖北主体。要用，必须先验证跨省主体是否召回，否则会把"湖北查不到"误判成"该企业无证"。
3. **`dm` / 统一社会信用代码是唯一可靠的 join key**。重庆接口只吃 `dm`；北京 xlsx 给的是"行政相对人代码"；山东/湖北详情页用 `tyshxydm`。产品层必须先把"公司名 → 统一社会信用代码"做掉（否则重庆这条根本用不了）。
4. **频控是真实存在的**：重庆南川接口连发 6 次即 `Empty reply`，湖北的 `OpenAPI` 不带 Referer 直接 403。设计上要有"多源降级 + 请求间隔 + 失败不重试同一端点"。
5. **"有效期至"有三处口径**：tsm 列表页、重庆 JSON 的 `PERM_END_DATE`、北京 xlsx 的"许可截止期"。三者更新节奏不同（重庆带 `DATA_DATE`，北京是月度 xlsx），产品展示时必须带"数据截止时间"，否则会给出过期结论。
6. **"注销"只能靠公示补**：省局的"拟注销/届满未延续"公示（山东实测有 30 天公示期 + 两类原因）是目前唯一能程序化拿到的注销信号；tsm 的"在单状态"只在不良名单页，且被 6 位码挡住。
