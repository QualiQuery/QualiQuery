"""按资质类别定义「结果表该显示哪些列」。

为什么放在后端：列定义一改就要发前端版本，成本太高；而且字段名是适配器产出的事实，
应该跟适配器住在一起。前端只负责按这份定义渲染（`/api/schema`）。

约定：
- `key` 支持点路径，`payload.algName` 表示 `record.payload["algName"]`；
- `wrap: true` → 允许换行，**禁止 ellipsis 截断**（长文本列必须带这个）；
- `enum` → 码值转中文；
- `link` → 模板，`{value}` 会被替换；只在确认公开可访问时给；
- `tag: true` → 渲染成状态标签；
- `fallback_keys` → 依次尝试，取第一个非空（不同源同类别字段名不一致时用）。
"""

from __future__ import annotations

from typing import Any

from qualiquery.core.categories import Category

STATUS_LABELS = {
    "valid": "有效",
    "expired": "已过期",
    "revoked": "已注销",
    "unknown": "未知",
    "not_listed": "未列入（本次观测）",
}

# 只留「数据源」：观测时间在同一批结果里是同一个值，放在表格里纯属噪音
# （结果区顶部已有耗时/来源，抽屉里也有精确时间）。
COMMON_TAIL: list[dict[str, Any]] = [
    {
        "key": "status_basis",
        "label": "状态依据",
        "width": 0.9,
        "soft": True,
        "enum": {"source": "源站字段", "expiry": "有效期推算", "hit": "仅命中"},
    },
    {"key": "source_id", "label": "数据源", "width": 1.0, "soft": True},
]


def _col(
    key: str,
    label: str,
    *,
    width: float | None = None,
    wrap: bool = False,
    enum: dict[str, str] | None = None,
    link: str | None = None,
    tag: bool = False,
    soft: bool = False,
    array: bool = False,
    fallback_keys: list[str] | None = None,
) -> dict[str, Any]:
    out: dict[str, Any] = {"key": key, "label": label, "wrap": wrap}
    if width is not None:
        out["width"] = width
    if enum:
        out["enum"] = enum
    if link:
        out["link"] = link
    if tag:
        out["tag"] = True
    if soft:
        out["soft"] = True
    if array:
        out["array"] = True
    if fallback_keys:
        out["fallback_keys"] = fallback_keys
    return out


def _generic(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "columns": [
            _col("scope", "对象 / 主体", width=2.4, wrap=True, fallback_keys=["payload.name", "payload.company_name", "payload.subjectName"]),
            _col("license_no", "编号", width=1.6, wrap=True),
            _col("status", "状态", width=0.9, tag=True, enum=STATUS_LABELS),
            _col("issued_at", "起始 / 发证", width=1.1),
            _col("expires_at", "有效期至", width=1.1),
            _col("authority", "发证机关", width=1.6, wrap=True),
            *COMMON_TAIL,
        ],
    }


# 官方措辞（审计实测自列表页表头与前端 i18n 块），带「类」后缀
ALG_TYPE = {
    "PERSONALIZED_RECOMMEND": "个性化推送类",
    "GENERATIVE_SYNTHESIS": "生成合成类（深度合成）",
    "SORTING_AND_SELECTION": "排序精选类",
    "RETRIEVAL_FILTERING": "检索过滤类",
    "DISPATCH_DECISION": "调度决策类",
}

# 网信办的状态词表与内部状态不同：官方列表写「备案完成 / 备案注销」
BEIAN_STATUS = {
    "valid": "备案完成",
    "revoked": "备案注销",
    "expired": "已过期",
    "unknown": "未知",
    "not_listed": "未列入（本次观测）",
}

SUBJECT_NATURE = {"ORGANIZATION": "企业/组织", "PERSON": "个人"}

GENAI_TYPE = {"1": "备案", "2": "登记"}

# 区块链备案的 serviceContent 存的是角色码
BLOCKCHAIN_ROLE = {
    "TECH_PROVIDER": "技术提供方",
    "APP_OPERATOR": "应用运营商",
    "INFRA_PROVIDER": "基础设施提供方",
    "TECH_SUPPORT": "技术支持方",
}

