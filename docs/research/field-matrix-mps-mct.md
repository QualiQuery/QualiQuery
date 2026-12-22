# 字段矩阵：公安（mps_beian）/ 文旅（mct_culture）/ 广电（nrta_radio_tv）

> 取证时间 2026-12-20 14:40–14:55（Asia/Shanghai）。后端 `http://127.0.0.1:8000` 实测，三家官方查询页同时抓取。
> 证据文件：`docs/research/shots/{mps,mct,nrta}-official.png`（本次新拍）；
> 机器可读抓取结果：`.probe/audit/official-pages.json`（页面文本 / th / captcha 探针）、`.probe/audit/payloads-live.json`（三家接口原始 payload）、`.probe/audit/nrta_xlsx.json`（广电名录附件表头）、`.probe/audit/mct_keys.txt`（文旅详情页字段）、`.probe/audit/mps_labels.json`（公安前端 label 常量）。

---

## 0. 一句话结论

| 家 | 官方列数 | 我们覆盖 | 官方有我们没有 |
|---|---|---|---|
| 公安 `mps_beian` | **8**（未验证，见 §1.1） | 8/8 | **0**（另有官方没有的 `webtype`） |
| 文旅 `mct_culture` | 列表 **2**；详情 **12–13**（已验证） | 5/13 | **6**：发证机关、注册资本、首次发证日期、企业类型、实际经营地址、省市区 |
| 广电 `nrta_radio_tv` | **4**（xlsx 附件表头，已验证） | 4/4 | **0**——官方名录**根本没有**发证日期/有效期列 |

⚠️ 广电的「发证日期/有效期」在假设清单里，但实测**官方不含这两列**：col35 是新闻列表页，名录正文只有一条 xlsx 附件（A1:D31318，表头在第 3 行 = 序号/机构名称/统一社会信用代码/机构许可证号）。我们 `payload.batch/as_of/published_at` 属于我们自己加的溯源字段，不是官方列。

---

## 1. 官方页列名（逐家）

### 1.1 公安 `https://beian.mps.gov.cn/#/query/webSearch` —— ⚠️ 未验证

**原因（不是验证码，是 WAF）**：该站接入**DeepSeek•网站安全防护服务**（页面底部 `chn-bj-dx/2.0.0`），headless Chromium 的请求被判「请求方法存在潜在安全风险」，返回 **405 Method Not Allowed**，规则 ID `179774888610600300012983461268110`。截图 `docs/research/shots/mps-official.png` 拍到的就是这张拦截页（正文：`405 - Method Not Allowed / 规则ID :179774888610600300012983461268110 访问域名 : beian.mps.gov.cn`）。无验证码 iframe、无滑块 —— 卡在网络层，不是人机交互层，所以**无法通过点验证码解决**。补充：13:01 已用 HTTP/1.1 重试（`mps-official-query-http11.png`）同样被拦。

**替代证据（可信度仅次于实拍）**：官方 SPA 的打包产物 `.probe/audit/mps_app.js` 内是源码级常量，结果卡片 label 原样可读。检出 8 个带冒号的展示 label，即官方「网站备案查询」结果卡的全部列名：

| # | 官方列名 | 说明 |
|---|---|---|
| 1 | 网站名称 | |
| 2 | 网站主域名 | |
| 3 | 从域名 | 多值列表，官方逐个换行展示 |
| 4 | 主体类型 | 枚举：企业 / 事业单位 / 个体工商户 / 机关 / 社会组织 / 其他组织机构 / 个人 / 机构 / 其他 |
| 5 | 开办者名称 | 即主办单位 |
| 6 | 公安备案号 | |
| 7 | 备案地公安机关 | |
| 8 | 联网备案时间 | |

同 bundle 内还有 `网站名称/网站域名/主体类型` 三个无冒号短 label（bundle 内出现 4 次），是列表/搜索结果卡表头；**未检出**「网站类别」「网站性质」「网站类型」作为查询结果列 —— 公安公开查询页没有独立的「网站类别」列。接口路径确认为 `POST /cyber_portal/query/websearch`，与我们的 adapter 同源。

### 1.2 文旅 `https://zwfw.mct.gov.cn/zwfw/wycx/whscjydw/` —— ✅ 已验证

列表页（`shots/mct-official.png`，实测 `th` 两个，总 554735 条）：

| # | 官方列名 |
|---|---|
| 1 | 机构名称 |
| 2 | 所属地区 |

