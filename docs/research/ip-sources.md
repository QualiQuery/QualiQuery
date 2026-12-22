# 知识产权两个口径（软著 / 专利）数据源调研

> 调研时间：2026-12-21 18:40–20:00（本机直连；浏览器 = Playwright + 系统 Edge，locale zh-CN）
> 目标：给 QualiQuery 的「软件著作权」「专利」找**公开、可自动化、能按企业名称查**的入口。
> 边界：只找公开入口，不破解鉴权、不逆签名、不接第三方打码。被挡住就如实写。
> 证据等级：**实测** = 本次真拿到响应/真跑通检索；**实测（前端代码）** = 抓到页面或 JS，能确认接口与参数但未打通数据；**未验证** = 有入口但没跑通。

---

## 一、汇总（先看这个）

| # | 源 | 入口 URL | 登录 | 验证码形态 | 按公司名查 | 覆盖 | 实时 / 索引 | 建议形态 | 实测状态 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 中国版权保护中心 · 软著登记公告（旧公告页） | `https://www.ccopyright.com.cn/index.php?com=com_noticeQuery&method=softwareList&optionid=1221` | 否 | 无（也无查询表单） | ✗ 页面上没有查询控件 | — | — | — | **实测：整页停机**「服务器正在升级维护…请扫描二维码，通过CPCC微平台查询」；6 个 optionid 全部 0 行 |
| 2 | 中国版权登记查询服务平台（登记公告） | `https://register.ccopyright.com.cn/publicInquiry.html?type=softList` | **是**（302 → `login.html?linkBackUrl=…`） | **腾讯防水墙 TCaptcha**：`<tencent-captcha classId="publicInquiry" type="3">`（行为验证）；登录页另挂网易易盾 `cstaticdun.126.net/load.min.js` | **✗** 软著查询必须「登记号 + 关键词」都填 | 全国 | 页面自述「非实时更新，有滞后性」 | **MANUAL_ONCE 也不成立** | **实测**：未登录被弹回登录页；条件取自 `publicInquiry.*.js` |
| 3 | 国知局 · 专利检索及分析系统 pss-system | `https://pss-system.cponline.cnipa.gov.cn/` | **是**（统一身份认证 `tysf.cponline.cnipa.gov.cn/am/#/user/login`） | 瑞数动态防护 + 登录图形码（`/am/auth/getRandomCode`） | 界面上有「申请人」检索项，但提交即 401 | 全国 + 多国 | 实时（登录后） | 需账号 → **v1 不做** | **实测**：有头 Edge 过 412 → 免责声明 → 常规检索；点「检索」→ `POST …/showAssociationalWord` **401** → 跳登录 |
| 4 | 国知局 · **专利公布公告** epub | `http://epub.cnipa.gov.cn/`（结果 `POST /Dxb/IndexQuery`） | **否** | **无验证码**；有瑞数 JS 挑战（需真浏览器，headless 可过但须二次导航） | **✓ 可按名称即时检索**（申请人字段参与匹配，逐行核对申请人） | 全国，1985.09.10–2026.12.18 | **周批次**（每周二、周五）但**可实时检索** | **LOOKUP（已实现）** | **实测：已跑通** → 腾讯科技（深圳）→ 3 条真公告 |
| 5 | 国知局 · 公共服务平台 ggfw「权属信息查询」「权利人图谱」 | `https://ggfw.cnipa.gov.cn/qsxxcx/`、`/qlrtp/` | **是**：跳 `sso.cnipa.gov.cn/oauth2/authorize?...client_id=ownership_info_query` / `right_graph_analysis` | —（登录前就被 SSO 挡住） | 本可（四类知识产权按权利人） | 全国 | — | 需账号 → **v1 不做** | **实测**：headless 被 WAF 403「疑似攻击行为」；带 `--headed` 或看跳转即 SSO |
| 6 | 国知局 · 知识产权数据资源公共服务系统 | `https://ipdps.cnipa.gov.cn/` | **是**（`#/Login`，`/public/login/code`） | 登录图形码 | 批量目录，不是按名称查 | 全国 + 多国 | 批次下载 → INDEX | 需账号 → **v1 不做** | **实测**：首页即登录页 |

**一句话**：**专利这条能进 v1（已实现，源 #4）；软著这条进不了（源 #1 停机、源 #2 要登录且必须双填）。**

