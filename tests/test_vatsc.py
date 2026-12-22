from __future__ import annotations

import pytest

from qualiquery.adapters.base import LookupContext
from qualiquery.adapters.vatsc import _TICKETS, CaptchaRequired, VatscAdapter
from qualiquery.core.normalize import parse_target


class Response:
    def __init__(self, payload: dict[str, object]):
        self.payload = payload

    def json(self) -> dict[str, object]:
        return self.payload


class FakeTransport:
    def __init__(self) -> None:
        self.form_calls: list[tuple[str, dict[str, object]]] = []
        self.closed = False

    async def get(self, url: str, **_kwargs: object) -> Response:
        if url.endswith('/getCode'):
            return Response({'src': 'data:image/png;base64,aGVsbG8='})
        return Response({})

    async def post_form(self, url: str, data: dict[str, object], **_kwargs: object) -> Response:
        self.form_calls.append((url, data))
        if url.endswith('getcorpinfocount.wf'):
            return Response({'flag': '1', 'c': 0})
        return Response({'listyj': []})

    async def aclose(self) -> None:
        self.closed = True


def make_context(value: str, transport: FakeTransport, params: dict[str, object] | None = None) -> LookupContext:
    return LookupContext(target=parse_target(value), transport=transport, params=params or {})


@pytest.mark.asyncio
async def test_vatsc_captcha_allows_seven_char_code_without_ocr_or_truncation(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = FakeTransport()

    async def make_fake_transport() -> FakeTransport:
        return transport

    monkeypatch.setattr('qualiquery.adapters.vatsc.make_transport', make_fake_transport)
    _TICKETS.clear()

    adapter = VatscAdapter()
    with pytest.raises(CaptchaRequired) as challenge:
        await adapter.lookup(make_context('B1.B2-20235609', transport))

    details = challenge.value.extra
    ticket = str(details['ticket'])
    assert details['length'] == 7
    assert '7 位' in str(details['hint'])

    result = await adapter.lookup(
        make_context('B1.B2-20235609', transport, {'ticket': ticket, 'code': 'a1b2C3d'})
    )
    assert result == []
    assert transport.form_calls[0][1]['code'] == 'a1b2C3d'
    assert transport.closed is True
    assert _TICKETS == {}
