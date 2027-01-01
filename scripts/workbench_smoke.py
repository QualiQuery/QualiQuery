"""Check a built Web UI with synthetic responses in Chromium. No network or backend required."""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Page, Route, expect, sync_playwright

ORIGIN = "http://127.0.0.1:8000"
QUICK = "/api/quick/fixture/web"
TARGET = "sample.example"
DATE = "2026-06-01T08:00:00Z"
SOURCE = {"id": "synthetic", "label": "离线样本", "channel": "lookup"}
CHANNEL = {"id": "web", "available": True, "label": "样本口径", "source_id": SOURCE["id"]}
INSTITUTION = {
    "id": "fixture",
    "short": "样本",
    "label": "样本机构",
    "available": True,
    "channels": [CHANNEL],
}
JOB = {
    "id": "first",
    "state": "partial",
    "target": {"value": TARGET, "kind": "domain"},
    "created_at": DATE,
    "finished_at": DATE,
    "mode": "cache_then_refresh",
    "records": [],
    "count": 0,
    "sources": [SOURCE["id"]],
    "per_source": {
        SOURCE["id"]: {"state": "ok", "records": 0, "partial": True, "hint": "部分公示列表未取到"},
    },
}
HISTORY = {
    "id": 42,
    "type": "entity",
    "keyword": TARGET,
    "result_count": 0,
    "created_at": DATE,
    "payload": {"has_snapshot": True},
}


def quick_result(value: str) -> dict:
    if value == "index.example":
        return {"ok": False, "error": {"kind": "index_empty", "message": "请先更新样本索引"}}
    if value == "unknown.example":
        return {
            "ok": True,
            "source_id": SOURCE["id"],
            "pagination": {"unknown_total": True},
            "records": [
                {
                    "category": "icp",
                    "source_id": SOURCE["id"],
                    "scope": value,
                    "status": "valid",
                    "status_basis": "hit",
                    "observed_at": DATE,
                }
            ],
        }
    return {"ok": True, "records": [], "outcome": "partial", "hint": "部分公示列表未取到"}


class Fixture:
    """Fulfill even navigations and static requests in-process. Never pass through to port 8000."""

    def __init__(self, dist: Path):
        self.dist = dist.resolve()
        self.unexpected = []
        self.writes = []

    def respond(self, route: Route):
        req = route.request
        url = urlsplit(req.url)
        path = url.path
        if not req.url.startswith(ORIGIN + "/"):
            self.unexpected.append(req.url)
            return route.abort()
        if req.method != "GET":
            self.writes.append((req.method, path, req.post_data_json))
            if req.method == "POST" and path == QUICK:
                return route.fulfill(json=quick_result(req.post_data_json["value"]))
            if req.method == "POST" and path == "/api/batch":
                return route.fulfill(json={"job_id": "first", "job_ids": ["first", "second"], "count": 2})
        elif path.startswith("/api/"):
            filtered = bool(parse_qs(url.query).get("state"))
            responses = {
                "/api/auth/me": {"enabled": False},
                "/api/profile": {"profile": "server"},
                "/api/health": {"status": "ok", "sources": 1},
                "/api/sources": {"items": [SOURCE]},
                "/api/institutions": {"items": [INSTITUTION]},
                "/api/schema": {"categories": {}, "status_labels": {}},
                "/api/jobs": {"items": [], "total": 0} if filtered else {"items": [JOB], "total": 1},
                "/api/jobs/first": JOB,
                "/api/history": {"items": [HISTORY], "total": 1},
                "/api/entity/plan": {"planned": 0, "categories": {}, "skipped": []},
            }
            if path == "/api/entity/history/42":
                return route.fulfill(status=404, json={"detail": "已删除的快照"})
            if path in responses:
                return route.fulfill(json=responses[path])
        else:
            name = "index.html" if req.resource_type == "document" else path.lstrip("/")
            file = (self.dist / name).resolve()
            if file.is_relative_to(self.dist) and file.is_file():
                mime = {".js": "application/javascript", ".css": "text/css", ".html": "text/html"}
                return route.fulfill(path=file, content_type=mime.get(file.suffix))
        self.unexpected.append(f"{req.method} {path}")
        return route.fulfill(status=404, json={"detail": "No synthetic response configured"})


def check_width(page: Page):
    width = page.viewport_size["width"]
    assert page.evaluate("document.documentElement.scrollWidth") <= width, (page.url, width)


