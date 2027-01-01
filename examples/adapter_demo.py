"""离线示例。安装项目后运行 python examples/adapter_demo.py，不访问真实站点。"""

import asyncio
import json
from unittest.mock import create_autospec

from qualiquery.adapters.base import Adapter, LicenseDraft, LicenseStatus, LookupContext
from qualiquery.core.categories import Category
from qualiquery.core.normalize import parse_target
from qualiquery.net.transport import HttpResult, ParseError, SourceUnavailable, Transport


class DemoAdapter(Adapter):
    id = "demo_device"
    label = "示例医疗器械名录（虚构）"
    categories = (Category.MEDICAL_DEVICE_OPS,)
    caveats = ("仅演示离线解析，所有内容均为虚构",)

    async def lookup(self, ctx: LookupContext) -> list[LicenseDraft]:
        response = await ctx.transport.get("https://example.invalid/records", params={"name": ctx.query_value})
        if not response.ok:
            raise SourceUnavailable(f"查询未完成，HTTP {response.status}")
        data = response.json()
        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            raise ParseError("缺少 records 列表")
        drafts = []
        for row in data["records"]:
            if not isinstance(row, dict) or not isinstance(row.get("number"), str) or not row["number"].strip():
                raise ParseError("记录缺少证号")
            valid = row.get("state") == "valid"
            drafts.append(
                LicenseDraft(
                    category=Category.MEDICAL_DEVICE_OPS,
                    license_no_raw=row["number"],
                    status=LicenseStatus.VALID if valid else None,
                    status_basis="source" if valid else "hit",
                    payload=row,
                )
            )
        return drafts


def fixture_context(data: dict, *, status: int = 200) -> LookupContext:
    text = json.dumps(data)
    transport = create_autospec(Transport, instance=True)
    transport.get.return_value = HttpResult(status, "https://example.invalid/records", text, text.encode())
    return LookupContext(target=parse_target("示例 器械（甲）"), transport=transport)


if __name__ == "__main__":
    context = fixture_context({"records": [{"number": "DEMO-001", "state": "valid"}, {"number": "DEMO-002"}]})
    for draft in asyncio.run(DemoAdapter().lookup(context)):
        print(draft.license_no_raw, draft.status or "unknown", draft.status_basis)
