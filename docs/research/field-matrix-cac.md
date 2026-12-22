# CAC 备案四类字段对照矩阵（官方 vs 我们）

采集时间：2026-12-20 14:40–14:50（Asia/Shanghai）
官方站点：<https://beian.cac.gov.cn/>（新系统「互联网新技术新应用信息服务备案系统」，旧「互联网信息服务算法备案系统」已停用）

## 0. 采集方法与可靠性说明

| 证据 | 方式 | 结论强度 |
| --- | --- | --- |
| 官方列名 | ① Playwright 打开四个列表页 `#/publicPage/data/{algorithm\|deep\|blockchain\|model}`，读取真实渲染的 `<th>` | **已验证**（现场渲染文本，非推测） |
| 官方列名（交叉校验） | ② 直接拉取前端分块 `js/index-f3de5a7b.js`，从表格模板里抽 `label:"..."` 序列，与 ① 逐字一致 | **已验证**（双通道一致） |
| 关键词搜索「腾讯」 | **未验证**：首页搜索框每次提交都强制弹图形点选验证码（`POST /api/v1/captcha/get`，「请完成安全验证 / 向右滑动完成验证」） | 见下 |
| 我方返回字段 | 后端 `POST /api/quick/cac/{...}` | **本次调用返回 `records: []`（0 条）**，字段清单沿用 lead 实测与 `src/qualiquery/core/category_fields.py` |

**「腾讯」关键词搜索为什么没拿到**：`beian.cac.gov.cn` 首页搜索框提交后弹出滑动/点选图形验证码（`/api/v1/captcha/get` 返回拼图 base64），headless 无法通过；列表页（`#/publicPage/data/*`）不弹验证码，但没有把关键词带进查询结果。所以本报告的官方列名来自**列表页真实表头**（与搜索结果表是同一张 `data-list-table` 组件、同一套列定义），关键词检索结果本身未验证。

复现命令（本次实际使用）：

```powershell
python E:\QualiQuery\scripts\_cac_probe5.py   # 四类列表页截图 + 表头提取
```

截图：`docs/research/shots/cac-official-1.png`（算法）、`-2.png`（深度合成）、`-3.png`（区块链）、`-4.png`（生成式 AI）。

## 1. 官方列名（逐列，实测）

### 1.1 算法备案（`/publicPage/data/algorithm`）—— 7 列
| # | 列名 | 样例值 |
| --- | --- | --- |
| 1 | 算法名称 | 以大AGV货到人工位智能调度算法 |
| 2 | 主体名称 | 广州以大计算机科技有限公司 机构 |
| 3 | 算法类型 | 调度决策类 |
| 4 | 公示内容 | （「公示内容」按钮，点开是 PDF/文件预览） |
| 5 | 备案编号 | 网信算备440106111018706260015号 |
| 6 | 备案日期 | 2026-10-10 |
| 7 | 当前备案状态 | 正常 |

### 1.2 深度合成备案（`/publicPage/data/deep`）—— 7 列
列名与算法备案**完全相同**（同一模板）：算法名称 / 主体名称 / 算法类型 / 公示内容 / 备案编号 / 备案日期 / 当前备案状态。
区别只在数据：深度合成的 `算法类型` 恒为 `生成合成类(深度合成)`（实测首行：云链金汇生成合成算法）。

### 1.3 区块链备案（`/publicPage/data/blockchain`）—— 6 列
| # | 列名 | 样例值 |
| --- | --- | --- |
| 1 | 服务名称 | 华文数交平台 |
| 2 | 主体名称 | 浙江华文数交数字科技有限公司 机构 |
| 3 | 服务内容 | 应用运营商（实为**角色**码：基础设施提供方 / 技术提供方 / 应用运营商） |
| 4 | 备案编号 | 浙网信备33011026491527635397号 |
| 5 | 备案日期 | 2026-12-18 |
| 6 | 当前备案状态 | 正常 |

