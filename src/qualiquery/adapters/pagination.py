"""来源分页信息。保留源站报告的总数，即使它和翻页标记不一致。"""

from __future__ import annotations

from typing import Any


def _number(value: Any) -> int | None:
    try:
        number = int(value)
    except (ValueError, TypeError):
        return None
    return number if number >= 0 else None


def page_info(data: dict[str, Any], returned: int, page: Any, size: Any) -> dict[str, Any]:
    """兼容工信部和网信办的不同字段。单页未取全时不自动追加外部请求。"""
    total = _number(data.get("total", data.get("totalSum")))
    pages = _number(data.get("pages", data.get("totalPage")))
    requested = _number(page) or 1
    current = _number(data.get("pageNum", data.get("page"))) or requested
    page_size = _number(data.get("pageSize", data.get("perPage"))) or _number(size)
    info: dict[str, Any] = {"returned": returned, "page": current}
    flags: list[bool] = []
    if total is not None:
        info["total"] = total
        if current == 1 or page_size:
            flags.append(total > (current - 1) * (page_size or 0) + returned)
    if pages is not None:
        flags.append(current < pages)
    if isinstance(data.get("hasNextPage"), bool):
        flags.append(data["hasNextPage"])
    if isinstance(data.get("isLastPage"), bool):
        flags.append(not data["isLastPage"])
    if current != requested or len(set(flags)) > 1 or (total is not None and total < returned):
        info["inconsistent"] = True
    if not flags and page_size and returned >= page_size:
        info["unknown_total"] = True
    info["truncated"] = any(flags) or (current > 1 and total != 0)
    return info
