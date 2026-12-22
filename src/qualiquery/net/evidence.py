"""证据存储：原始响应落盘 + sha256（DESIGN §7）。

适配器不负责写文件——只有这里写。这样"证据"是可审计的横切能力，
而不是散落在每个适配器里的一段 ``open()``。
"""

from __future__ import annotations

import gzip
import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from qualiquery.core.config import store


@dataclass(slots=True)
class EvidenceRef:
    id: str
    sha256: str
    path: str
    size: int


def _evidence_dir() -> Path:
    now = datetime.now(UTC)
    path = store.data_dir / "evidence" / f"{now:%Y-%m}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_raw(payload: bytes, *, prefix: str = "resp") -> EvidenceRef:
    """把原始响应 gzip 落盘，返回引用。``view`` 接口可按 id 取回。"""
    digest = hashlib.sha256(payload).hexdigest()
    evidence_id = f"{prefix}_{uuid.uuid4().hex[:16]}"
    target = _evidence_dir() / f"{evidence_id}.gz"
    compressed = gzip.compress(payload)
    target.write_bytes(compressed)
    return EvidenceRef(id=evidence_id, sha256=digest, path=str(target), size=len(compressed))


def load_raw(path: str) -> bytes:
    return gzip.decompress(Path(path).read_bytes())

