"""逐口径实测 + 列定义解析率自检。

做两件事：
1. 对每个「部门 / 口径 / 渠道」发一次真实查询，记录 ok、耗时、条数、错误类型；
2. 拿返回的第一条记录，按 `/api/schema` 的列定义逐列解析，统计每列**有多少列是空的**——
   空的列说明列定义写错了字段路径（或该源压根没这个字段），这是最容易被忽略的 bug。

用法::

    python scripts/field_coverage.py            # 打印
    python scripts/field_coverage.py docs/FIELD-COVERAGE.md
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import httpx  # noqa: E402

BASE = "http://127.0.0.1:8000"

# (部门, 口径, 渠道 or None, 输入)
SAMPLES: list[tuple[str, str, str | None, str]] = [
    ("miit", "icp_web", None, "baidu.com"),
    ("miit", "icp_app", None, "微信"),
    ("miit", "icp_mapp", None, "小红书"),
    ("miit", "icp_kapp", None, "微信"),
    ("miit", "icp_black", None, "baidu.com"),
    ("miit", "vatsc", None, "B1.B2-20235609"),
    ("miit", "vatsc_batch", None, "B1-20263548"),
    ("cac", "algorithm", None, "腾讯"),
    ("cac", "deep_synthesis", None, "腾讯"),
    ("cac", "genai", None, "腾讯"),
    ("cac", "blockchain", None, "腾讯"),
    ("mps", "mps_beian", None, "baidu.com"),
    ("samr", "food_production", None, "文县琪军油橄榄开发有限责任公司"),
    ("samr", "food_business", None, "91500107663584502W"),
    ("nmpa", "medical_device", None, "深圳迈瑞生物医疗电子股份有限公司"),
    ("nmpa", "medical_device", "cq_credit", "91500107663584502W"),
    ("customs", "customs_credit", None, "中国机械进出口（集团）有限公司"),
    ("customs", "customs_declaration", None, "青岛中海恒国际物流有限公司"),
    ("mct", "culture_operation", None, "完美世界（北京）网络技术有限公司"),
    ("nrta", "radio_tv", None, "华风气象传媒集团有限责任公司"),
]


def resolve(record: dict[str, Any], key: str, fallbacks: list[str] | None) -> Any:
    def get(path: str) -> Any:
        cur: Any = record
        for part in path.split("."):
            if not isinstance(cur, dict):
                return None
            cur = cur.get(part)
        return cur

    value = get(key)
    if value in (None, "", [], {}):
        for alt in fallbacks or []:
            value = get(alt)
            if value not in (None, "", [], {}):
                break
    return value


def main() -> None:
    schema = httpx.get(f"{BASE}/api/schema", timeout=20).json()["categories"]
    colleagues = httpx.get(f"{BASE}/api/institutions", timeout=20).json()["items"]
    label_of = {}
    for inst in colleagues:
        for ch in inst["channels"]:
            label_of[(inst["id"], ch["id"])] = ch["label"]

    lines = [
        "# 逐口径实测 + 列定义解析率",
        "",
        "由 `scripts/field_coverage.py` 生成。**空列 = 该列定义的字段路径在真实数据里不存在**，需要修 schema。",
        "",
        "| 部门 / 口径 / 渠道 | ok | 耗时 | 条数 | 错误 | 空列 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    details: list[str] = []
    totals = {"calls": 0, "ok": 0, "empty_cols": 0, "cols": 0}

    for inst_id, ch_id, source, value in SAMPLES:
        body: dict[str, Any] = {"value": value}
        if source:
            body["source"] = source
        started = time.perf_counter()
        try:
            resp = httpx.post(
                f"{BASE}/api/quick/{inst_id}/{ch_id}", json=body, timeout=180
            )
            data = resp.json()
        except Exception as exc:  # noqa: BLE001
            lines.append(f"| {inst_id}/{ch_id}/{source or '-'} | — | — | — | 请求异常 {exc} | — |")
            continue
        elapsed = int((time.perf_counter() - started) * 1000)
        totals["calls"] += 1

        records = data.get("records") or []
        err = (data.get("error") or {}).get("kind") or ""
        if data.get("ok") and records:
            totals["ok"] += 1

        empty: list[str] = []
        if records:
            first = records[0]
            category = str(first.get("category") or "")
            cat_schema = schema.get(category) or {}
            # 与前端同一条规则：优先用按 source_id 的变体
            variant = (cat_schema.get("variants") or {}).get(str(first.get("source_id") or ""))
            cols = (variant or {}).get("columns") or cat_schema.get("columns") or []
            for col in cols:
                if col.get("soft"):
                    continue  # 数据源/观测时间这类辅助列不参与解析率
                totals["cols"] += 1
                got = resolve(first, col["key"], col.get("fallback_keys"))
                if got in (None, "", [], {}):
                    empty.append(col["label"])
                    totals["empty_cols"] += 1
            details.append(
                f"\n### {label_of.get((inst_id, ch_id), ch_id)} · {inst_id}/{ch_id}"
                f"{('/' + source) if source else ''}\n"
                f"- 输入：`{value}`，{elapsed}ms，{len(records)} 条，类别 `{category}`\n"
                f"- 列：{'、'.join(c['label'] for c in cols)}\n"
                f"- **解析为空**：{'、'.join(empty) if empty else '（无）'}\n"
            )

        name = label_of.get((inst_id, ch_id), ch_id)
        suffix = f"/{source}" if source else ""
        lines.append(
            f"| {inst_id} · {name}{suffix} | {'✅' if data.get('ok') else '❌'} | {elapsed}ms "
            f"| {len(records)} | {err or '—'} | {'、'.join(empty) if empty else '—'} |"
        )

    lines += [
        "",
        f"合计：**{totals['ok']}/{totals['calls']}** 个调用拿到数据；"
        f"列解析空值 **{totals['empty_cols']}/{totals['cols']}**。",
        "",
        "## 明细",
        *details,
    ]
    text = "\n".join(lines)
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(text + "\n", encoding="utf-8")
        print(f"written {sys.argv[1]}")
    else:
        print(text)


if __name__ == "__main__":
    main()
