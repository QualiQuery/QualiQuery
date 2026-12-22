# 字段矩阵：海关 / 药监 / 食品（官方 ↔ 我们）

> 生成时间：2026-12-20 14:5x（Asia/Shanghai）
> 后端：`http://127.0.0.1:8000`；取数事实由 lead 实测（见下方「我们的字段」表）。
> **证据分级**：✅ 本次/本机实测截图 ｜ ⚠️ 站点自身配置或官方答复，非页面表头 ｜ ❌ 未验证（附原因）。

---

## 1. 官方页列名

### 1.1 海关 · 中国海关企业进出口信用信息公示平台 `credit.customs.gov.cn`

**❌ 未验证 —— 站点 412，连真浏览器也进不去。**

| 尝试 | 结果 |
| --- | --- |
| `web_fetch GET https://credit.customs.gov.cn/` | HTTP **412** |
| 真 Chromium（channel=msedge，1560×1100，非 headless 伪装参数）`goto` | HTTP **412**，`document.title = 访问受限` |
| 渲染后页面正文 | 「应用安全防护系统 / 访问受到安全防护限制 / 您的请求可能存在异常行为，已触发网站安全策略，当前访问被拦截」，`事件ID: 9384-6526-4693`，「建议等待 1–3 小时后再试」 |

截图：![customs-official](</E:/QualiQuery/docs/research/shots/customs-official.png>)

→ **官方页面表头拿不到，不编列名。** 能拿到的是官方名录接口自带的行键（⚠️ JSON 键，不是表头）：

```
socialCreditCode  fullName  customsCode  customsCodeName  creditLvl  creditLvlModfTime  entSeqNo
```

> 注意：lead 消息里列的 `list / credit_code / credit_level` **不是官方字段**，是我们适配器注入的（`payload = {**row, "list": tag, "credit_code": …, "credit_level": level}`，见 [customs_credit/__init__.py](</E:/QualiQuery/src/qualiquery/adapters/customs_credit/__init__.py>) 第 354–360 行）。做字段矩阵时别把它们当官方口径。

等级口径（⚠️ 官方 12360 答复，非页面截图）：2026-04-01 起（海关总署令第 282 号）信用等级由 3 类改 5 类 —— 高级认证 / 认证 / 常规 / 失信 / 严重失信，**前两类即 AEO**。

### 1.2 药监 · 国家药监局数据查询 `datasearch.nmpa.gov.cn`

**⚠️ 首页/分类页可达，结果列表表头未截到。**

- ✅ 医疗器械模块的分类页已核对（15 个数据集入口，含「医疗器械经营企业（许可）」「医疗器械经营企业（备案）」）：![02b-nmpa-medical-device-tab](</E:/QualiQuery/docs/research/shots/02b-nmpa-medical-device-tab.png>)。本次重新尝试点进「医疗器械经营企业（许可）」瓦片时 **Playwright locator 8s 超时**（headless 下瓦片未就绪），按 15 分钟时限放弃，未取得列表页截图。
- ⚠️ 字段语义来自站点自己的 `config/<itemId>.json`（`itemId` 从站点 `config/NMPA_DATA.json` 读出，记录于适配器注释，2026-12-20）：

| 数据集 | itemId | 列表列 | 详情页字段 |
| --- | --- | --- | --- |
| 医疗器械经营企业（许可） | `ff8080818046502f0180df06de3234d8` | `f0` 许可证编号 / `f1` 企业名称（**仅 2 列**，`f2` 是内部 dataId） | 发证部门 / 发证日期 / **有效期限** / **经营范围** |
| 医疗器械经营企业（备案） | `ff8080818046502f0180df094b2a3506` | `f0` 编号 / `f1` 企业名称（**仅 2 列**） | 备案部门 / 备案日期（备案无有效期，长期有效至注销） |

→ 官方**列表页**只有 2 列，与我们完全一致；差距全在**详情页**（见 §3）。

### 1.3 总局食品 · 食品生产许可获证企业信息查询平台 `spaqjg.e-cqs.cn/spscxk/`

**✅ 落地页无列名，真实列名在省局页。**

