"""让贡献者的第一份适配器在每次 CI 中实际运行。"""

from pathlib import Path
from runpy import run_path

import pytest

from qualiquery.net.transport import ParseError, SourceUnavailable

demo = run_path(str(Path(__file__).resolve().parents[1] / "examples" / "adapter_demo.py"))
DemoAdapter = demo["DemoAdapter"]
fixture_context = demo["fixture_context"]


async def test_demo_hit():
    ctx = fixture_context({"records": [{"number": "DEMO-001", "state": "valid"}, {"number": "DEMO-002"}]})
    first, second = await DemoAdapter().lookup(ctx)
    ctx.transport.get.assert_awaited_once_with("https://example.invalid/records", params={"name": "示例器械(甲)"})
    assert (first.license_no_raw, first.status, first.status_basis) == ("DEMO-001", "valid", "source")
    assert (second.license_no_raw, second.status, second.status_basis) == ("DEMO-002", None, "hit")


async def test_demo_empty_list_is_a_miss():
    assert await DemoAdapter().lookup(fixture_context({"records": []})) == []


@pytest.mark.parametrize("data", [{}, {"records": None}, {"records": [{}]}, {"records": [{"number": " "}]}])
async def test_demo_invalid_payload_is_not_a_miss(data):
    with pytest.raises(ParseError):
        await DemoAdapter().lookup(fixture_context(data))


async def test_demo_http_error_is_not_a_miss():
    with pytest.raises(SourceUnavailable):
        await DemoAdapter().lookup(fixture_context({"records": []}, status=404))