---

## 二、软件著作权（中国版权保护中心）

### 2.1 公告列表页 —— 整站停机，只剩微信小程序二维码

入口（首页「登记公告 → 软件公告」那一列，共 9 条软著公告 + 10 条作品公告）：

- 计算机软件著作权登记公告：`…/index.php?com=com_noticeQuery&method=softwareList&optionid=1221`
- 同族还有 1222–1229（转让合同、专有许可、变更补充、撤销、质押、质押注销、旧变更、旧补充），作品类 1220–1239。

实测（2026-12-21）：

- HTTP 200，正文 26 KB，但**没有任何表单控件**（`input/select/button` 扫出来 0 个）、**`<tr>` 计数为 0**；
- 页面正文只有一句：

  > 服务器正在升级维护，如需查询公告信息, 请扫描二维码，通过CPCC微平台查询。

- 逐个试了 `optionid` 1221 / 1222 / 1225 / 1226 / 1227 / 1220，**6 个全是同一句维护提示、0 行数据**（`1220` 是作品公告，也一样）。
- 截图：[ip-cc-softlist-maintenance.png](shots/ip-cc-softlist-maintenance.png)

镜像站 `https://www.ccopyright.com/`（“数字公告”）的导航是同一套 `optionid`，同样指向这里和下面的登录版 —— 没有第三条路。

**结论**：这条路**不是验证码问题，是源站把网页查询关了**，把入口导到微信小程序（CPCC 微平台）。小程序无法作为服务端数据源。

### 2.2 中国版权登记查询服务平台 —— 要登录、要腾讯防水墙、还必须双填

入口：`https://register.ccopyright.com.cn/publicInquiry.html?type=softList`（首页「登记公告」按钮指向它）
另一个 `?type=opusList` 是作品公告，同构。

实测（2026-12-21）：

1. 打开即被弹走：`GET publicInquiry.html?type=softList` → 最终 URL
   `https://register.ccopyright.com.cn/login.html?linkBackUrl=https://register.ccopyright.com.cn/publicInquiry.html?type=softList`
   → **登录后才看得到查询界面**。
2. 登录页纯前端 SPA，`publicInquiry.090f1642.js` 末尾：`autoToLogin()&&Object(r.a)(T)`；
   页面里渲染的是
   `<tencent-captcha classId="publicInquiry" type="3">` → **腾讯防水墙 TCaptcha（type=3 行为验证）**。
   `publicInquiry.html` 还引了 `https://cstaticdun.126.net/load.min.js`（网易易盾 SDK，登录页在用）。
3. **就算登录了，软著也不能只填公司名** —— 前端按钮的禁用条件是：
   ```js
   case "softList": return !(Boolean(this.registerNumber) && Boolean(this.keyWord));
   case "opusList": { var e = this.registerNumber + this.keyWord; return !Boolean(e); }
   ```
   即 **软著（softList）必须同时填「登记号」和「关键词」**；只有作品（opusList）能任填其一。
4. 页面底部自带的免责声明：

   > 本系统的数据信息并非实时更新，有一定滞后性，仅供参考。
5. 截图：[ip-cc-register-login.png](shots/ip-cc-register-login.png)（打开 `?type=softList` 实际看到的登录页）、[ip-cc-digital-announce.png](shots/ip-cc-digital-announce.png)

**为什么这连 MANUAL_ONCE 都不划算**：MANUAL_ONCE 的前提是"人工过码一次，之后会话复用"。这里要的不是过码，是**先有账号**，而且**查询条件要求你提供"登记号"** —— 可登记号恰恰是我们想通过公司名查出来的东西。需求「公司名 → 软著」在这个入口上根本不成立。

### 2.3 软著 · 数据量级

源站停机，**量级无法从官方渠道验证**（公告通道有 9 个软著子列表 + 10 个作品子列表，都是空的）。没有可引用的官方可核数字，不编。

### 2.4 软著 · 建议形态与结论

- 建议形态：**不进 v1**。若将来公告页恢复，它是**批次名单型**（「登记公告」按日/周发布）→ 可做 INDEX；现在无数据可取。
- 已和接线状态一致：`core/institutions.py` 里保留了「软件著作权」口径，但源是 `softcopy_pending`（未接入），不假装能查。
- 需要的类别（若恢复）：`Category.SOFTWARE_COPYRIGHT = "software_copyright"`（**已加**，见 `core/categories.py`）。
- caveats 若接入时用：
  - 「登记公告为批次发布，存在滞后」
  - 「只查到已登记并公告的软著，未登记/未公告的查不到」
  - 「公告只证明登记事实，不代表著作权当前归属无争议」