- ✅ 落地页（截图 [05-spaqjg-entry](</E:/QualiQuery/docs/research/shots/05-spaqjg-entry.png>)）：32 个省级入口瓦片 + 「全国」，**一个表的列都没有**，页脚原文「本系统的食品生产许可证信息来源于各地发证机关，涉及许可证信息不全或信息有误，请联系发证机关进行修改！」。
- ✅ 省局列表页（甘肃，截图 [03-gansu-food-production](</E:/QualiQuery/docs/research/shots/03-gansu-food-production.png>)）**7 列**：

  `序号 ｜ 生产者名称 ｜ 生产地址 ｜ 许可证编号 ｜ 发证日期 ｜ 有效期至 ｜ 操作(查看)`
  查询条件 3 个：生产者名称 / 统一社会信用代码 / 许可证编号；页脚「共有记录: 3255」。
- ✅ 详情页（截图 [03c-gansu-detail](</E:/QualiQuery/docs/research/shots/03c-gansu-detail.png>)）**10 个字段 + 产品明细 4 列**：

  `生产者名称 ｜ 统一社会信用代码 ｜ 法定代表人（负责人）｜ 住所 ｜ 生产地址 ｜ 食品分类 ｜ 许可证编号 ｜ 发证机关 ｜ 发证日期 ｜ 有效期至`
  产品明细：`食品、食品添加剂类别 ｜ 类别编号 ｜ 类别名称 ｜ 品种明细`

### 1.4 附带：食品经营（重庆信用中国，我们的 `cq_credit` 源）

✅ 详情页「行政许可」页签 **13 列**（截图 [04-cq-food-business](</E:/QualiQuery/docs/research/shots/04-cq-food-business.png>)）：

`行政许可决定文书名称 ｜ 行政许可决定文书号 ｜ 许可证书名称 ｜ 许可编号 ｜ 许可内容 ｜ 许可决定日期 ｜ 许可有效期自 ｜ 许可有效期至 ｜ 许可机关 ｜ 当前状态 ｜ 数据来源单位 ｜ 数据来源单位代码 ｜ 信息更新时间`

---

## 2. 差异矩阵（字段 / 官方 / 我们 / 建议列名）

### 2.1 海关企业信用 `customs_credit`

| 字段 | 官方 | 我们 | 建议列名 |
| --- | --- | --- | --- |
| 企业名称 | `fullName`（接口键） | ✅ `payload.fullName` | 企业名称 |
| 统一社会信用代码 | `socialCreditCode` | ✅（列在 `license_no` 上，带 fallback） | 统一社会信用代码 |
| 信用等级 | `creditLvl` ∈ 0/1/B/C；严重失信名单无码值 | ✅ `payload.creditLvl` + 中文 | 信用等级 |
| 海关注册编码 | `customsCode` | ✅ | 海关注册编码 |
| 关区 / 主管海关 | `customsCodeName` | ✅ | 关区 |
| 等级评定（变更）时间 | `creditLvlModfTime` | ✅ | 评定 / 列入日期 |
| **AEO 认证日期** | 名录层**没有**；公示页详情页是否有未验证（412） | ❌ 无 | **AEO 认证日期**（无数据则不出列） |
| **AEO 认证有效期** | 名录层**没有**（高级认证动态管理，无固定到期日） | ❌ 无（`expires_at=None`） | **认证有效期**（同上） |
| 列入原因 / 列入依据 | 严重失信名单行里有 `inReason` / `inCode` | ⚠️ 取到了，**但没定义列**（payload 里有、表格不显示） | 列入原因 / 列入依据 |
| 列入时间 | 严重失信名单 `inTime` | ⚠️ 被折叠进 `issued_at` | 列入日期 |
| 主管海关 | 严重失信名单 `depCodeChgName` | ⚠️ 被当 `authority` | 主管海关 |
| 记录内部序号 | `entSeqNo` | ✅ payload 里 | 不展示 |

我们当前展示 **8 列**（企业名称 / 统一社会信用代码 / 信用等级 / 海关注册编码 / 关区 / 评定·列入日期 / 数据源 / 观测时间）。