### 1.4 生成式人工智能备案（`/publicPage/data/model`）—— 7 列
| # | 列名 | 样例值 |
| --- | --- | --- |
| 1 | 模型名称 | 荣耀豆包手机智能体 |
| 2 | 主体名称 | 深圳荣耀软件技术有限公司 机构 |
| 3 | 备案属地 | 广东省 |
| 4 | 备案编号 | Guangdong-RongYaoDouBaoShouJiZhiNengTi-202609180293 |
| 5 | 备案日期 | 2026-12-15 |
| 6 | 适用场景 | （常为 `/` 占位，与我们 `useSituation` 常 null 同病） |
| 7 | 当前备案状态 | 正常 |

### 1.5 生成式 AI 的「登记」是**另一张表**（7 列）——我们目前把它并进了备案
官方前端有两套 kind：`record`（备案）与 `register`（登记）。登记表的列是：
`应用/功能名称 / 主体名称 / 登记属地 / 上线编号 / 登记日期 / 当前登记状态`
（注：这一组来自前端模板抽取；同目录下 `cac-official-list-modelr.png` 是更早一轮留下的登记类截图，本轮未复核其内容。）

### 1.6 官方界面上的枚举词表（前端字典实测）
- 算法类型：`个性化推送类`、`生成合成类(深度合成)`、`排序精选类`、`检索过滤类`、`调度决策类`
- 主体性质：`主体单位`、`个人`（**列表页不展示此列**，仅在详情/筛选用到）
- 当前备案状态：`正常`（渲染值）、`备案完成`、`备案注销`
- 登记状态：`备案完成` / `备案注销` 同词表；登记类用「当前登记状态」
- 备案与登记的搜索维度：`全部 / 主体名称 / 备案名称 / 备案编号`

## 2. 我们 vs 官方 差异矩阵

约定：「官方展示」= 官方列表页有该列；「我们返回」= 我方 payload 里有键（S=有且有值、N=有但常空、—=无）。

### 2.1 算法备案 / 深度合成
| 字段（我方 key） | 官方是否展示 | 我们是否返回 | 建议列名 |
| --- | --- | --- | --- |
| `payload.algName` | ✅ 算法名称 | S | 算法名称 |
| `payload.subjectName` | ✅ 主体名称 | S | **主体名称**（现为「主体」，建议改齐官方） |
| `payload.algType` | ✅ 算法类型 | S | 算法类型（enum 中文需改「…类」后缀，见 §4） |
| `payload.announceContentFile` | ✅ 公示内容 | S | **公示内容**（链接/预览按钮，当前未展示 ← 最该补） |
| `license_no` | ✅ 备案编号 | S | 备案编号 |
| `issued_at` | ✅ 备案日期 | S | **备案日期**（现为「备案日期」✅） |
| `status` | ✅ 当前备案状态 | S | **当前备案状态**（现为「状态」） |
| `payload.subjectNature` | ❌ 不展示 | S | 主体性质（我们独有，可保留但应降为软列/详情） |
| `payload.serialNumber` | ❌ 不展示 | S | 批次（我们独有，建议只进详情） |
| `payload.recordNo` | ⚠️ 与 `license_no` 同源 | S | 备案编号（用它兜底 `license_no` 为空的情况） |
| `payload.recordDate` | ⚠️ 与 `issued_at` 同源 | S | 备案日期（兜底） |
| `payload.subType` | ❌ 不展示 | S | 子类型（详情页） |
| `payload.id` / `subjectId` | ❌ | S | 仅作行键，不展示 |

### 2.2 区块链
| 字段 | 官方是否展示 | 我们是否返回 | 建议列名 |
| --- | --- | --- | --- |
| `payload.serviceName` | ✅ 服务名称 | S | 服务名称 |
| `payload.subjectName` | ✅ 主体名称 | S | 主体名称 |
| `payload.serviceContent` | ✅ 服务内容 | S | 服务内容（**enum**：基础设施提供方/技术提供方/应用运营商） |
| `license_no` | ✅ 备案编号 | S | 备案编号 |
| `issued_at` | ✅ 备案日期 | S | 备案日期 |
| `status` | ✅ 当前备案状态 | S | 当前备案状态 |