---

## 三、专利

### 3.1 专利检索及分析系统 pss-system —— 必须登录（统一身份认证）

入口：`https://pss-system.cponline.cnipa.gov.cn/`

实测链路（2026-12-21）：

1. **裸 HTTP `GET /` → `412 Precondition Failed`**（瑞数动态防护，响应是带 `$_ts` 的挑战页）。
2. **headless Edge：412 → 自动重载 → 400（6 字节）**，页面空白；**有头 Edge 才能过**：
   412 → 200 → 落到 `/Disclaimer`（「免责声明 / 使用前必读」）。截图 [ip-pss-disclaimer.png](shots/ip-pss-disclaimer.png)。
3. 点「同意」→ `/conventionalSearch`（常规检索）。界面上确有检索项：
   `自动识别 | 检索要素 | 申请号 | 公开号 | 申请人 | 发明人 | 发明名称 | 数据范围`。
4. 选「申请人」、填「腾讯科技（深圳）有限公司」、点「检索」——**没有任何验证码弹出**，直接发生：
   - `POST /api/pubsearch-app-tools/search/generalsearch/showAssociationalWord` → **401**
   - 随后页面跳到 `https://tysf.cponline.cnipa.gov.cn/am/#/user/login`
     （「专利和集成电路布图设计业务办理统一身份认证平台」，自然人 / 法人 / 代理机构三种登录）
   - 登录页 `POST /am/auth/getRandomCode` —— 登录本身还要图形码。
5. 截图：[ip-pss-sso-login.png](shots/ip-pss-sso-login.png)。

**结论**：pss-system 的检索**必须登录**，卡的是统一身份认证，**不是**验证码。按项目边界不去碰。

### 3.2 专利公布公告 epub —— ★ 唯一可用：免登录、免验证码、可按名称即时查

入口：`http://epub.cnipa.gov.cn/`（首页 `/Index`；另有 高级查询 `/Advanced`、事务查询 `/SW`、专利公报 `/Gb`、IPC `/Ipc`、LOC `/Loc`）

#### 入口与可达性

- **只有 http 通**：本机 `epub.cnipa.gov.cn:443` TCP 连接 12s 超时 ×3（HTTPS 不可达），`:80` 0.1s 通。所以入口写 `http://`。
- 裸 HTTP `GET /` → **202**，正文是瑞数挑战：`$_ts.cd` + `<meta … r='m'>` + `/z5gPWiiwO6ht/2h9AIDg9eZgY.b4c45da.js`；**cookie 重放第二次请求 → 400**。
- headless Edge：第一次导航 202（挑战页），**再导航一次** → 才拿到真页面（可见 `input#searchStr`）。
  有头 Edge：一次就过。
  → 结论：**无验证码**，但**必须真浏览器会话**；适配器里写成"重试导航最多 4 次"。

#### 查询怎么发

- 首页表单：`<form method="post" id="indexForm" action="/Dxb/IndexQuery">`
  - 输入框 `#searchStr`（placeholder「请输入申请号、公布公告号或其他相关内容...」）
  - 按钮 `form#indexForm button.sbtn` → 站点自己的 `index_Query()` 提交
- 提交后整页跳到 `/Dxb/IndexQuery`，返回**服务端渲染的 HTML 结果页**（正文是 HTML 数字实体 `&#x4E13;`，必须先 `html.unescape`）。
- 结果页每行是 `<div class="item">`，字段用 `<dl><dt>键：</dt><dd>值</dd>`：
  `申请公布号 / 申请公布日 / 申请号 / 申请日 / 申请人 / 发明人 / 地址 / 分类号`；标题是 `<h1 class="title">[发明公布] 标题</h1>`。
- 申请人可多值，`;` 分隔（实测：`华为技术有限公司;斯图加特大学`）。

#### 检索语义 —— 这是最关键的一条

结果页回显的隐藏域告诉我们，同一个检索词会被**同时**塞进这些字段，且 `isOr=True`：