### 2.2 医疗器械经营（药监）`medical_device_ops`

| 字段 | 官方 | 我们 | 建议列名 |
| --- | --- | --- | --- |
| 企业名称 | `f1` | ✅ `scope` | 企业名称 |
| 许可证 / 备案编号 | `f0` | ✅ `license_no` | 许可证 / 备案凭证号 |
| 类型 | 数据集本身区分（许可 / 备案） | ✅ `category` | 类型 |
| 状态 | 详情页有注销/有效信息 | ⚠️ 恒为 `valid`（列表层不暴露） | 状态 |
| **发证部门** | 详情页 | ❌ 无 | **发证机关** |
| **发证日期** | 详情页 | ❌ 无 | **发证日期** |
| **有效期限** | 详情页（备案无此项） | ❌ 无 | **有效期至** |
| **经营范围** | 详情页 | ❌ 无 | **经营范围** |
| **经营方式** | 详情页公开字段口径（批发 / 零售 / 批零兼营）⚠️ 未经本次页面截图确认 | ❌ 无 | **经营方式** |

我们当前展示 **6 列**（企业名称 / 编号 / 类型 / 状态 / 数据源 / 观测时间）。

### 2.3 食品生产许可 `food_production`（源 `samr_food`）

| 字段 | 官方（省局页） | 我们 | 建议列名 |
| --- | --- | --- | --- |
| 生产者名称 | ✅ 列表+详情 | ✅ `payload.producer` | 生产者名称 |
| 许可证编号 | ✅ 列表+详情 | ✅ `license_no` | 许可证编号 |
| 生产地址 | ✅ 列表+详情 | ✅ `payload.address` | 生产地址 |
| 发证日期 | ✅ 列表+详情 | ✅ `issued_at` | 发证日期 |
| 有效期至 | ✅ 列表+详情 | ✅ `expires_at` | 有效期至 |
| **统一社会信用代码** | ✅ 详情 | ❌ | **统一社会信用代码** |
| **法定代表人（负责人）** | ✅ 详情 | ❌ | **法定代表人** |
| **住所** | ✅ 详情 | ❌ | **住所** |
| **食品分类** | ✅ 详情 | ❌ | **食品分类** |
| **发证机关** | ✅ 详情 | ❌ | **发证机关** |
| **产品明细（4 列）** | ✅ 详情 | ❌ | **许可品种明细**（类别 / 类别编号 / 类别名称 / 品种明细 合并一列展示） |

我们当前展示 **7 列**（生产者名称 / 许可证编号 / 生产地址 / 发证日期 / 有效期至 / 数据源 / 观测时间）。

### 2.4 食品经营许可 `food_business`（源 `cq_credit`）

| 字段 | 官方 | 我们 | 建议列名 |
| --- | --- | --- | --- |
| 行政许可决定文书名称 | ✅ | ✅ `ADMI_PERM_DECI_WRIT_NAME` | 许可名称 |
| 行政许可决定文书号 | ✅ | ✅ `license_no` | 许可证 / 文书号 |
| 许可内容 | ✅ | ✅ `PERM_CONTENT` | 许可内容 |
| 许可有效期自 | ✅ | ✅ `PERM_EFF_DATE` → `issued_at` | 生效日期 |
| 许可有效期至 | ✅ | ✅ `PERM_END_DATE` → `expires_at` | 有效期至 |
| 许可机关 | ✅ | ✅ `PERM_INST` → `authority` | 许可机关 |
| 法定代表人 | ⚠️ 详情页有 `LEGAL_REP_NAME` | ✅ | 法定代表人 |
| 当前状态 | ✅ | ✅ `CRNT_STATE` | 当前状态 |
| 许可证书名称 | ✅（本例为「-」） | ❌ | 许可证书名称 |
| 许可编号 | ✅（本例为「-」） | ❌ | 许可编号 |
| **数据来源单位** | ✅ | ❌ | **数据来源单位** |
| **数据来源单位代码** | ✅ | ❌ | **数据来源单位代码** |
| **信息更新时间** | ✅ | ❌ | **信息更新时间** |
| 许可决定日期 | ✅ | ⚠️ 与有效期自同源，未单列 | 许可决定日期 |