点进详情（`shots/mct-official-detail-xq.png`，标题「文化市场经营单位查询」，`.probe/audit/mct_detail.html` 与 `mct_xq.html` 对照），详情卡 13 个字段标签：

| # | 官方列名 | 备注 |
|---|---|---|
| 1 | 名称 | |
| 2 | 编号 | `京网文〔2024〕0095-007号` |
| 3 | 住所 | |
| 4 | 实际经营地址 | **部分记录才有**（京网文[2015]0172-102 有，2024 那条没有）→ 12 或 13 列 |
| 5 | 法定代表人 | |
| 6 | 类型 | 企业类型：有限责任公司 / 其他企业 |
| 7 | 单位类别 | 内资经营性互联网文化单位 |
| 8 | 注册资本 | `人民币 1,500 万` |
| 9 | 首次发证日期 | |
| 10 | 有效期 | `2024-01-08 至 2026-12-31`（单格文本，非两列） |
| 11 | 经营范围 | |
| 12 | 发证机关 | **部分记录才有**（2015 那条有「北京市文化局」） |
| 13 | 发证日期 | 与 `validity_begin` 同值 |

### 1.3 广电 `https://weihu.nrta.gov.cn/col/col35/index.html` —— ✅ 已验证

col35 是「节目制作机构」新闻列表（2026-01-05 置顶，共 11 条），**列表页无表格**。名录正文在文章页 `art/2026/1/5/art_35_72263.html`（`shots/nrta-official.png` + `nrta-official-roster-article.png`），正文只有一个 xlsx 附件链接，无 HTML 表格。下载附件实测：`Sheet1!A1:D31318`，表头在第 3 行：

| # | 官方列名 |
|---|---|
| 1 | 序号 |
| 2 | 机构名称 |
| 3 | 统一社会信用代码 |
| 4 | 机构许可证号 |

→ **官方只有 4 列**，没有发证日期、没有有效期、没有业务范围、没有发证机关。表格共 31318 行。

---

## 2. 差异矩阵

### 2.1 公安 `mps_beian`

| 字段 | 官方 | 我们 | 建议列名 |
|---|---|---|---|
| `webnm` | 网站名称 | ✅ | 网站名称 |
| `maindm` | 网站主域名 | ✅ | 网站主域名 |
| `webSiteStr[]` | 从域名（多值） | ✅ 数组 7 条 | 从域名 |
| `unittype` | 主体类型 | ✅ `企业单位` | 主体类型 |
| `unitnm` | 开办者名称 | ✅ | 开办者名称 |
| `polnm` / `license_no` | 公安备案号 | ✅ | 公安备案号 |
| `department` | 备案地公安机关 | ✅ | 备案地公安机关 |
| `audittime` | 联网备案时间 | ✅ `2025-04-14` | 联网备案时间 |
| `webtype` | ❌ 官方无此列 | ✅ `交互式` | 网站类型（**标注「接口独有」**，不冒充官方口径） |

### 2.2 文旅 `mct_culture`

| 字段 | 官方 | 我们 | 建议列名 |
|---|---|---|---|
| `platform.name` / `search.name` | 机构名称（列表列） | ✅ | 单位名称 |
| `search.region1` | 所属地区 | ✅ 仅省级 | 所属地区 |
| `platform.region2/region3` | 所属地区（完整到区） | ⚠️ 只在 payload 里，未映射 | 所属地区（市/区） |
| `license_no` / `number` | 编号 | ✅ | 许可证号 |
| `publicity.住所` / `address` | 住所 | ✅ `address` | 住所 |
| `publicity.实际经营地址` | 实际经营地址 | ❌ 未映射 | 实际经营地址 |
| `legal_representative` / `publicity.法定代表人` | 法定代表人 | ✅ | 法定代表人 |
| `publicity.类型` | 类型（企业类型） | ❌ 未映射 | 企业类型 |
| `unit_type` / `publicity.单位类别` | 单位类别 | ✅ | 单位类别 |
| `publicity.注册资本` | 注册资本 | ❌ 未映射 | 注册资本 |
| `publicity.首次发证日期` | 首次发证日期 | ❌ 未映射 | 首次发证日期 |
| `validity_begin` | 有效期（起） | ✅ | 有效期自 |
| `expires_at` / `platform.validityEndTime` | 有效期（止） | ✅ | 有效期至 |
| `range` / `publicity.经营范围` | 经营范围 | ✅ | 经营范围 |
| `publicity.发证机关` / `authority` | 发证机关 | ⚠️ 仅 record.authority，且首条为空 | 发证机关 |
| `publicity.发证日期` | 发证日期 | ⚠️ 与 validity_begin 同值，未单列 | 发证日期 |

