"""机构（部门）→ 数据源（渠道）→ 查询口径 的三层模型。

用户的诉求很明确：**部门只是给用户的分类**，一个「查询口径」可以由多个「数据源/渠道」
来满足（例：增值电信许可，既可以用工信部实时接口，也可以用重庆信用中国）。
所以结构是：

    Institution(部门)
      └── Channel(查询口径)          ← 用户选的是这一层
            └── SourceSpec(数据源/渠道) × N   ← 同一口径的不同实现，按顺序回退

前端默认选第一个 available 的渠道，也允许显式指定（`source` 字段）。
`available` / `auto` / `realtime` / `captcha` 全部由适配器注册表实时推导，
所以矩阵永远不会和代码不一致。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from qualiquery.adapters.registry import get_adapter

log = logging.getLogger("qualiquery.institutions")


@dataclass(frozen=True, slots=True)
class SourceSpec:
    """一个数据源（渠道）绑定：适配器 id + 传给它的参数。"""

    id: str
    label: str
    params: dict[str, Any] = field(default_factory=dict)
    note: str = ""

    def adapter(self):
        return get_adapter(self.id)

    @property
    def available(self) -> bool:
        return self.adapter() is not None

    def as_dict(self) -> dict[str, Any]:
        adapter = self.adapter()
        manual = adapter is not None and any(
            str(c) == "manual_once" for c in adapter.requires
        )
        return {
            "id": self.id,
            "label": self.label,
            "available": adapter is not None,
            "auto": (adapter is not None) and not manual,
            "realtime": adapter is not None and str(adapter.channel) == "lookup",
            "captcha": str(adapter.captcha_kind) if adapter else None,
            "note": self.note or (getattr(adapter, "auto_note", None) or ""),
            "caveats": list(adapter.caveats) if adapter else [],
        }


@dataclass(frozen=True, slots=True)
class Channel:
    """查询口径。用户在这一层做选择。"""

    id: str
    label: str
    desc: str
    placeholder: str
    sources: tuple[SourceSpec, ...]

    def primary(self) -> SourceSpec | None:
        for source in self.sources:
            if source.available:
                return source
        return None

    def as_dict(self) -> dict[str, Any]:
        sources = [s.as_dict() for s in self.sources]
        primary = self.primary()
        available = any(s["available"] for s in sources)
        return {
            "id": self.id,
            "label": self.label,
            "desc": self.desc,
            "placeholder": self.placeholder,
            "available": available,
            # 兼容旧前端与旧 API：source_id = 首选渠道
            "source_id": primary.id if primary else None,
            "params": dict(primary.params) if primary else {},
            "sources": sources,
            "caveats": [c for s in sources for c in s.get("caveats", [])][:4],
        }


@dataclass(frozen=True, slots=True)
class Institution:
    """部门，仅作分类展示。"""

    id: str
    label: str
    short: str
    desc: str
    accent: str
    channels: tuple[Channel, ...]

    def as_dict(self) -> dict[str, Any]:
        channels = [c.as_dict() for c in self.channels]
        return {
            "id": self.id,
            "label": self.label,
            "short": self.short,
            "desc": self.desc,
            "accent": self.accent,
            "available": any(c["available"] for c in channels),
            "channel_count": len(channels),
            "available_channel_count": sum(1 for c in channels if c["available"]),
            "channels": channels,
        }


def _icp(channel_id: str, label: str, desc: str, placeholder: str, icp_type: str) -> Channel:
    return Channel(
        id=channel_id,
        label=label,
        desc=desc,
        placeholder=placeholder,
        sources=(
            SourceSpec(id="miit_icp", label="工信部 ICP 备案接口", params={"icp_type": icp_type}),
        ),
    )


INSTITUTIONS: tuple[Institution, ...] = (
    Institution(
        id="miit",
        label="工业和信息化部",
        short="工信部",
        desc="ICP 备案、增值电信业务许可",
        accent="lapis",
        channels=(
            _icp("icp_web", "网站备案", "按域名、单位名称或备案号查询", "baidu.com 或 北京百度网讯科技有限公司", "web"),
            _icp("icp_app", "APP 备案", "按 APP 名称查询备案信息", "微信", "app"),
            _icp("icp_mapp", "小程序备案", "按小程序名称查询备案信息", "小程序名称", "mapp"),
            _icp("icp_kapp", "快应用备案", "按快应用名称查询备案信息", "快应用名称", "kapp"),
            _icp("icp_black", "违法违规查询", "违法违规网站 / APP / 小程序 / 快应用", "域名或应用名称", "bweb"),
            Channel(
                id="vatsc",
                label="增值电信业务经营许可",
                desc="按许可证编号或统一社会信用代码查询",
                placeholder="B1.B2-20235609 或 统一社会信用代码",
                sources=(
                    SourceSpec(
                        id="vatsc",
                        label="工信部实时查询",
                        note="工信部实时源；验证码长度以图片为准（可能为 7 位），需要按图输入",
                    ),
                ),
            ),
            Channel(
                id="vatsc_batch",
                label="许可发放名单（历史批次）",
                desc="工信部部级发证名单：申请过就一直有，不代表当前有效",
                placeholder="B1.B2-20235609 或 企业名称",
                sources=(
                    SourceSpec(
                        id="vatsc_batch",
                        label="工信部发放名单",
                        note="免验证码、~110ms；57,392 条。只含部级发证（B1/B2…），不含省级（渝/京/沪…）；无有效期信息",
                    ),
                ),
            ),
        ),
    ),
    Institution(
        id="cac",
        label="国家互联网信息办公室",
        short="网信办",
        desc="算法、深度合成、生成式 AI、区块链备案",
        accent="cyan",
        channels=(
            Channel("algorithm", "算法备案", "互联网信息服务算法备案", "算法名称、主体名称或备案编号",
                    (SourceSpec(id="cac_filing", label="新技术新应用备案系统", params={"categories": ["algorithm"]}),)),
            Channel("deep_synthesis", "深度合成备案", "深度合成服务算法备案", "算法名称、主体名称或备案编号",
                    (SourceSpec(id="cac_filing", label="新技术新应用备案系统", params={"categories": ["deep_synthesis"]}),)),
            Channel("genai", "生成式 AI 备案", "生成式人工智能服务备案 / 登记", "模型、服务名称或主体名称",
                    (SourceSpec(id="cac_filing", label="新技术新应用备案系统", params={"categories": ["genai"]}),)),
            Channel("blockchain", "区块链备案", "区块链信息服务备案", "服务名称或主体名称",
                    (SourceSpec(id="cac_filing", label="新技术新应用备案系统", params={"categories": ["blockchain"]}),)),
        ),
    ),
    Institution(
        id="mps",
        label="公安部",
        short="公安备案",
        desc="全国互联网安全管理服务平台",
        accent="indigo",
        channels=(
            Channel("mps_beian", "联网备案", "网站 / APP / 小程序公安联网备案", "域名或网站名称",
                    (SourceSpec(id="mps_beian", label="公安联网备案平台"),)),
        ),
    ),
    Institution(
        id="samr",
        label="国家市场监督管理总局",
        short="市场监管",
        desc="食品生产与经营许可",
        accent="amber",
        channels=(
            Channel("food_production", "食品生产许可", "食品生产许可获证企业", "企业名称",
                    (SourceSpec(id="samr_food", label="甘肃食品生产许可公示", params={"dataset": "production"},
                                note="当前仅覆盖甘肃省发证企业"),)),
            Channel("food_business", "食品经营许可", "食品经营许可（社会公众查询）", "统一社会信用代码（重庆主体）",
                    (SourceSpec(id="cq_credit", label="重庆信用中国", params={"categories": ["food_business"]},
                                note="免验证码；仅覆盖重庆主体"),)),
        ),
    ),
    Institution(
        id="nmpa",
        label="国家药品监督管理局",
        short="药监局",
        desc="医疗器械经营备案与许可",
        accent="violet",
        channels=(
            Channel("medical_device", "医疗器械经营", "经营备案 / 经营许可", "企业名称，或统一社会信用代码",
                    (
                        SourceSpec(id="nmpa_device", label="国家药监局数据查询", note="起浏览器过瑞数，单次 8–19 秒"),
                        SourceSpec(id="cq_credit", label="重庆信用中国", params={"categories": ["medical_device_ops"]},
                                   note="免验证码；仅覆盖重庆主体"),
                    )),
        ),
    ),
    Institution(
        id="customs",
        label="海关总署",
        short="海关",
        desc="报关单位备案、企业信用等级",
        accent="teal",
        channels=(
            Channel("customs_credit", "企业信用等级", "进出口信用信息公示", "企业名称或统一社会信用代码",
                    (SourceSpec(id="customs_credit", label="海关企业信用公示", params={"lists": "credit_high,credit_lost,credit_serious,declaration"},
                                note="本地索引，增量维护"),)),
            Channel("customs_declaration", "报关单位备案", "报关单位注册登记信息", "企业名称",
                    (SourceSpec(id="customs_credit", label="海关企业信用公示", params={"lists": "credit_high,credit_lost,credit_serious,declaration"},
                                note="本地索引，增量维护"),)),
        ),
    ),
    Institution(
        id="mct",
        label="文化和旅游部",
        short="文旅部",
        desc="网络文化经营许可证",
        accent="rose",
        channels=(
            Channel("culture_operation", "网络文化经营许可", "文化市场技术监管与服务平台", "企业名称或证号",
                    (SourceSpec(id="mct_culture", label="文旅部政务服务平台"),)),
        ),
    ),
    Institution(
        id="nrta",
        label="国家广播电视总局",
        short="广电总局",
        desc="广播电视节目制作经营许可",
        accent="orange",
        channels=(
            Channel("radio_tv", "节目制作经营许可", "持证单位名录", "机构名称",
                    (SourceSpec(id="nrta_radio_tv", label="总局持证单位名录",
                                note="年度名录快照；仅覆盖在京中央单位"),)),
        ),
    ),
    Institution(
        id="cnipa",
        label="国家知识产权局",
        short="知识产权",
        desc="专利公布公告、软件著作权登记",
        accent="cyan",
        channels=(
            Channel(
                id="patent_announce",
                label="专利公布公告",
                desc="按申请人或发明名称检索专利公布（实时，无需登录）",
                placeholder="企业名称或发明名称，如 华为技术有限公司",
                sources=(
                    SourceSpec(
                        id="patent",
                        label="知识产权局公布公告",
                        note="免验证码；覆盖已公布的发明/实用新型/外观设计，未公开的申请查不到",
                    ),
                ),
            ),
            Channel(
                id="software_copyright",
                label="软件著作权",
                desc="中国版权保护中心登记公告（源站维护中，暂未接入）",
                placeholder="企业名称或软件名称",
                sources=(
                    # 实测：ccopyright.com.cn 公告查询整站停机（提示改用 CPCC 微平台）；
                    # 登录版要「登记号 + 关键词」双填且挂腾讯防水墙。保留口径但无可用源，
                    # 前端显示为未接入——不假装能查。
                    SourceSpec(id="softcopy_pending", label="版权保护中心（维护中）"),
                ),
            ),
        ),
    ),
)


def list_institutions() -> list[dict[str, Any]]:
    return [inst.as_dict() for inst in INSTITUTIONS]


def find_channel(institution_id: str, channel_id: str) -> tuple[Institution, Channel] | None:
    for inst in INSTITUTIONS:
        if inst.id != institution_id:
            continue
        for channel in inst.channels:
            if channel.id == channel_id:
                return inst, channel
        return None
    return None


def find_source(
    institution_id: str, channel_id: str, source_id: str | None = None
) -> tuple[Institution, Channel, SourceSpec] | None:
    """解析出「该用哪个渠道」。显式给 source 且可用就用它，否则用首选渠道。"""
    found = find_channel(institution_id, channel_id)
    if found is None:
        return None
    institution, channel = found
    if source_id:
        for source in channel.sources:
            if source.id == source_id and source.available:
                return institution, channel, source
    primary = channel.primary()
    if primary is None:
        return None
    return institution, channel, primary
