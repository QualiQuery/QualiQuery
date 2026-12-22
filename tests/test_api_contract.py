"""API 边界契约：输入清洗与空查询不能泄漏索引数据。"""

import pytest
from pydantic import ValidationError

from qualiquery.api.schemas import BatchRequest, TargetPayload
from qualiquery.core.indexer import lookup_index


def test_target_payload_strips_and_rejects_blank():
    assert TargetPayload(value="  baidu.com  ").value == "baidu.com"
    with pytest.raises(ValidationError, match="请输入要查询的内容"):
        TargetPayload(value="   ")


def test_batch_keywords_strip_and_drop_blank():
    payload = BatchRequest(type="web", keywords=["  baidu.com ", "", "  "])
    assert payload.keywords == ["baidu.com"]
    with pytest.raises(ValidationError, match="关键词不能为空"):
        BatchRequest(type="web", keywords=["  ", ""])


@pytest.mark.asyncio
async def test_empty_index_lookup_returns_no_rows():
    assert await lookup_index("vatsc_batch", "   ") == []


def test_not_listed_status_is_part_of_backend_schema():
    from qualiquery.core.category_fields import STATUS_LABELS

    assert STATUS_LABELS["not_listed"] == "未列入（本次观测）"