我们当前展示 **11 列**。

---

## 3. 官方有、我们没有的字段（按补齐价值排序）

1. **海关 · AEO 认证日期 / 高级认证有效期** —— 目录（名录）层确实**没有**这两个字段，`creditLvlModfTime` 只是「等级最近评定/变更时间」，**不能当 AEO 认证日期用**。当前 `customs_credit.caveats` 已写明「名录只公示当前等级，没有有效期字段」，结论保持不变；若业务必须要 AEO 发证日期，只能等公示页能进（412 解除）后从详情页取，**现在补不了，别造列**。
2. **药监 · 发证日期 / 有效期至 / 发证机关 / 经营范围 / 经营方式** —— 官方**列表接口只有 2 列**，其余全在详情页（`f2` dataId 点进去）。补齐路径：拿到 `f2` 后调站点自己的详情接口（页内 `pajax.hasTokenGet`），每个企业多一次请求；代价是 18s/次的量级再翻倍，且本就不稳定（见 §5）。建议**不补**，改为在 `caveats` 与 UI 上明示「列表层只公示编号+企业名称」。
3. **食品生产 · 统一社会信用代码 / 法定代表人 / 住所 / 食品分类 / 发证机关 / 产品明细** —— 全在省局详情页（列表页只有 5 个实体列）。这是四家里**最值得补**的一组：一次详情请求换 6 个字段，且详情页是服务端渲染的静态 HTML，无风控。
4. **食品经营（重庆）· 数据来源单位 / 数据来源单位代码 / 信息更新时间** —— 同一条记录里已有，只是没进列定义，**零成本可补**。
5. **海关严重失信名单 · 列入原因 / 列入依据 / 主管海关** —— 已在 payload 里（`inReason` / `inCode` / `depCodeChgName`），只是被折叠进 `issued_at` / `authority`，**零成本可补**。

---

## 4. 列定义 JSON（四段，可直接替换 `category_fields.py` 对应条目）