CREDIT_LEVEL = {
    "0": "高级认证",
    "1": "认证",
    "B": "常规",
    "C": "失信",
    "DEC": "报关企业",
}


def _cac_algorithm(label: str) -> dict[str, Any]:
    return {
        "label": label,
        "status_enum": BEIAN_STATUS,
        "columns": [
            _col("payload.algName", "算法名称", width=3.0, wrap=True),
            _col("payload.subjectName", "主体", width=2.6, wrap=True),
            _col("license_no", "备案编号", width=1.6, wrap=True),
            _col("payload.algType", "算法类型", width=1.6, enum=ALG_TYPE),
            _col("payload.subjectNature", "主体性质", width=0.9, enum=SUBJECT_NATURE),
            _col("issued_at", "备案日期", width=1.0),
            _col("payload.serialNumber", "批次", width=0.6),
            _col("payload.announceContentFile", "公示内容", width=0.9,
                 link="https://beian.cac.gov.cn{value}"),
            _col("status", "当前备案状态", width=1.0, tag=True, enum=BEIAN_STATUS),
            *COMMON_TAIL,
        ],
    }


CATEGORY_SCHEMA: dict[str, dict[str, Any]] = {
    Category.ICP_BEIAN: {
        "label": "ICP 备案",
        "columns": [
            _col("payload.domain", "域名", width=1.8, wrap=True, fallback_keys=["scope"]),
            _col("payload.unitName", "主办单位", width=2.4, wrap=True),
            _col("payload.natureName", "单位性质", width=1.0),
            _col("license_no", "备案号", width=1.6, wrap=True),
            _col("payload.serviceName", "服务名称", width=1.6, wrap=True),
            _col("payload.version", "版本", width=0.7),
            _col("issued_at", "审核通过", width=1.1),
            _col("payload.blackListLevel", "威胁等级", width=0.8),
            *COMMON_TAIL,
        ],
    },
    Category.MPS_BEIAN: {
        "label": "公安联网备案",
        "columns": [
            _col("payload.webnm", "网站名称", width=1.8, wrap=True),
            _col("payload.maindm", "域名", width=1.6, wrap=True),
            _col("license_no", "公安备案号", width=1.8, wrap=True),
            _col("payload.unitnm", "主办单位", width=2.2, wrap=True),
            _col("payload.unittype", "单位类型", width=0.9),
            _col("payload.webtype", "网站类型", width=0.9),
            _col("payload.department", "备案机关", width=2.0, wrap=True),
            _col("payload.audittime", "审核时间", width=1.1),
            _col("payload.webSiteStr", "子域名", width=2.0, wrap=True, array=True),
            *COMMON_TAIL,
        ],
    },
    Category.ALGORITHM: _cac_algorithm("算法备案"),
    Category.DEEP_SYNTHESIS: _cac_algorithm("深度合成备案"),
    Category.GENAI: {
        "label": "生成式 AI 备案",
        "status_enum": BEIAN_STATUS,
        "columns": [
            _col("payload.modelName", "模型 / 服务", width=2.2, wrap=True),
            _col("payload.subjectName", "主体", width=2.2, wrap=True),
            _col("license_no", "备案编号", width=1.8, wrap=True),
            _col("payload.type", "类型", width=0.9, enum=GENAI_TYPE),
            _col("payload.registrationProvince", "备案 / 登记属地", width=0.9,
                 fallback_keys=["payload.registrationCity"]),
            _col("payload.filingDepart", "备案机关", width=1.8, wrap=True, fallback_keys=["payload.registrationDepart"]),
            _col("payload.useSituation", "适用场景", width=2.0, wrap=True),
            _col("issued_at", "备案日期", width=1.0),
            _col("status", "当前备案状态", width=1.0, tag=True, enum=BEIAN_STATUS),
            *COMMON_TAIL,
        ],
    },
    Category.BLOCKCHAIN: {
        "label": "区块链信息服务备案",
        "status_enum": BEIAN_STATUS,
        "columns": [
            _col("payload.serviceName", "服务名称", width=2.2, wrap=True),
            _col("payload.subjectName", "主体", width=2.2, wrap=True),
            _col("license_no", "备案编号", width=1.8, wrap=True),
            _col("payload.serviceContent", "服务角色 / 内容", width=2.4, wrap=True, enum=BLOCKCHAIN_ROLE),
            _col("issued_at", "备案日期", width=1.0),
            _col("status", "当前备案状态", width=1.0, tag=True, enum=BEIAN_STATUS),
            *COMMON_TAIL,
        ],
    },
    Category.VATSC: {
        "label": "增值电信业务经营许可",
        "columns": [
            _col("license_no", "许可证号", width=1.8, wrap=True),
            _col("payload.company_name", "企业名称", width=2.2, wrap=True, fallback_keys=["payload.COUNTERPART", "scope"]),
            _col("payload.ywzl", "业务种类", width=1.8, wrap=True, fallback_keys=["payload.PERM_CONTENT"]),
            _col("payload.fgfw", "覆盖范围", width=1.8, wrap=True),
            _col("payload.faren", "法定代表人", width=1.2, fallback_keys=["payload.LEGAL_REP_NAME"]),
            _col("issued_at", "发证 / 生效", width=1.1, fallback_keys=["payload.PERM_EFF_DATE"]),
            _col("expires_at", "有效期至", width=1.1, fallback_keys=["payload.PERM_END_DATE"]),
            _col("authority", "发证机关", width=1.8, wrap=True),
            _col("status", "状态", width=0.8, tag=True, enum=STATUS_LABELS),
            *COMMON_TAIL,
        ],
    },
    Category.CULTURE_OPERATION: {
        "label": "网络文化经营许可",
        "columns": [
            _col("payload.platform.name", "单位名称", width=2.2, wrap=True,
                 fallback_keys=["payload.publicity.名称", "scope"]),
            _col("license_no", "许可证号", width=1.8, wrap=True),
            _col("payload.publicity.单位类别", "单位类别", width=1.2,
                 fallback_keys=["payload.unit_type"]),
            _col("payload.publicity.类型", "企业类型", width=1.2),
            _col("payload.publicity.注册资本", "注册资本", width=1.2),
            _col("payload.publicity.发证机关", "发证机关", width=1.8, wrap=True,
                 fallback_keys=["authority"]),
            _col("payload.range", "经营范围", width=2.4, wrap=True,
                 fallback_keys=["payload.publicity.经营范围"]),
            _col("payload.publicity.首次发证日期", "首次发证", width=1.1),
            _col("issued_at", "有效期自", width=1.1, fallback_keys=["payload.validity_begin"]),
            _col("expires_at", "有效期至", width=1.1),
            _col("payload.platform.region2", "所属地区", width=1.2,
                 fallback_keys=["payload.platform.region1"]),
            _col("status", "状态", width=0.8, tag=True, enum=STATUS_LABELS),
            *COMMON_TAIL,
        ],
    },
    Category.CUSTOMS_CREDIT: {
        "label": "海关企业信用",
        "columns": [
            _col("payload.fullName", "企业名称", width=2.4, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "统一社会信用代码", width=1.8, wrap=True),
            _col("payload.creditLvl", "信用等级", width=1.1, enum=CREDIT_LEVEL, tag=True),
            _col("payload.customsCode", "海关注册编码", width=1.4),
            _col("payload.customsCodeName", "关区", width=1.4, wrap=True),
            _col("payload.creditLvlModfTime", "评定 / 列入日期", width=1.2, fallback_keys=["issued_at"]),
            *COMMON_TAIL,
        ],
    },
    Category.CUSTOMS_DECLARATION: {
        "label": "报关单位备案",
        "columns": [
            _col("payload.fullName", "企业名称", width=2.4, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "备案编号 / 信用代码", width=1.8, wrap=True),
            _col("payload.quaName", "资质类别", width=2.0, wrap=True),
            _col("payload.customsCode", "海关注册编码", width=1.4),
            _col("payload.customsCodeName", "关区", width=1.4, wrap=True),
            *COMMON_TAIL,
        ],
    },
    Category.MEDICAL_DEVICE_OPS: {
        "label": "医疗器械经营",
        "columns": [
            _col("scope", "企业名称", width=2.4, wrap=True),
            _col("license_no", "许可证 / 备案凭证号", width=2.0, wrap=True),
            _col("payload.经营方式", "经营方式", width=1.2, fallback_keys=["payload.businessMode"]),
            _col("issued_at", "发证日期", width=1.1),
            _col("expires_at", "有效期至", width=1.1),
            _col("authority", "发证机关", width=1.8, wrap=True),
            _col("status", "状态", width=0.8, tag=True, enum=STATUS_LABELS),
            *COMMON_TAIL,
        ],
    },
    Category.FOOD_PRODUCTION: _generic("食品生产许可"),
    Category.FOOD_BUSINESS: _generic("食品经营许可"),
    Category.PATENT: {
        "label": "专利公布公告",
        "columns": [
            _col("payload.title", "标题", width=3.0, wrap=True),
            _col("payload.applicants", "申请人", width=2.2, wrap=True, array=True),
            _col("license_no", "公告号", width=1.4, wrap=True, fallback_keys=["payload.pub_no"]),
            _col("payload.patent_type", "类型", width=1.0),
            _col("payload.pub_date", "公告日", width=1.0, fallback_keys=["issued_at"]),
            _col("payload.app_no", "申请号", width=1.4),
            _col("payload.app_date", "申请日", width=1.0),
            _col("payload.inventor", "发明人", width=1.4, wrap=True),
            _col("payload.ipc", "IPC 分类", width=1.6, wrap=True),
            *COMMON_TAIL,
        ],
    },
    Category.SOFTWARE_COPYRIGHT: _generic("软件著作权"),
    Category.RADIO_TV_PRODUCTION: _generic("广播电视节目制作经营许可"),
}