```
searchCatalogInfo.E71_73  ← 申请人
searchCatalogInfo.E72     ← 发明人
searchCatalogInfo.Ti      ← 名称
searchCatalogInfo.Abs     ← 摘要
searchCatalogInfo.Edz / Edl / E74
```

即：**源站是「申请人 / 发明人 / 名称 / 摘要」多字段 OR 模糊匹配**。
→ 命中 ≠ 这家公司拥有。**必须逐行核对「申请人」**：归一化后精确等值（`normalize_name`：全角括号折半角、去空白）才算；多申请人按分隔符拆开逐个比。
→ 实测：搜「腾讯科技（深圳）有限公司」时，同一页里混着「广州腾讯科技有限公司」的专利（只在摘要里出现）—— 这正是不能不做核对的原因。

#### 分页 / 总量 / 条数

- 默认 **每页 3 条**；结果页下拉可选 `每页10条`（`#pageSize` 隐藏域实测值 `3`）。
- 结果页底部：`共 N 页`。实测：
  - 腾讯科技（深圳）有限公司 → **共 18183 页**（×3 ≈ 5.45 万关键词命中）
  - 深圳市腾讯计算机系统有限公司 → 共 433 页
  - 华为技术有限公司 → 共 46834 页
- 零结果页是另一套文案：「**无查询结果** … 抱歉，没有您要查询的结果！」（没有「共 N 页」）→ 这是**显式负证据**。
- 页面原文提示：「**一种专利类型查询结果超过10000条则不再排序**」→ 大企业时前 3 条**不一定是最新**。

#### 覆盖

- 页面写：**「专利数据日期范围：1985.09.10 - 2026.12.18」**，四类：发明公布 / 发明授权 / 实用新型 / 外观设计。
- 更新节奏（页面「公布公告更新信息」）：`2026.12.18 / 12.15 / 12.11 / 12.08 …` → **周批次**（每周二、周五各一期）。
- 全国范围（全部中国专利文献）。
- 截图：[ip-epub-home.png](shots/ip-epub-home.png)（首页，含日期范围）、[ip-epub-result-tencent.png](shots/ip-epub-result-tencent.png)（腾讯检索结果）、[ip-epub-advanced-form.png](shots/ip-epub-advanced-form.png)（高级查询表单）

#### 走不通的两条（别浪费时间）

1. **高级查询 `/Advanced`**：表单里确实有申请人精确字段 `catalogInfo.E71_73`（还有 E72 发明人 / E51 分类号 / Ti 名称 / Abs 摘要…），页面也能填。
   但点「查询」→ `POST /Dxb/AdvancedQuery` → **400，body 6 字节**。
   用真正可信点击、强制 `pageSize=10`、页面内 `fetch` 全部试过：导航式提交 400，fetch 直接挂起。
   **结论：这个接口当前不可用，只能走首页关键词检索 `/Dxb/IndexQuery`。**
   截图：[ip-epub-advanced-400.png](shots/ip-epub-advanced-400.png)
2. **Cookie 桥（浏览器过挑战 → 把 cookie 交给 HTTP 客户端）**：实测**只能发一次** —— 过完挑战后第一次 `POST /Dxb/IndexQuery` 返 200 / 38 KB 真结果，**紧接着同一 cookie 的第二次** POST 就回到 202 → 400（cookie 每响应轮换）。
   → 不能"桥一次查很多次"，只能在页面会话里一次会话一次查询。（对比：海关信用那个源也是同样结论）

#### 建议形态

**LOOKUP（实时查询）**，不是索引。理由：源站本身提供免登录检索，能按名称即时查；只有"没有检索接口、只有批次名单"才该索引 —— 这里不符合。

- `channel = LOOKUP`，`requires = {BROWSER}`，`captcha_kind = none`，`target_kinds = (ENTITY_NAME,)`
- `ttl_days = 7`（周批次）
- 不落本地索引：没有"全量批名单"可取（逐页翻 18183 页不现实），也不必要。

### 3.3 国知局公共服务平台 ggfw —— 「权属查询 / 权利人图谱」都要 SSO

入口：`https://ggfw.cnipa.gov.cn/`（首页可访问，427 KB SPA）。页面上最诱人的两条：