```json
{
  "credit_level_enum": {
    "0": "高级认证企业",
    "1": "认证企业",
    "B": "常规企业",
    "C": "失信企业"
  },
  "credit_level_note": "0/1 即 AEO（高级认证 / 认证）；严重失信主体名单无码值，整张名单即「严重失信企业」，由适配器直接写入 credit_level，故 enum 不含该值。",

  "customs_credit": {
    "label": "海关企业信用",
    "variants": {
      "customs_credit": [
        {"key": "payload.fullName", "label": "企业名称", "width": 2.4, "wrap": true, "fallback_keys": ["scope"]},
        {"key": "license_no", "label": "统一社会信用代码", "width": 1.8, "wrap": true, "fallback_keys": ["payload.socialCreditCode"]},
        {"key": "payload.creditLvl", "label": "信用等级", "width": 1.1, "wrap": false, "tag": true,
         "enum": {"0": "高级认证企业", "1": "认证企业", "B": "常规企业", "C": "失信企业"}},
        {"key": "payload.customsCode", "label": "海关注册编码", "width": 1.4, "wrap": false},
        {"key": "payload.customsCodeName", "label": "关区", "width": 1.4, "wrap": true},
        {"key": "payload.creditLvlModfTime", "label": "评定 / 列入日期", "width": 1.2, "wrap": false, "fallback_keys": ["issued_at"]},
        {"key": "source_id", "label": "数据源", "width": 1.2, "wrap": false, "soft": true},
        {"key": "observed_at", "label": "观测时间", "width": 1.2, "wrap": false, "soft": true, "datetime": true}
      ]
    }
  },

  "medical_device_ops": {
    "label": "医疗器械经营",
    "variants": {
      "nmpa_device": [
        {"key": "scope", "label": "企业名称", "width": 2.6, "wrap": true},
        {"key": "license_no", "label": "许可证 / 备案凭证号", "width": 2.2, "wrap": true},
        {"key": "category", "label": "类型", "width": 1.0, "wrap": false, "enum": {"medical_device_ops": "医疗器械经营"}},
        {"key": "status", "label": "状态", "width": 0.8, "wrap": false, "tag": true,
         "enum": {"valid": "有效", "expired": "已过期", "revoked": "已注销", "unknown": "未知"}},
        {"key": "source_id", "label": "数据源", "width": 1.2, "wrap": false, "soft": true},
        {"key": "observed_at", "label": "观测时间", "width": 1.2, "wrap": false, "soft": true, "datetime": true}
      ]
    }
  },

  "food_production": {
    "label": "食品生产许可",
    "variants": {
      "samr_food": [
        {"key": "payload.producer", "label": "生产者名称", "width": 2.4, "wrap": true, "fallback_keys": ["scope"]},
        {"key": "license_no", "label": "许可证编号", "width": 1.8, "wrap": true},
        {"key": "payload.address", "label": "生产地址", "width": 2.6, "wrap": true},
        {"key": "issued_at", "label": "发证日期", "width": 1.1, "wrap": false},
        {"key": "expires_at", "label": "有效期至", "width": 1.1, "wrap": false},
        {"key": "source_id", "label": "数据源", "width": 1.2, "wrap": false, "soft": true},
        {"key": "observed_at", "label": "观测时间", "width": 1.2, "wrap": false, "soft": true, "datetime": true}
      ]
    }
  },

  "food_business": {
    "label": "食品经营许可",
    "variants": {
      "cq_credit": [
        {"key": "license_no", "label": "许可证 / 文书号", "width": 1.8, "wrap": true},
        {"key": "payload.COUNTERPART", "label": "企业名称", "width": 2.2, "wrap": true, "fallback_keys": ["scope"]},
        {"key": "payload.ADMI_PERM_DECI_WRIT_NAME", "label": "许可名称", "width": 2.0, "wrap": true},
        {"key": "payload.PERM_CONTENT", "label": "许可内容", "width": 2.6, "wrap": true},
        {"key": "issued_at", "label": "生效日期", "width": 1.1, "wrap": false, "fallback_keys": ["payload.PERM_EFF_DATE"]},
        {"key": "expires_at", "label": "有效期至", "width": 1.1, "wrap": false, "fallback_keys": ["payload.PERM_END_DATE"]},
        {"key": "authority", "label": "许可机关", "width": 1.8, "wrap": true, "fallback_keys": ["payload.PERM_INST"]},
        {"key": "payload.LEGAL_REP_NAME", "label": "法定代表人", "width": 1.2, "wrap": false},
        {"key": "status", "label": "当前状态", "width": 0.9, "wrap": false, "tag": true,
         "enum": {"valid": "有效", "expired": "已过期", "revoked": "已注销", "unknown": "未知"}},
        {"key": "source_id", "label": "数据源", "width": 1.2, "wrap": false, "soft": true},
        {"key": "observed_at", "label": "观测时间", "width": 1.2, "wrap": false, "soft": true, "datetime": true}
      ]
    }
  }
}
```

> 四段与现有 `CATEGORY_SCHEMA` / `VARIANT_COLUMNS` 的 key 一一对应（`customs_credit` / `medical_device_ops` / `food_production` / `food_business`），字段路径沿用 `payload.*` 与 `fallback_keys`，可直接搬进 [category_fields.py](</E:/QualiQuery/src/qualiquery/core/category_fields.py>) 所属代码而不改前端。**没有数据的字段一律不进列**（否则表格会出现整列「—」），补齐路径见 §3。

---

## 5. nmpa 不稳定：一句实测描述

**同一站点、同一接口、间隔约 50 秒的两次查询：`国药控股深圳有限公司` 约 18 秒返回 3 条（只有编号 + 企业名称），紧接着换 `国药控股广州有限公司` 等了约 50 秒后直接 `blocked`** —— 查询耗时从 18s 涨到 50s 且被风控拦下，说明它不是「慢」而是**在风控边缘抖动**，同批次连查必挂。因此药监渠道在编排层必须：单次限量、≥1.5s 间隔、失败即降级为「本次未取到」而不是重试。