def _cq_columns(license_label: str = "许可证 / 文书号", name_label: str = "许可名称") -> list[dict[str, Any]]:
    """重庆信用中国（cq_credit）的行政许可记录列定义。"""
    return [
        _col("license_no", license_label, width=1.8, wrap=True),
        _col("payload.COUNTERPART", "企业名称", width=2.2, wrap=True, fallback_keys=["scope"]),
        _col("payload.ADMI_PERM_DECI_WRIT_NAME", name_label, width=2.0, wrap=True),
        _col("payload.PERM_CONTENT", "许可内容", width=2.6, wrap=True),
        _col("issued_at", "生效日期", width=1.1, fallback_keys=["payload.PERM_EFF_DATE"]),
        _col("expires_at", "有效期至", width=1.1, fallback_keys=["payload.PERM_END_DATE"]),
        _col("authority", "许可机关", width=1.8, wrap=True, fallback_keys=["payload.PERM_INST"]),
        _col("payload.LEGAL_REP_NAME", "法定代表人", width=1.2),
        _col("status", "当前状态", width=0.9, tag=True, enum=STATUS_LABELS),
        _col("payload.DATA_SRC_UNIT", "数据来源单位", width=1.4, soft=True),
        _col("payload.DATA_DATE", "信息更新时间", width=1.1, soft=True),
        *COMMON_TAIL,
    ]