### 2.3 广电 `nrta_radio_tv`

| 字段 | 官方 | 我们 | 建议列名 |
|---|---|---|---|
| `roster.seq` / `seq` | 序号 | ✅ | 序号 |
| `name` / `roster.name` | 机构名称 | ✅ | 机构名称 |
| `uscc` / `roster.uscc` | 统一社会信用代码 | ✅ | 统一社会信用代码 |
| `license_no` / `roster.license_no` | 机构许可证号 | ✅ | 许可证号 |
| `batch` / `as_of` / `published_at` / `source_url` | ❌ 官方无（附件里只有标题「截至…」） | ✅ | 名录批次 / 数据截止 / 发布日期（标「溯源」） |

---

## 3. 官方有而我们没有的字段（要补的真缺口）

按优先级：

1. **文旅 `publicity.发证机关`** —— 首条记录 record 级 `authority=null`，但官方详情页「发证机关」位仍然显示（空）。补映射：`authority` fallback 到 `payload.publicity.发证机关`。
2. **文旅 `publicity.注册资本`** —— 官方详情必有，我们完全没取。
3. **文旅 `publicity.首次发证日期`** —— 与「发证日期」不是一回事（2008 vs 2024）。
4. **文旅 `publicity.类型`** —— 企业类型（有限责任公司/其他企业），与「单位类别」是两个维度，容易混。
5. **文旅 `publicity.实际经营地址`** —— 仅有部分记录，做可选列。
6. **文旅 `platform.region2/region3`** —— 官方「所属地区」到区，我们现在只有省级 `region1`。

公安、广电：**官方列已 100% 覆盖**，没有缺口。

**顺带发现一个 bug（不用改，先记）**：`CATEGORY_SCHEMA[CULTURE_OPERATION]` 与 `VARIANT_COLUMNS["mct_culture"]` 里引用了 `payload.platform.unit_type` / `payload.publicity.unit_type` 作为 fallback，但文旅详情页的中文键是 `单位类别`，`publicity.unit_type` 永远取不到值 —— 是死 fallback。同理基础 schema 里的 `payload.name` 在 payload 顶层不存在（只有 `platform.name`）。

---

## 4. 列定义 JSON（可直接喂 `/api/schema` 的 `_col` 结构）

```json
{"category":"mps_beian","columns":[
  {"key":"payload.webnm","label":"网站名称","width":1.8,"wrap":true},
  {"key":"payload.maindm","label":"网站主域名","width":1.6,"wrap":true,"fallback_keys":["scope"]},
  {"key":"payload.webSiteStr","label":"从域名","width":2.0,"wrap":true,"array":true,
   "array_display":"inline","array_inline":3,"array_title":"全部子域名","array_copy":true},
  {"key":"license_no","label":"公安备案号","width":1.8,"wrap":true,"fallback_keys":["payload.polnm"]},
  {"key":"payload.unitnm","label":"开办者名称","width":2.2,"wrap":true,"fallback_keys":["scope"]},
  {"key":"payload.unittype","label":"主体类型","width":0.9},
  {"key":"payload.webtype","label":"网站类型","width":0.9,"soft":true,
   "note":"接口独有，官方查询页无此列"},
  {"key":"payload.department","label":"备案地公安机关","width":2.0,"wrap":true,"fallback_keys":["authority"]},
  {"key":"payload.audittime","label":"联网备案时间","width":1.1,"fallback_keys":["issued_at"]},
  {"key":"source_id","label":"数据源","width":1.2,"soft":true},
  {"key":"observed_at","label":"观测时间","width":1.2,"soft":true,"datetime":true}
]}
```

**数组字段 `webSiteStr` 的展示方式（明确约定）**：

- 列内联展示前 **3** 个（换行分隔，`wrap:true` **禁止 ellipsis**），第 4 个起折叠为 `等 7 个`；
- 单元格 hover / 点击展开完整列表（`array_title` 作为浮层标题），支持一键复制全部（换行分隔，便于粘到表格）；
- 排序/检索用 `maindm`，**不**用 `webSiteStr`；导出时该列按 `\n` 拼接多行（不截断）；
- 单条记录 `webSiteStr` 为空或 `[]` 时显示 `—`，不要渲染空 chip。

