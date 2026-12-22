"""请求/响应模型。字段名即前端契约（docs/DESIGN.md §8.2）。

序列化函数已下沉到 ``core/serializers.py``（MCP 工具要复用同一份字段映射），
这里只做 re-export，保持旧引用可用。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from qualiquery.core.serializers import job_to_dict, record_to_dict  # noqa: F401

__all__ = [
    "TargetPayload",
    "QueryRequest",
    "QueryAccepted",
    "BatchRequest",
    "LoginRequest",
    "ConfigUpdate",
    "record_to_dict",
    "job_to_dict",
]


class TargetPayload(BaseModel):
    value: str = Field(min_length=1)
    kind: Literal["domain", "entity_name", "uscc", "license_no", "app_name"] | None = None

    @field_validator("value", mode="before")
    @classmethod
    def strip_value(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError("请输入要查询的内容（至少 1 个字符）")
        return value


class QueryRequest(BaseModel):
    target: TargetPayload
    sources: list[str] | Literal["all"] = "all"
    mode: Literal["cache_only", "cache_then_refresh", "force_refresh"] = "cache_then_refresh"
    options: dict[str, Any] = Field(default_factory=dict)


class QueryAccepted(BaseModel):
    job_id: str
    resolved_target: dict[str, str]
    planned_sources: list[str]


class BatchRequest(BaseModel):
    type: str
    keywords: list[str] = Field(min_length=1, max_length=200)

    @field_validator("keywords", mode="before")
    @classmethod
    def clean_keywords(cls, value: object) -> object:
        if not isinstance(value, list):
            return value
        cleaned = [item.strip() for item in value if isinstance(item, str) and item.strip()]
        if not cleaned:
            raise ValueError("关键词不能为空")
        return cleaned
    pageNum: int | str | None = None
    pageSize: int | str | None = None


class LoginRequest(BaseModel):
    username: str
    password: str


class ConfigUpdate(BaseModel):
    config: dict[str, Any]