### 2.3 生成式 AI
| 字段 | 官方是否展示 | 我们是否返回 | 建议列名 |
| --- | --- | --- | --- |
| `payload.modelName` | ✅ 模型名称 | S | **模型名称**（现为「模型 / 服务」） |
| `payload.subjectName` | ✅ 主体名称 | S | 主体名称 |
| `payload.registrationProvince` | ✅ 备案属地 | S | **备案属地**（现为「属地」） |
| `license_no` | ✅ 备案编号 | S | 备案编号 |
| `issued_at` | ✅ 备案日期 | S | 备案日期 |
| `payload.useSituation` | ✅ 适用场景 | N（常 null） | **适用场景**（null 渲染 `/`，对齐官方占位） |
| `status` | ✅ 当前备案状态 | S | 当前备案状态 |
| `payload.type` | ❌ 不分列（靠 tab 切换） | S | 类型（保留，用于区分备案/登记） |
| `payload.filingDepart` | ❌ 不展示 | S | 备案机关（降为详情） |
| 登记类：上线编号 | ✅（登记表） | — | 上线编号 |
| 登记类：登记属地 | ✅（登记表） | 复用 `registrationProvince` | 登记属地 |
| 登记类：登记日期 | ✅（登记表） | 复用 `issued_at` | 登记日期 |

## 3. 官方有而我们没有（最有价值，按价值排序，5 条）

1. **公示内容（`announceContentFile`）**：官方每行都有入口（按钮打开 PDF），我们 payload 里**已经有这个键**却完全不渲染。这是唯一能证明「备案内容真实」的可核查证据，法官/审核最看重。→ 加一列按钮，点击走 `/api/v1/file/preview` 等价的本地代理。
2. **生成式 AI「登记」独立列集**：官方把 `登记` 当成与 `备案` 平行的第二张表，独有 **上线编号 / 登记属地 / 登记日期 / 当前登记状态**；我们用一列 `payload.type` 把两套塞进同一张表，导致登记记录缺「上线编号」这个唯一可追溯的业务号。
3. **「当前备案状态」的枚举口径**：官方用 `备案完成 / 备案注销`（列表渲染常见 `正常`）；我们的 `STATUS_LABELS` 是 `valid/expired/revoked/unknown` → 显示「有效/已过期/已注销」，与官方词表不一致，用户对照会误判（尤其「有效」≠「正常」）。
4. **算法类型的官方措辞**：官方 `个性化推送类 / 生成合成类(深度合成) / 排序精选类 / 检索过滤类 / 调度决策类`；我们 `个性化推荐 / 生成合成 / 排序精选 / 检索过滤 / 调度决策`（少「类」后缀、第一项用词不同）。逐字对齐才能做「按类型筛选」的对外表述。
5. **区块链「服务内容」的角色码**：官方这一列实际是**角色**（基础设施提供方 / 技术提供方 / 应用运营商），不是自由文本；我们现在直出原始值，无 enum 映射，属于口径缺口。

> 补充（非「缺失」但会误导）：`主体性质` 和 `批次` 是官方列表**不展示**的字段，我们放在主表里，会让「我们比官方多」看起来像数据不一致。建议降为详情/软列。

## 4. 列定义 JSON 片段（可直接并入 `CATEGORY_SCHEMA`）

```json
{"category":"algorithm","columns":[
 {"key":"payload.algName","label":"算法名称","wrap":true},
 {"key":"payload.subjectName","label":"主体名称","wrap":true},
 {"key":"license_no","label":"备案编号","wrap":true,"fallback_keys":["payload.recordNo"]},
 {"key":"payload.algType","label":"算法类型","wrap":false,"enum":{
   "PERSONALIZED_RECOMMEND":"个性化推送类",
   "GENERATIVE_SYNTHESIS":"生成合成类(深度合成)",
   "SORTING_AND_SELECTION":"排序精选类",
   "RETRIEVAL_FILTERING":"检索过滤类",
   "DISPATCH_DECISION":"调度决策类"}},
 {"key":"payload.announceContentFile","label":"公示内容","wrap":false},
 {"key":"issued_at","label":"备案日期","wrap":false,"fallback_keys":["payload.recordDate"]},
 {"key":"status","label":"当前备案状态","wrap":false,"enum":{
   "valid":"正常","expired":"已过期","revoked":"备案注销","unknown":"未知"}}
]}
```