```json
{"category":"mct_culture","columns":[
  {"key":"payload.platform.name","label":"单位名称","width":2.2,"wrap":true,"fallback_keys":["payload.search.name","scope"]},
  {"key":"license_no","label":"许可证号","width":1.8,"wrap":true},
  {"key":"payload.unit_type","label":"单位类别","width":1.2},
  {"key":"payload.market_type","label":"市场类型","width":1.2,"soft":true},
  {"key":"payload.publicity.类型","label":"企业类型","width":1.0},
  {"key":"payload.publicity.注册资本","label":"注册资本","width":1.0},
  {"key":"payload.range","label":"经营范围","width":2.6,"wrap":true,"fallback_keys":["payload.publicity.经营范围"]},
  {"key":"payload.legal_representative","label":"法定代表人","width":1.2,"fallback_keys":["payload.publicity.法定代表人"]},
  {"key":"payload.address","label":"住所","width":2.0,"wrap":true,"fallback_keys":["payload.publicity.住所"]},
  {"key":"payload.publicity.实际经营地址","label":"实际经营地址","width":2.0,"wrap":true,"optional":true},
  {"key":"payload.validity_begin","label":"有效期自","width":1.1,"fallback_keys":["issued_at"]},
  {"key":"expires_at","label":"有效期至","width":1.1,"fallback_keys":["payload.platform.validityEndTime"]},
  {"key":"payload.publicity.首次发证日期","label":"首次发证日期","width":1.1},
  {"key":"payload.publicity.发证日期","label":"发证日期","width":1.1,"soft":true},
  {"key":"authority","label":"发证机关","width":1.8,"wrap":true,"fallback_keys":["payload.publicity.发证机关"]},
  {"key":"payload.search.region1","label":"所属地区","width":1.0,
   "region_keys":["payload.search.region1","payload.platform.region2","payload.platform.region3"]},
  {"key":"status","label":"状态","width":0.8,"tag":true,"enum":{"valid":"有效","expired":"已过期","revoked":"已注销","unknown":"未知"}},
  {"key":"source_id","label":"数据源","width":1.2,"soft":true},
  {"key":"observed_at","label":"观测时间","width":1.2,"soft":true,"datetime":true}
]}
```

> `所属地区` 建议用 `region_keys` 拼接（省+市+区去重），单 key 只能拿到省级。
> `optional:true` 表示列在「精简/完整」视图里可隐藏（官方本身也是部分记录才有）。

```json
{"category":"nrta_radio_tv","columns":[
  {"key":"payload.roster.seq","label":"序号","width":0.6,"fallback_keys":["payload.seq"]},
  {"key":"payload.name","label":"机构名称","width":2.4,"wrap":true,"fallback_keys":["payload.roster.name","scope"]},
  {"key":"payload.uscc","label":"统一社会信用代码","width":1.8,"fallback_keys":["payload.roster.uscc"]},
  {"key":"license_no","label":"许可证号","width":1.6,"wrap":true,"fallback_keys":["payload.roster.license_no"]},
  {"key":"payload.as_of","label":"数据截止","width":1.1,"soft":true},
  {"key":"payload.published_at","label":"发布日期","width":1.2,"soft":true},
  {"key":"payload.batch","label":"名录批次","width":1.4,"soft":true},
  {"key":"payload.source_url","label":"名录原文","width":1.2,"soft":true,
   "link":"{value}","note":"指向 xlsx 附件所在文章页"},
  {"key":"source_id","label":"数据源","width":1.2,"soft":true},
  {"key":"observed_at","label":"观测时间","width":1.2,"soft":true,"datetime":true}
]}
```

---

## 5. 复现方式

```powershell
# 官方页文本 / th / 验证码探针（三家一次跑完，落 .probe/audit/official-pages.json）
E:\ProgramData\Miniconda3\envs\qualiquery\python.exe scripts\.probe_official.py

# 单页截图（禁 msedge 的理由见 scripts/shot.py 文件头）
python scripts\shot.py "https://zwfw.mct.gov.cn/zwfw/wycx/whscjydw/" docs/research/shots/mct-official.png --wait 3000

# 广电名录附件表头
E:\ProgramData\Miniconda3\envs\qualiquery\python.exe .probe\audit\read_nrta_xlsx.py

# 三家实时 payload
E:\ProgramData\Miniconda3\envs\qualiquery\python.exe -c "...POST /api/quick/{mps/mps_beian,mct/culture_operation,nrta/radio_tv}..."
```

注：`python` 默认（Miniconda base）没有 playwright，必须用 `E:\ProgramData\Miniconda3\envs\qualiquery\python.exe`。