# 同一类别在不同渠道的字段名可能完全不同（例如增值电信：工信部实时 vs 发放名单 vs 重庆），
# 所以列定义支持按 source_id 覆盖。前端按 `records[].source_id` 选对应变体。
VARIANT_COLUMNS: dict[str, dict[str, list[dict[str, Any]]]] = {
    Category.VATSC: {
        "vatsc_batch": [
            _col("payload.company", "企业名称", width=2.2, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "许可证号", width=1.6, wrap=True),
            _col("payload.item", "申请事项", width=2.4, wrap=True),
            _col("payload.section", "名单分节", width=2.0, wrap=True),
            _col("payload.batch", "批次", width=1.2),
            _col("status", "状态", width=0.9, tag=True,
                 enum={"revoked": "已注销", "unknown": "未知（无有效期）", "valid": "有效"}),
            *COMMON_TAIL,
        ],
        "cq_credit": _cq_columns(),
    },
    Category.FOOD_PRODUCTION: {
        "samr_food": [
            _col("payload.producer", "生产者名称", width=2.4, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "许可证编号", width=1.8, wrap=True),
            _col("payload.uscc", "统一社会信用代码", width=1.6),
            _col("payload.legal_representative", "法定代表人", width=1.2),
            _col("payload.domicile", "住所", width=2.0, wrap=True),
            _col("payload.address", "生产地址", width=2.6, wrap=True),
            _col("payload.food_category", "食品分类", width=1.4, wrap=True),
            _col("authority", "发证机关", width=1.8, wrap=True),
            _col("issued_at", "发证日期", width=1.1),
            _col("expires_at", "有效期至", width=1.1),
            _col("payload.product_summary", "品种明细", width=2.4, wrap=True, array=True),
            *COMMON_TAIL,
        ],
        "cq_credit": _cq_columns(name_label="许可名称"),
    },
    Category.FOOD_BUSINESS: {"cq_credit": _cq_columns()},
    Category.MEDICAL_DEVICE_OPS: {
        "cq_credit": _cq_columns(),
        # 药监局的列表接口只回「编号 + 企业名称」，发证/有效期在详情页，适配器不取，
        # 所以这里只定义能拿到的东西——避免表格里出现一整列「—」。
        "nmpa_device": [
            _col("scope", "企业名称", width=2.6, wrap=True),
            _col("license_no", "许可证 / 备案凭证号", width=2.2, wrap=True),
            _col("category", "类型", width=1.0, enum={"medical_device_ops": "医疗器械经营"}),
            _col("status", "状态", width=0.8, tag=True, enum=STATUS_LABELS),
            *COMMON_TAIL,
        ],
    },
    Category.CUSTOMS_CREDIT: {
        "customs_credit": [
            _col("payload.fullName", "企业名称", width=2.4, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "统一社会信用代码", width=1.8, wrap=True, fallback_keys=["payload.socialCreditCode"]),
            _col("payload.creditLvl", "信用等级", width=1.1, enum=CREDIT_LEVEL, tag=True),
            _col("payload.customsCode", "海关注册编码", width=1.4),
            _col("payload.customsCodeName", "关区", width=1.4, wrap=True),
            _col("payload.creditLvlModfTime", "评定 / 列入日期", width=1.2, fallback_keys=["issued_at"]),
            *COMMON_TAIL,
        ],
    },
    Category.CULTURE_OPERATION: {
        "mct_culture": [
            _col("payload.platform.name", "单位名称", width=2.2, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "许可证号", width=1.8, wrap=True),
            _col("payload.publicity.单位类别", "单位类别", width=1.2, fallback_keys=["payload.unit_type"]),
            _col("payload.publicity.类型", "企业类型", width=1.2),
            _col("payload.publicity.注册资本", "注册资本", width=1.2),
            _col("payload.publicity.发证机关", "发证机关", width=1.8, wrap=True, fallback_keys=["authority"]),
            _col("payload.publicity.首次发证日期", "首次发证", width=1.1),
            _col("payload.market_type", "市场类型", width=1.2),
            _col("payload.range", "经营范围", width=2.6, wrap=True),
            _col("payload.validity_begin", "有效期自", width=1.1, fallback_keys=["issued_at"]),
            _col("expires_at", "有效期至", width=1.1),
            _col("payload.legal_representative", "法定代表人", width=1.2),
            _col("payload.address", "住所", width=2.0, wrap=True),
            _col("payload.platform.region2", "所属地区", width=1.2, fallback_keys=["payload.platform.region1"]),
            *COMMON_TAIL,
        ],
    },
    Category.RADIO_TV_PRODUCTION: {
        "nrta_radio_tv": [
            _col("payload.seq", "序号", width=0.6),
            _col("payload.name", "机构名称", width=2.4, wrap=True, fallback_keys=["scope"]),
            _col("license_no", "许可证号", width=1.6, wrap=True),
            _col("payload.uscc", "统一社会信用代码", width=1.8),
            _col("payload.batch", "名录批次", width=1.4),
            _col("payload.as_of", "数据截止", width=1.1),
            _col("payload.published_at", "发布日期", width=1.2),
            *COMMON_TAIL,
        ],
    },
}


def schema_payload() -> dict[str, Any]:
    return {
        "categories": {
            str(key): {
                "id": str(key),
                **value,
                "variants": {
                    source: {"columns": cols}
                    for source, cols in VARIANT_COLUMNS.get(key, {}).items()
                },
            }
            for key, value in CATEGORY_SCHEMA.items()
        },
        "status_labels": STATUS_LABELS,
    }