```json
{"category":"deep_synthesis","columns":[
 {"key":"payload.algName","label":"算法名称","wrap":true},
 {"key":"payload.subjectName","label":"主体名称","wrap":true},
 {"key":"license_no","label":"备案编号","wrap":true,"fallback_keys":["payload.recordNo"]},
 {"key":"payload.algType","label":"算法类型","wrap":false,"enum":{
   "GENERATIVE_SYNTHESIS":"生成合成类(深度合成)",
   "PERSONALIZED_RECOMMEND":"个性化推送类",
   "SORTING_AND_SELECTION":"排序精选类",
   "RETRIEVAL_FILTERING":"检索过滤类",
   "DISPATCH_DECISION":"调度决策类"}},
 {"key":"payload.announceContentFile","label":"公示内容","wrap":false},
 {"key":"issued_at","label":"备案日期","wrap":false,"fallback_keys":["payload.recordDate"]},
 {"key":"status","label":"当前备案状态","wrap":false,"enum":{
   "valid":"正常","expired":"已过期","revoked":"备案注销","unknown":"未知"}}
]}
```

```json
{"category":"blockchain","columns":[
 {"key":"payload.serviceName","label":"服务名称","wrap":true},
 {"key":"payload.subjectName","label":"主体名称","wrap":true},
 {"key":"payload.serviceContent","label":"服务内容","wrap":true,"enum":{
   "INFRASTRUCTURE_PROVIDER":"基础设施提供方",
   "TECHNOLOGY_PROVIDER":"技术提供方",
   "APPLICATION_OPERATOR":"应用运营商",
   "基础设施提供方":"基础设施提供方",
   "技术提供方":"技术提供方",
   "应用运营商":"应用运营商"}},
 {"key":"license_no","label":"备案编号","wrap":true},
 {"key":"issued_at","label":"备案日期","wrap":false},
 {"key":"status","label":"当前备案状态","wrap":false,"enum":{
   "valid":"正常","expired":"已过期","revoked":"备案注销","unknown":"未知"}}
]}
```

```json
{"category":"genai","columns":[
 {"key":"payload.modelName","label":"模型名称","wrap":true},
 {"key":"payload.subjectName","label":"主体名称","wrap":true},
 {"key":"payload.registrationProvince","label":"备案属地","wrap":false},
 {"key":"license_no","label":"备案编号","wrap":true},
 {"key":"issued_at","label":"备案日期","wrap":false},
 {"key":"payload.useSituation","label":"适用场景","wrap":true,"placeholder":"/"},
 {"key":"payload.type","label":"类型","wrap":false,"enum":{"1":"备案","2":"登记"}},
 {"key":"status","label":"当前备案状态","wrap":false,"enum":{
   "valid":"正常","expired":"已过期","revoked":"备案注销","unknown":"未知"}}
]}
```

> `enum` 里保留原始中文键（如 `应用运营商`）是防上游已返回中文时被映射成空；`placeholder` 是新增建议键（null → `/`），需要前端支持。

## 5. 未验证项清单（不要当成已验证引用）

1. 官网上搜「腾讯」的**实际返回条数/字段值** —— 被图形验证码拦住，未验证。四类列表页的列结构已验证，搜索结果的列结构与之同源（同一 `data-list-table` 模板）。截图 `cac-official-1..4.png` 是**列表页默认内容**（非腾讯检索结果）。
2. 我方四类接口本次实测 `records` **全部为 0 条**（`ok:true`、`error:null`、`raw:null`，`elapsed_ms` 1719/0/0/0），与 lead 记录的 18/9 条不一致；原因未定位（上游验证码/限流或缓存失效皆可能）。因此 §2 的「我们是否返回」依据 category_fields.py 的定义与 lead 实测字段清单，未能在本轮重新取到真实样本。
3. 生成式 AI「登记」表的上线编号等真实 payload 键名未在代码中找到（`grep registrationNo|onlineNo` 无命中），JSON 片段里未写入该列；补列前需先从上游样本确认键名。
4. `payload.subType` 的取值集合未验证（lead 只列出了 `algType` 的三个取值，`DISPATCH_DECISION`/`GENERATIVE_SYNTHESIS` 来自现有代码，非本次实测）。
