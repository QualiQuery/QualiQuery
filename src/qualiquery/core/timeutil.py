"""时间序列化。

SQLite 不保存时区，``DateTime(timezone=True)`` 读回来仍是 naive。
直接把 naive 时间丢给前端，浏览器会按本地时区解析，凭空多出 8 小时
——这就是「运行中显示 480 分 1 秒」的根因（480min = UTC+8）。

约定：**库里所有时间都是 UTC**，出口一律带 ``+00:00``。
"""

from __future__ import annotations

from datetime import UTC, datetime


def as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def iso(value: datetime | None) -> str | None:
    """序列化成 ISO 8601（带偏移），前端 ``new Date()`` 才能算对差值。"""
    normalized = as_utc(value)
    return normalized.isoformat() if normalized else None


def iso_now() -> str:
    return datetime.now(UTC).isoformat()


def observation_time(value: str | None) -> datetime | None:
    """把缓存和适配器的 ISO 时间统一转为 UTC 后再写回 SQLite。"""
    if not value:
        return None
    try:
        return as_utc(datetime.fromisoformat(value))
    except (TypeError, ValueError):
        return None


def elapsed_ms(start: datetime | None, end: datetime | None) -> int | None:
    a, b = as_utc(start), as_utc(end)
    if a is None or b is None:
        return None
    return max(0, int((b - a).total_seconds() * 1000))