| 名称 | URL | 实测 |
|---|---|---|
| 权属信息查询（四类知识产权权利归属查询） | `/qsxxcx/` | 跳 `https://sso.cnipa.gov.cn/am/#/login`（`client_id=ownership_info_query`）→ **需登录** |
| 权利人图谱分析（权利人名下四类知识产权情况及图谱分析） | `/qlrtp/` | 跳 `sso.cnipa.gov.cn/oauth2/authorize?...client_id=right_graph_analysis` → **需登录** |

- headless 的 UA 里带 `HeadlessChrome`，被 WAF 直接 403：「当前访问疑似攻击行为，已被网站管理员设置为拦截」（`sso.cnipa.gov.cn`）。
- 这两条本来是最理想的形态（一次按权利人拿四类），但都要账号；**v1 不做**。
- 截图：[ip-ggfw-portal.png](shots/ip-ggfw-portal.png)、[ip-ggfw-qsxxcx-sso.png](shots/ip-ggfw-qsxxcx-sso.png)、[ip-ggfw-qlrtp-sso.png](shots/ip-ggfw-qlrtp-sso.png)

### 3.4 国知局 · 知识产权数据资源公共服务系统 ipdps —— 登录后批量下载

- 入口：`https://ipdps.cnipa.gov.cn/` → 首页即「用户登录」（`#/Login`，`/public/login/code` 图形码）；定位是数据资源目录 + 下载（INDEX）。
- 需注册账号 → **v1 不做**。
- 截图：[ip-ipdps-login.png](shots/ip-ipdps-login.png)

### 3.5 排除项

- **第三方商业库**（天眼查、企查查、智慧芽等）—— 任务明确不用，也非官方，不碰。
- **商标查询** `sbj.cnipa.gov.cn/trademark-query` —— 属商标口径，不在这次两个口径内。

---

## 四、`patent` 适配器：实现与覆盖边界

### 4.1 已落地

| 文件 | 作用 |
|---|---|
| `src/qualiquery/adapters/patent/__init__.py` | `PatentAnnouncementAdapter`（id=`patent`）、页面会话客户端 `_open_client` / `_PageClient`、lookup 逻辑 |
| `src/qualiquery/adapters/patent/parse.py` | 纯函数解析：`parse_result_page` / `PatentHit` / `applicant_matches` / `split_applicants` |
| `tests/test_patent.py` | 21 条**不联网**测试（全部通过） |
| `tests/fixtures/epub_patent_{hit,small,miss,weird}.html` | 2026-12-21 真实结果页（精简脱敏）：命中 / 另一主体命中 / 零结果 / 字段缺失 |
| `scripts/probe_ip_sources.py` | 可复现探针：`check`（逐入口探活）+ `epub <企业全称>`（跑适配器本体） |

接线（lead 已完成）：`core/categories.py` 已有 `Category.PATENT = "patent"`（展示名「专利公布公告」）、`Category.SOFTWARE_COPYRIGHT`；`core/institutions.py` 新机构「国家知识产权局」；`core/category_fields.py` 的 `Category.PATENT` 列定义读取的 payload 键（`title / applicants / pub_no / patent_type / pub_date / app_no / app_date / inventor / ipc`）适配器都填了。

元数据：

```python
id = "patent";  label = "国家知识产权局 · 专利公布公告"
categories = ("patent",)                       # 与 Category.PATENT 同值
channel = LOOKUP;  requires = {BROWSER};  captcha_kind = none
target_kinds = (ENTITY_NAME,);  ttl_days = 7;  version = "1"
```

### 4.2 覆盖边界（建议直接写进 caveats）

1. **只覆盖「已公布 / 已公告」的专利文献**：发明公布（申请公开）、发明授权、实用新型、外观设计。
   **未公开的申请、已撤回/驳回且未公布的、PCT 国际阶段**都查不到。所以"查不到"≠"没有专利"。
2. **`keyword_hit_estimate` 不是该企业的专利件数**。它是结果页 `共 N 页 × 每页条数` 的**关键词命中量级**，
   而源站把同一个词同时丢进 申请人/发明人/名称/摘要/地址/代理机构 做 OR 匹配（`isOr=True`）。
   实测「腾讯科技（深圳）有限公司」→ 18183 页 × 3 ≈ 54549，里面混着别人的、也混着只在摘要里出现的。
   只能当量级信号；**不能当作"腾讯有 5.4 万件专利"来展示**。
3. **只取结果第 1 页**（源站默认每页 3 条）→ 一次 lookup 最多返回 **3 条** `LicenseDraft`。
   更多要靠翻页，v1 未实现；`payload.total_pages` 保留在记录里说明"还有多少页"。