def check_quick(page: Page, fixture: Fixture):
    page.goto(f"{ORIGIN}/quick/fixture?value={TARGET}")
    field = page.locator(".qq-search-input input")
    submit = page.locator(".qq-search-button")
    expect(field).to_have_value(TARGET)
    expect(submit).to_be_enabled()
    assert not fixture.writes, "Link navigation must only prefill the keyword"
    submit.click()
    expect(page.locator(".qq-page")).to_contain_text("部分公示列表未取到")
    expect(page.locator(".qq-page")).to_contain_text("结果不完整")
    expect(page.locator(".qq-page")).not_to_contain_text("没有命中")
    check_width(page)

    field.fill("index.example")
    expect(page.locator(".qq-page")).not_to_contain_text("部分公示列表未取到")
    submit.click()
    expect(page.locator(".qq-page")).to_contain_text("本地索引为空")
    expect(page.locator(".qq-page")).not_to_contain_text("没有命中")
    field.fill("unknown.example")
    submit.click()
    table = page.locator(".qq-result-table")
    for label in ("仅命中", "总数未知", "导出本页 CSV"):
        expect(table).to_contain_text(label)
    expect(table).not_to_contain_text("有效")
    check_width(page)
    assert [body["value"] for _, _, body in fixture.writes] == [TARGET, "index.example", "unknown.example"]


def check_batch(page: Page, fixture: Fixture):
    page.goto(ORIGIN + "/console")
    page.get_by_text("批量备案", exact=True).first.click()
    box = page.locator(".qq-batch-input textarea").first
    submit = page.locator(".qq-batch-actions button").last
    expect(submit).to_be_disabled()
    box.fill("\n".join(f"{i}.example" for i in range(201)))
    expect(page.locator(".qq-batch-count")).to_contain_text("超过 200 条")
    expect(submit).to_be_disabled()
    box.fill(f"域名\n{TARGET}\n{TARGET}\nother.example")
    expect(submit).to_contain_text("提交 2 条")
    submit.click()
    expect(page.locator(".qq-progress-grid")).to_contain_text("部分公示列表未取到")
    expect(page.locator(".qq-progress-grid")).to_contain_text("结果不完整")
    expect(page.locator(".qq-page")).to_contain_text("下方仅展示第一条")
    expect(page.locator(".qq-page")).not_to_contain_text("没有命中")
    assert fixture.writes[-1][2]["keywords"] == [TARGET, "other.example"]
    check_width(page)


def check_lists(page: Page):
    page.goto(ORIGIN + "/jobs")
    card = page.locator(".qq-job-card")
    expect(card).to_contain_text("0/1 源完整")
    check_width(page)
    page.locator(".qq-page-head .n-select").click()
    page.get_by_text("失败", exact=True).last.click()
    expect(page.locator(".qq-page")).to_contain_text("当前筛选下没有作业")
    page.get_by_text("查看全部作业", exact=True).click()
    expect(card).to_be_visible()
    page.goto(ORIGIN + "/history")
    expect(page.locator(".qq-history-card")).to_contain_text(TARGET)
    check_width(page)
    page.locator(".qq-page-head .n-select").click()
    page.locator(".n-base-select-option").get_by_text("企业主体", exact=True).click()
    expect(page.get_by_role("button", name="清空全部")).to_be_disabled()
    with page.expect_request(ORIGIN + "/api/entity/history/42") as request:
        page.get_by_text("查看快照", exact=True).click()
    assert request.value.method == "GET"
    expect(page.locator("body")).to_contain_text("未发起新查询")


def check(dist: Path, channel: str | None):
    assert (dist / "index.html").is_file(), "Build apps/web first"
    fixture = Fixture(dist)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel=channel)
        try:
            page = browser.new_page(viewport={"width": 375, "height": 820}, service_workers="block")
            page.set_default_timeout(6000)
            page.context.route("**/*", fixture.respond)
            page.on("pageerror", lambda error: fixture.unexpected.append(str(error)))
            check_quick(page, fixture)
            check_batch(page, fixture)
            check_lists(page)
            assert [(m, path) for m, path, _ in fixture.writes] == [("POST", QUICK)] * 3 + [
                ("POST", "/api/batch")
            ]
            assert not fixture.unexpected, fixture.unexpected
        finally:
            browser.close()
    print(
        "OK: quick lookup, incomplete evidence, batch bounds, job filters, snapshot-only history and mobile"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path("apps/web/dist"))
    parser.add_argument("--channel", default=None, help="Installed browser, e.g. chrome")
    args = parser.parse_args()
    check(args.dist, args.channel)
