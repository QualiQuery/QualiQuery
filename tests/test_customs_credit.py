"""海关信用 / 报关单位备案（``customs_credit``）适配器契约测试（离线）。

样本来源：2026-12-20 本机实测 ``credit.customs.gov.cn`` 的**解密后**响应，
已脱敏（主体名、统一社会信用代码、entSeqNo、bizId 全部替换为同结构的假值），
字段集合、类型、层级与真实响应一致。见 ``tests/fixtures/customs_*.json``。

网络层（页面会话）用 ``FakeClient`` 回放；``_PageClient`` 用假 page 单独测。
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import pytest

from qualiquery.adapters import customs_credit as mod
from qualiquery.adapters.base import (
    Capability,
    Channel,
    LicenseDraft,
    LicenseStatus,
    LookupContext,
)
from qualiquery.adapters.customs_credit import (
    CREDIT_LEVELS,
    LISTS,
    PAGE_SIZE,
    QUERY_LIST,
    SERIOUS_LEVEL,
    CustomsCreditAdapter,
    _check,
    _PageClient,
    credit_draft,
    credit_label,
    declaration_draft,
    format_cursor,
    index_key,
    page_count,
    parse_cursor,
    row_drafts,
)
from qualiquery.core.categories import Category
from qualiquery.core.normalize import parse_target
from qualiquery.net.transport import ParseError, SourceBlocked, SourceUnavailable

FIX = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


def fixture(name: str) -> dict[str, Any]:
    return json.loads((FIX / f"customs_{name}.json").read_text("utf-8"))


def rows_of(name: str) -> list[dict[str, Any]]:
    body = fixture(name)["data"]
    key = "brokenPromisesRecordVos" if "brokenPromisesRecordVos" in body else "copInfoList"
    return body[key]


# ---------------------------------------------------------------- 脚手架
class FakeResponsePage:
    """假页面：固定返回给定的 evaluate 结果。"""

    def __init__(self, result: Any) -> None:
        self.result = result
        self.calls: list[tuple[str, Any]] = []

    async def evaluate(self, script: str, arg: Any = None) -> Any:
        self.calls.append((script[:20], arg))
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeSession:
    def __init__(self, page: Any) -> None:
        self.page = page


class FakeClient:
    """按 (接口路径, 名录参数, 页码) 回放解密后的 JSON；记录每次调用。"""

    def __init__(self, pages: dict[str, Any], *, fail_on: set[str] | None = None) -> None:
        self.pages = pages
        self.calls: list[dict[str, Any]] = []
        self.fail_on = fail_on or set()

    @staticmethod
    def key(path: str, body: dict[str, Any]) -> str:
        return "|".join(
            str(x) for x in (path, body.get("manaType"), body.get("tradeType"), body.get("curPage"))
        )

    async def post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"path": path, "body": body})
        key = self.key(path, body)
        if key in self.fail_on:
            raise SourceBlocked("模拟拦截", detail="访问受限")
        value = self.pages.get(key)
        if value is None:
            value = envelope([], page=int(body.get("curPage") or 1), total=0)
        if isinstance(value, Exception):
            raise value
        return value


def envelope(rows: list[dict[str, Any]], *, page: int = 1, total: int = 0,
             rows_key: str = "copInfoList") -> dict[str, Any]:
    return {
        "ok": True,
        "data": {
            "curPage": str(page),
            "totalPages": max(1, -(-total // PAGE_SIZE)),
            "pageSize": str(PAGE_SIZE),
            "totalCount": total,
            rows_key: rows,
        },
    }


def ctx_for(**params: Any) -> LookupContext:
    return LookupContext(
        target=parse_target("示例进出口有限公司"),
        transport=None,  # type: ignore[arg-type]  # 本适配器不经 Transport
        params={"min_interval": 0, **params},
    )


def page_key(spec_tag: str, page: int) -> str:
    spec = next(s for s in LISTS if s.tag == spec_tag)
    body = {**spec.body, "curPage": str(page), "pageSize": PAGE_SIZE}
    return FakeClient.key(spec.path, body)


@pytest.fixture()
def one_page_each():
    """四条名录各一页，各自带 fixture 的第一条真实行。"""
    pages: dict[str, Any] = {}
    for tag, name, key in (
        ("credit_high", "directory", "copInfoList"),
        ("credit_lost", "lostcredit", "copInfoList"),
        ("credit_serious", "serious", "brokenPromisesRecordVos"),
        ("declaration", "declaration", "copInfoList"),
    ):
        rows = rows_of(name)[:1]
        pages[page_key(tag, 1)] = envelope(rows, page=1, total=len(rows), rows_key=key)
    return pages


def install_client(monkeypatch: pytest.MonkeyPatch, client: FakeClient) -> list[str]:
    opened: list[str] = []

    @asynccontextmanager
    async def fake_open(url: str = mod.LIST_PAGE):
        opened.append(url)
        yield client

    monkeypatch.setattr(mod, "_open_client", fake_open)
    return opened


async def collect(adapter: CustomsCreditAdapter, client: FakeClient, **params: Any) -> list[LicenseDraft]:
    seq = adapter.refresh(params.pop("cursor", None), ctx_for(**params))
    return [draft async for draft in seq]


# ---------------------------------------------------------------- 元数据
def test_metadata_matches_index_channel_contract():
    adapter = CustomsCreditAdapter()
    assert adapter.id == "customs_credit"
    assert adapter.channel is Channel.INDEX
    assert set(adapter.categories) == {Category.CUSTOMS_CREDIT, Category.CUSTOMS_DECLARATION}
    assert adapter.target_kinds == (mod.TargetKind.ENTITY_NAME, mod.TargetKind.USCC)
    assert Capability.BROWSER in adapter.requires, "站点要过瑞数，必须声明浏览器能力"

    descriptor = CustomsCreditAdapter.descriptor().as_dict()
    assert descriptor["channel"] == "index"
    assert descriptor["captcha"] == "none"
    assert sorted(descriptor["categories"]) == ["customs_credit", "customs_declaration"]
    assert "browser" in descriptor["requires"]


def test_caveats_tell_the_truth_about_coverage():
    caveats = " ".join(CustomsCreditAdapter.caveats)
    assert "图形码" in caveats          # 实时单查未落地
    assert "瑞数" in caveats            # 为什么必须浏览器
    assert "有效期" in caveats          # 名录没有有效期
    assert "认证企业/常规企业" in caveats  # 这两级覆盖不全
    assert "非官方编号" in caveats


# ---------------------------------------------------------------- 码值
def test_credit_level_codes_are_the_ones_seen_on_the_site():
    assert CREDIT_LEVELS == {
        "0": "高级认证企业",
        "1": "认证企业",
        "B": "常规企业",
        "C": "失信企业",
    }
    assert SERIOUS_LEVEL == "严重失信企业"
    # 五类口径齐全（2026-04-01 起海关总署令第282号）
    assert set(CREDIT_LEVELS.values()) | {SERIOUS_LEVEL} == {
        "高级认证企业", "认证企业", "常规企业", "失信企业", "严重失信企业",
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("0", "高级认证企业"), ("1", "认证企业"), ("B", "常规企业"), ("C", "失信企业"),
     ("b", "常规企业"), ("", None), (None, None), ("Z", None)],
)
def test_credit_label(raw: Any, expected: str | None):
    assert credit_label(raw) == expected


# ---------------------------------------------------------------- 草稿映射
def test_credit_draft_from_directory_fixture():
    row = rows_of("directory")[0]
    draft = credit_draft(row, tag="credit_high")
    assert draft.category == Category.CUSTOMS_CREDIT
    assert draft.license_no_raw == row["socialCreditCode"]           # 信用记录的主体键
    assert draft.scope == f"{row['fullName']} · 高级认证企业"
    assert draft.issued_at == row["creditLvlModfTime"]                # 最近评定日期
    assert draft.expires_at is None                                   # 名录无有效期
    assert draft.authority == row["customsCodeName"]
    assert draft.status == LicenseStatus.VALID
    assert draft.payload["credit_code"] == "0"
    assert draft.payload["credit_level"] == "高级认证企业"
    assert draft.payload["list"] == "credit_high"


def test_credit_draft_from_lostcredit_fixture():
    row = rows_of("lostcredit")[0]
    draft = credit_draft(row, tag="credit_lost")
    assert draft.payload["credit_level"] == "失信企业"
    assert draft.issued_at == row["creditLvlModfTime"]


def test_credit_draft_from_serious_list_uses_inTime_and_has_no_code():
    row = rows_of("serious")[0]
    draft = credit_draft(row, tag="credit_serious")
    assert draft.scope == f"{row['nameSaic']} · 严重失信企业"
    assert draft.issued_at == row["inTime"]
    assert draft.authority == row["depCodeChgName"]
    assert draft.payload["credit_code"] is None
    assert draft.payload["inReason"] == row["inReason"]


def test_unknown_credit_code_stays_unknown_and_keeps_raw_code():
    draft = credit_draft({"socialCreditCode": "X1", "fullName": "某公司",
                          "creditLvl": "Q", "customsCodeName": "某关"}, tag="credit_high")
    assert draft.status == LicenseStatus.UNKNOWN
    assert draft.confidence < 0.95
    assert "Q" in draft.scope
    assert draft.payload["credit_code"] == "Q"


def test_declaration_draft_uses_composite_subject_key():
    row = rows_of("declaration")[0]
    draft = declaration_draft(row)
    assert draft.category == Category.CUSTOMS_DECLARATION
    assert draft.license_no_raw == f"{row['socialCreditCode']}/{row['quaName']}"
    assert draft.scope == f"{row['fullName']} · {row['quaName']}"
    assert draft.issued_at is None
    assert draft.authority == row["customsCodeName"]
    assert draft.status == LicenseStatus.VALID


def test_declaration_row_without_qua_falls_back_to_generic_key():
    draft = declaration_draft({"socialCreditCode": "X2", "fullName": "某公司"})
    assert draft.license_no_raw == "X2/报关单位"
    assert draft.scope == "某公司"


def test_missing_subject_falls_back_to_name_hash():
    draft = credit_draft({"fullName": "无代码有限公司", "creditLvl": "B"}, tag="credit_high")
    assert draft.license_no_raw.startswith("n_")
    assert draft.scope == "无代码有限公司 · 常规企业"


def test_serious_rows_never_produce_supplement_credit_drafts():
    row = rows_of("serious")[0]
    drafts = row_drafts(row, next(s for s in LISTS if s.tag == "credit_serious"))
    assert len(drafts) == 1
    assert drafts[0].category == Category.CUSTOMS_CREDIT


@pytest.mark.parametrize("code", ["1", "B"])
def test_declaration_rows_supplement_missing_credit_lists(code: str):
    """认证/常规 没有独立名录 → 从报关企业名录的信用等级列补录一条信用草稿。"""
    row = {"socialCreditCode": "913302045805360115", "fullName": "某报关有限公司",
           "customsCodeName": "宁波海关", "creditLvl": code, "quaName": "报关企业"}
    drafts = row_drafts(row, next(s for s in LISTS if s.tag == "declaration"))
    assert len(drafts) == 2
    decl, credit = drafts
    assert decl.category == Category.CUSTOMS_DECLARATION
    assert credit.category == Category.CUSTOMS_CREDIT
    assert credit.license_no_raw == "913302045805360115"      # 主体键，不带资质类别
    assert credit.payload["credit_level"] == CREDIT_LEVELS[code]


@pytest.mark.parametrize("code", ["0", "C", "Z", ""])
def test_declaration_rows_with_listed_codes_do_not_duplicate(code: str):
    row = {"socialCreditCode": "91310000X", "fullName": "某公司", "creditLvl": code,
           "quaName": "报关企业"}
    drafts = row_drafts(row, next(s for s in LISTS if s.tag == "declaration"))
    assert len(drafts) == 1, "已有独立名录的等级/未知等级都不补录，避免索引里同主体撞键"


def test_row_drafts_skips_non_dict_rows():
    assert row_drafts("not-a-row", LISTS[0]) == []  # type: ignore[arg-type]


def test_weird_fixture_degrades_without_crashing():
    rows = rows_of("weird")
    drafts = [d for row in rows for d in row_drafts(row, LISTS[0])]
    assert len(drafts) == 2
    assert drafts[0].status == LicenseStatus.UNKNOWN       # 没有 creditLvl → 不猜
    assert drafts[0].scope == "字段缺失示例有限公司 · 等级码 空"
    assert drafts[1].license_no_raw.startswith("n_")       # 连名称都没有 → 名称哈希


# ---------------------------------------------------------------- 分页
def test_page_count_prefers_total_count():
    # queryList 的 totalPages 其实是总条数（实测 7488 == totalCount）
    assert page_count({"totalPages": 7488, "totalCount": 7488}) == 375
    # 严重失信名单的 totalPages 才是页数；有 totalCount 时仍以条数为准
    assert page_count({"totalPages": 9, "totalCount": 178}) == 9
    assert page_count({"totalPages": 9}) == 9
    assert page_count({}) == 1
    assert page_count({"totalPages": "x"}) == 1


async def test_refresh_walks_every_selected_list_once(monkeypatch):
    pages: dict[str, Any] = {}
    for tag, name, key in (
        ("credit_high", "directory", "copInfoList"),
        ("credit_lost", "lostcredit", "copInfoList"),
        ("credit_serious", "serious", "brokenPromisesRecordVos"),
        ("declaration", "declaration", "copInfoList"),
    ):
        rows = rows_of(name)[:2]
        pages[page_key(tag, 1)] = envelope(rows, page=1, total=2, rows_key=key)
    client = FakeClient(pages)
    opened = install_client(monkeypatch, client)

    drafts = await collect(CustomsCreditAdapter(), client)

    assert opened == [mod.LIST_PAGE]
    tags = [json.loads(str(d.payload["list"])) if False else d.payload["list"] for d in drafts]
    assert tags.count("credit_high") == 2
    assert tags.count("credit_lost") == 2
    assert tags.count("credit_serious") == 2
    # 报关企业名录的两行都是 creditLvl=B（常规企业）→ 各补一条信用草稿
    assert tags.count("declaration") == 4
    assert [c["body"]["pageSize"] for c in client.calls] == [PAGE_SIZE] * 4
    assert all(c["body"]["curPage"] == "1" for c in client.calls)


async def test_refresh_walks_multiple_pages_until_total(monkeypatch):
    rows = rows_of("lostcredit")
    # totalCount=25 → 2 页（pageSize 硬上限 20），所以会自动翻到第 2 页
    pages = {
        page_key("credit_lost", 1): envelope(rows[:3], page=1, total=25),
        page_key("credit_lost", 2): envelope(rows[3:5], page=2, total=25),
    }
    client = FakeClient(pages)
    install_client(monkeypatch, client)

    drafts = await collect(CustomsCreditAdapter(), client, lists="credit_lost")

    assert [c["body"]["curPage"] for c in client.calls] == ["1", "2"]
    assert len(drafts) == 5


async def test_refresh_stops_on_empty_page_even_if_total_lies(monkeypatch):
    pages = {page_key("credit_lost", 1): envelope([], page=1, total=10_000)}
    client = FakeClient(pages)
    install_client(monkeypatch, client)

    drafts = await collect(CustomsCreditAdapter(), client, lists="credit_lost")

    assert drafts == []
    assert len(client.calls) == 1


async def test_refresh_progress_and_budget(monkeypatch):
    rows = rows_of("lostcredit")
    pages = {page_key("credit_lost", n): envelope(rows[:1], page=n, total=400) for n in (1, 2, 3)}
    client = FakeClient(pages)
    install_client(monkeypatch, client)
    adapter = CustomsCreditAdapter()

    await collect(adapter, client, lists="credit_lost", max_pages=2)

    assert adapter.progress == format_cursor("credit_lost", 3)
    assert len(client.calls) == 2


async def test_refresh_resumes_from_cursor(monkeypatch):
    rows = rows_of("declaration")
    pages = {page_key("declaration", 7): envelope(rows[:1], page=7, total=400)}
    client = FakeClient(pages)
    install_client(monkeypatch, client)

    drafts = await collect(CustomsCreditAdapter(), client,
                           lists="credit_lost,declaration", cursor="declaration:7")

    # 第 7 页只回 1 条但 total=400 → 继续翻到第 8 页，第 8 页空则停
    assert [c["body"]["curPage"] for c in client.calls] == ["7", "8"]
    assert client.calls[0]["body"]["manaType"] == "DEC"
    assert drafts


async def test_refresh_defaults_to_all_four_lists(monkeypatch):
    client = FakeClient({})
    install_client(monkeypatch, client)
    await collect(CustomsCreditAdapter(), client)
    assert [c["body"].get("manaType") for c in client.calls] == ["0", "C", "C", "DEC"]


# ---------------------------------------------------------------- cursor
def test_cursor_roundtrip_and_junk():
    assert format_cursor("declaration", 12) == "declaration:12"
    assert parse_cursor("declaration:12")[0] == [s.tag for s in LISTS].index("declaration")
    assert parse_cursor("declaration:12")[1] == 12
    assert parse_cursor(None) == (0, 1)
    assert parse_cursor("") == (0, 1)
    assert parse_cursor("nope:5") == (0, 1)         # 垃圾 cursor 不炸整批
    assert parse_cursor("credit_lost:0") == (1, 1)  # 下界夹到 1


def test_list_selection():
    assert [s.tag for s in mod._specs(None)] == [s.tag for s in LISTS]
    assert [s.tag for s in mod._specs("credit_lost")] == ["credit_lost"]
    assert [s.tag for s in mod._specs(["declaration", "credit_high"])] == ["credit_high", "declaration"]
    with pytest.raises(ValueError):
        mod._specs("nope")


# ---------------------------------------------------------------- 响应骨架
def test_check_accepts_real_skeleton():
    body, rows = _check(fixture("directory"), rows_key="copInfoList", where="t")
    assert body["totalCount"] == 7488
    assert len(rows) == 20


def test_check_missing_rows_key_means_empty_not_error():
    body, rows = _check({"ok": True, "data": {"curPage": "1"}}, rows_key="copInfoList", where="t")
    assert body["curPage"] == "1"
    assert rows == []


@pytest.mark.parametrize(
    ("payload", "exc"),
    [
        ({"ok": False, "data": None}, SourceBlocked),
        ({"ok": True}, ParseError),
        ({"ok": True, "data": {"copInfoList": "x"}}, ParseError),
        ({"ok": True, "data": ["x"]}, ParseError),
    ],
)
def test_check_rejects_broken_skeleton(payload: dict[str, Any], exc: type[Exception]):
    with pytest.raises(exc):
        _check(payload, rows_key="copInfoList", where="t")


# ---------------------------------------------------------------- 页面客户端
async def test_page_client_decrypts_and_parses():
    page = FakeResponsePage({"ok": True, "plain": json.dumps(fixture("directory"))})
    client = _PageClient(FakeSession(page))
    data = await client.post(QUERY_LIST, {"manaType": "0"})
    assert data["data"]["totalCount"] == 7488
    assert page.calls[0][1]["path"] == QUERY_LIST


async def test_page_client_maps_security_block_to_source_blocked():
    page = FakeResponsePage({"ok": False, "status": 400,
                             "text": "<html>访问受限 应用安全防护系统 建议等待 1-3小时后再试</html>"})
    client = _PageClient(FakeSession(page))
    with pytest.raises(SourceBlocked) as excinfo:
        await client.post(QUERY_LIST, {})
    assert "安全防护" in excinfo.value.message
    assert "访问受限" in (excinfo.value.detail or "")


async def test_page_client_maps_other_failure_to_source_blocked():
    page = FakeResponsePage({"ok": False, "status": 412, "text": "瑞数挑战页"})
    client = _PageClient(FakeSession(page))
    with pytest.raises(SourceBlocked):
        await client.post(QUERY_LIST, {})


async def test_page_client_decrypt_failure_is_parse_error():
    page = FakeResponsePage({"ok": False, "decrypt_error": "bad key"})
    client = _PageClient(FakeSession(page))
    with pytest.raises(ParseError):
        await client.post(QUERY_LIST, {})


async def test_page_client_non_json_plain_is_parse_error():
    page = FakeResponsePage({"ok": True, "plain": "<html>不是 JSON</html>"})
    client = _PageClient(FakeSession(page))
    with pytest.raises(ParseError):
        await client.post(QUERY_LIST, {})


async def test_page_client_evaluate_crash_is_source_blocked():
    page = FakeResponsePage(RuntimeError("页面崩了"))
    client = _PageClient(FakeSession(page))
    with pytest.raises(SourceBlocked):
        await client.post(QUERY_LIST, {})


# ---------------------------------------------------------------- 失败语义
async def test_refresh_propagates_block(monkeypatch):
    client = FakeClient({}, fail_on={page_key("credit_lost", 1)})
    install_client(monkeypatch, client)
    with pytest.raises(SourceBlocked):
        await collect(CustomsCreditAdapter(), client, lists="credit_lost")


async def test_browser_unavailable_is_reported_as_blocked(monkeypatch):
    from qualiquery.net import browser as browser_mod

    @asynccontextmanager
    async def unusable(url: str = mod.LIST_PAGE):
        raise browser_mod.BrowserUnavailable("没有可用的浏览器内核")
        yield  # pragma: no cover

    monkeypatch.setattr(browser_mod, "page_session", unusable)
    with pytest.raises(SourceBlocked) as excinfo:
        async with mod._open_client() as _client:
            pass  # pragma: no cover
    assert "瑞数" in excinfo.value.message


async def test_lookup_does_not_touch_network(monkeypatch):
    client = FakeClient({})
    opened = install_client(monkeypatch, client)
    with pytest.raises(SourceUnavailable) as excinfo:
        await CustomsCreditAdapter().lookup(ctx_for())
    assert "索引型" in excinfo.value.message
    assert client.calls == []
    assert opened == []


# ---------------------------------------------------------------- 索引键
def test_index_key_uses_uscc_and_normalized_license():
    draft = credit_draft(rows_of("directory")[0], tag="credit_high")
    entity, license_no = index_key(draft)
    assert entity == rows_of("directory")[0]["socialCreditCode"]
    assert license_no == draft.license_no_normalized