4. **"最新"也未必最新**：页面自己写「一种专利类型查询结果超过 10000 条则不再排序」。大企业命中远超 1 万条时，前 3 条不保证按公布日排序。
5. **申请人必须精确等值**（归一化后）：命中行里必须有一条申请人的 `normalize_name` 值 == 查询名称的归一化值；一个都不等 → 抛 `SourceUnavailable`（不给结论），**不会**把模糊命中当结果。多申请人按 `;` / `；` 拆开逐个比。
6. **状态一律 `unknown`**：公告只证明该文献已公开，**不代表专利当前有效**（年费、无效、权利转移都要查专利登记簿 = pss-system，需登录）。`expires_at = None`。
7. **检索词用原样输入**（不是 `ctx.query_value`）：`query_value` 会把全角括号折成半角（`（深圳）`→`(深圳)`），而源站存的是全角。比对时才用归一化值。
8. **依赖 Playwright + 系统 Edge**；没有浏览器 → `SourceBlocked`。一次查询启动一次页面会话（约 3–6 秒），不要并发打。
9. **`ttl_days = 7`**：周批次（每周二、周五）。刚申请/刚公告的可能还在路上。

### 4.3 LicenseDraft 字段映射

| LicenseDraft 字段 | 来源 | 说明 |
|---|---|---|
| `license_no_raw` | `申请公布号`（缺失退化 `申请号`） | 如 `CN123305435A`；不自己归一化 |
| `scope` | `{类型} · {标题}`，多申请人追加 `· 申请人：A、B` | 如 `发明公布 · 游戏对局匹配方法…` |
| `status` | 固定 `unknown` | 见边界 6 |
| `issued_at` | `申请公布日`（公布日） | 形如 `2026.12.18` |
| `expires_at` | `None` | 源站没有 |
| `authority` | `国家知识产权局` | |
| `confidence` | 有公布号 `0.95`；缺公布号退 `0.8` | |
| `payload` | `patent_type / title / pub_no / pub_date / app_no / app_date / applicants[] / inventor / ipc / total_pages / page_size / keyword_hit_estimate / source_url` | 与 `category_fields.py` 的 PATENT 列对齐 |

### 4.4 实测结果（2026-12-21）

```
腾讯科技（深圳）有限公司 → 3 条
  CN123305435A | unknown | 2026.12.18 | 发明公布 · 游戏对局匹配方法、装置、计算机设备及存储介质
  CN123313222A | unknown | 2026.12.18 | 发明公布 · 导航推荐方法、装置、设备、介质及程序产品
  CN123320563A | unknown | 2026.12.18 | 发明公布 · 图像处理方法、装置及计算机设备、存储介质、程序产品
  total_pages=18183 page_size=3 keyword_hit_estimate=54549

不存在的某某某科技有限责任公司 → 0 条（负证据）
华为技术有限公司 → 3 条（lead 复测：CN123326335A 等）
```

### 4.5 复现

```powershell
$env:PYTHONPATH = "E:\QualiQuery\src"
# 逐入口探活（headless；瑞数站点会显示"空页面"，加 --headed 区分"检测"与"需登录"）
python scripts\probe_ip_sources.py check
# 跑适配器本体（真的开浏览器、真的查）
python scripts\probe_ip_sources.py epub "腾讯科技（深圳）有限公司"
# 不联网的契约测试
python -m pytest tests\test_patent.py -q      # 21 passed
python -m pytest -q                            # 调研时点（2026-12-21 19:50）全量 320 passed
```

---

## 五、明确判断

**专利可以进 v1（`patent` 适配器已落地，免登录/免验证码/可按企业全称实时查，全国覆盖，周批次）；软著不能进 v1。**

卡点在软著这边：中国版权保护中心把网页版登记公告**整站停机**了（只剩「请扫二维码，通过 CPCC 微平台查询」），
而登录版的「中国版权登记查询服务平台」**既要账号、又挂腾讯防水墙、还强制「登记号 + 关键词」双填** ——
也就是说**"公司名 → 软著"这条查询路径在当前官方侧根本不存在**，不是我们没找到入口，也不是验证码能解决的问题。
`core/institutions.py` 里「软件著作权」口径保留为未接入（`softcopy_pending`）是对的，不要给它接假源。
