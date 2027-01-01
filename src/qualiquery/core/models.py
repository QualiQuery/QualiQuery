"""领域模型的持久化形态（SQLAlchemy 2.0）。

设计对应 docs/DESIGN.md §2：Entity / LicenseRecord / Observation / Job。
``Entity`` 没有独立表——主体信息由 ``LicenseRecord.entity_key`` 聚合而来，
避免在 P0 阶段维护一张可能写错的「企业主表」（名称不能做主键，见 §2.2）。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class QueryHistory(Base):
    """参考项目 ``icp_history.db`` 的等价物（单条查询留痕）。"""

    __tablename__ = "query_history"
    __table_args__ = {"sqlite_autoincrement": True}  # 已删除的快照链接不能指向另一份新报告。

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    type: Mapped[str] = mapped_column(String(16), index=True)
    keyword: Mapped[str] = mapped_column(String(256), index=True)
    result_count: Mapped[int] = mapped_column(Integer, default=0)
    payload: Mapped[Any | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Job(Base):
    """一次查询作业。状态机：queued → running → (done|partial|failed)。"""

    __tablename__ = "jobs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    target: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    sources: Mapped[list[str]] = mapped_column(JSON, default=list)
    mode: Mapped[str] = mapped_column(String(24), default="cache_then_refresh")
    state: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    per_source: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)

    __table_args__ = (Index("ix_jobs_state_created", "state", "created_at"),)


class Observation(Base):
    """一次取数的证据。summary.evidence_kind 标注指纹对应的材料。"""

    __tablename__ = "observations"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    job_id: Mapped[str | None] = mapped_column(String(40), index=True, default=None)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    adapter_version: Mapped[str] = mapped_column(String(16), default="1")
    solver_version: Mapped[str | None] = mapped_column(String(16), default=None)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    request_digest: Mapped[str] = mapped_column(String(64), default="")
    http_status: Mapped[int] = mapped_column(Integer, default=0)
    response_sha256: Mapped[str] = mapped_column(String(64), default="")
    response_ref: Mapped[str | None] = mapped_column(Text, default=None)
    response_bytes: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[Any | None] = mapped_column(JSON, default=None)


class LicenseRecord(Base):
    """一条资质记录 = 资质矩阵的一个格子。"""

    __tablename__ = "license_records"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    job_id: Mapped[str | None] = mapped_column(String(40), index=True, default=None)
    entity_key: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    license_no_raw: Mapped[str] = mapped_column(String(128), default="")
    license_no_normalized: Mapped[str] = mapped_column(String(128), default="", index=True)
    scope: Mapped[str | None] = mapped_column(Text, default=None)
    status: Mapped[str] = mapped_column(String(16), default="unknown")
    status_basis: Mapped[str] = mapped_column(String(16), default="hit", server_default="hit")
    issued_at: Mapped[str | None] = mapped_column(String(32), default=None)
    expires_at: Mapped[str | None] = mapped_column(String(32), default=None)
    authority: Mapped[str | None] = mapped_column(String(128), default=None)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    observation_id: Mapped[str | None] = mapped_column(String(40), index=True, default=None)
    confidence: Mapped[float] = mapped_column(Float, default=0.8)
    cached: Mapped[bool] = mapped_column(Boolean, default=False)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    payload: Mapped[Any | None] = mapped_column(JSON, default=None)

    __table_args__ = (
        Index("ix_records_entity_category", "entity_key", "category"),
        Index("ix_records_lookup", "entity_key", "source_id", "license_no_normalized"),
    )


class IndexEntry(Base):
    """索引型数据源的本地快照（网信办 v3、广电 XLSX 等）。

    这是「Index-first」的落地：查询先打这张表，未命中再走实时接口（DESIGN §3.2）。
    """

    __tablename__ = "index_entries"

    # 复合索引：查询永远是「某个源 + 某个值」。只建单列 source_id 时，SQLite 会先扫
    # 该源的全部行再过滤（实测 50ms+，因为发放名单占了整表的 95%），复合索引才能直接定位。
    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    entity_name: Mapped[str] = mapped_column(String(256), index=True)
    entity_name_norm: Mapped[str] = mapped_column(String(256), index=True)
    entity_key: Mapped[str] = mapped_column(String(64), index=True)
    uscc: Mapped[str | None] = mapped_column(String(32), default=None, index=True)
    license_no_raw: Mapped[str] = mapped_column(String(128), default="")
    license_no_normalized: Mapped[str] = mapped_column(String(128), default="", index=True)
    batch: Mapped[str | None] = mapped_column(String(64), default=None)
    record_date: Mapped[str | None] = mapped_column(String(32), default=None)
    status: Mapped[str] = mapped_column(String(16), default="valid")
    payload: Mapped[Any | None] = mapped_column(JSON, default=None)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    __table_args__ = (
        # 无编号的名录按主体去重，空串不能成为整批机构共用的编号。
        Index("uq_index_number", "source_id", "category", "license_no_raw",
              unique=True, sqlite_where=text("license_no_raw <> ''")),
        Index("uq_index_unnumbered", "source_id", "category", "entity_key",
              unique=True, sqlite_where=text("license_no_raw = ''")),
        Index("ix_index_src_license", "source_id", "license_no_normalized"),
        Index("ix_index_name", "source_id", "entity_name_norm"),
    )


class SourceState(Base):
    """源的运行时健康度（参考项目只有内存日志，这里持久化，/sources 面板要用）。"""

    __tablename__ = "source_states"

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    total: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[int] = mapped_column(Integer, default=0)
    last_ok_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    last_error: Mapped[str | None] = mapped_column(Text, default=None)
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime, default=None)
    blocked_until: Mapped[datetime | None] = mapped_column(DateTime, default=None)


class ChangeEvent(Base):
    """资质变更事件（P3 监测用，P0 只建表不写）。"""

    __tablename__ = "change_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_key: Mapped[str] = mapped_column(String(64), index=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    license_no: Mapped[str] = mapped_column(String(128), default="")
    kind: Mapped[str] = mapped_column(String(24), default="changed")
    before: Mapped[Any | None] = mapped_column(JSON, default=None)
    after: Mapped[Any | None] = mapped_column(JSON, default=None)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class QueryCache(Base):
    """速查结果的短时缓存。键由 ``core.cache.make_key`` 生成。"""

    __tablename__ = "query_cache"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(String(64), index=True)
    payload: Mapped[Any | None] = mapped_column(JSON, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class IndexCursor(Base):
    """索引型源的水位线。

    ``cursor`` 的语义由适配器解释（对发放名单是「已覆盖到的最大公告 id」）。
    有了它，日常刷新只处理新增部分，不需要重建、也不需要单独维护一份仓库。
    """

    __tablename__ = "index_cursors"

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    cursor: Mapped[str] = mapped_column(String(64), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
