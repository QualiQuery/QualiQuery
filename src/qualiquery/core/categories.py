"""资质类别枚举与展示元数据。

新增一个资质类别时，**只需要改这个文件**：后端用它做校验与展示名，
前端 `CategoryTag` 组件的映射表是它的镜像（前端单独维护一份，因为前端不应 import 后端）。
"""

from __future__ import annotations

from enum import StrEnum


class Category(StrEnum):
    ICP_BEIAN = "icp_beian"
    MPS_BEIAN = "mps_beian"
    VATSC = "vatsc"
    ALGORITHM = "algorithm"
    DEEP_SYNTHESIS = "deep_synthesis"
    GENAI = "genai"
    BLOCKCHAIN = "blockchain"
    CULTURE_OPERATION = "culture_operation"
    RADIO_TV_PRODUCTION = "radio_tv_production"
    MEDICAL_DEVICE_OPS = "medical_device_ops"
    FOOD_PRODUCTION = "food_production"
    FOOD_BUSINESS = "food_business"
    CUSTOMS_DECLARATION = "customs_declaration"
    CUSTOMS_CREDIT = "customs_credit"
    PATENT = "patent"
    SOFTWARE_COPYRIGHT = "software_copyright"


CATEGORY_LABELS: dict[str, str] = {
    Category.ICP_BEIAN: "ICP 备案",
    Category.MPS_BEIAN: "公安联网备案",
    Category.VATSC: "增值电信业务经营许可",
    Category.ALGORITHM: "算法备案",
    Category.DEEP_SYNTHESIS: "深度合成备案",
    Category.GENAI: "生成式 AI 服务备案",
    Category.BLOCKCHAIN: "区块链信息服务备案",
    Category.CULTURE_OPERATION: "网络文化经营许可",
    Category.RADIO_TV_PRODUCTION: "广播电视节目制作经营许可",
    Category.MEDICAL_DEVICE_OPS: "医疗器械经营备案/许可",
    Category.FOOD_PRODUCTION: "食品生产许可",
    Category.FOOD_BUSINESS: "食品经营许可",
    Category.CUSTOMS_DECLARATION: "海关报关单位备案",
    Category.CUSTOMS_CREDIT: "海关企业信用等级",
    Category.PATENT: "专利公布公告",
    Category.SOFTWARE_COPYRIGHT: "软件著作权",
}


def category_label(value: str) -> str:
    return CATEGORY_LABELS.get(value, value)


def all_categories() -> list[str]:
    return list(Category)
