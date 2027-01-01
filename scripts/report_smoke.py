"""Browser smoke test for a built UI. Use a local browser and an isolated synthetic source."""
import argparse
import json
import os
import socket
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright


def check_demo(browser, path: Path, shots: Path | None):
    for lang in ("zh", "en"):
        page = browser.new_page(viewport={"width": 1200, "height": 950}, offline=True)
        requests, errors = [], []
        page.on("pageerror", lambda error, dest=errors: dest.append(str(error)))
        page.on("request", lambda req, dest=requests: dest.append(req.url) if req.url.startswith("http") else None)
        page.goto(path.resolve().as_uri() + "?lang=" + lang)
        expect(page.locator("article")).to_have_count(5)
        assert page.locator(".brand img").evaluate("img => img.naturalWidth") > 0
        if shots:
            height = page.locator("main").bounding_box()["height"]
            page.set_viewport_size({"width": 1200, "height": int(height + 2)})
            page.screenshot(path=shots / f"demo-{lang}.png", full_page=True)
        page.locator("[aria-pressed]").click()
        expect(page.locator("article:visible")).to_have_count(2)
        with page.expect_download() as download:
            page.get_by_text("Markdown", exact=True).click()
        report = download.value.path().read_text(encoding="utf-8-sig")
        assert all(value in report for value in ("DEMO-ICP", "DEMO-ALG", "DEMO-AI", "DEMO-VAT"))
        assert ("虚构" if lang == "zh" else "Fictional") in report
        page.emulate_media(media="print")
        expect(page.locator("article:visible")).to_have_count(5)
        page.emulate_media(media="screen")
        page.locator("[aria-pressed]").click()
        for width in (320, 375, 768, 860):
            page.set_viewport_size({"width": width, "height": 800})
            assert page.evaluate("document.documentElement.scrollWidth") <= width
            if shots and width == 375:
                page.screenshot(path=shots / f"demo-mobile-{lang}.png", full_page=True)
        page.locator("header a").first.click()
        expect(page.locator("main")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
        assert not errors and not requests, (errors, requests)
        page.close()
    print("OK: standalone demo, offline, zh/en, mobile, filter, download, print")


def check_html_report(browser, page, shots):
    """The exported report must retain evidence context without shipping raw fields or app scripts."""
    with page.expect_download() as download:
        page.get_by_text("导出离线网页", exact=True).click()
    assert download.value.suggested_filename.endswith(".html")
    with TemporaryDirectory() as work:
        path = Path(work, "report.html")
        download.value.save_as(path)
        html = path.read_text("utf-8")
        assert "fixture-evidence" not in html and "<script" not in html
        remote = []
        offline = browser.new_page(offline=True, java_script_enabled=False, viewport={"width": 1120, "height": 900})
        offline.on("request", lambda req: remote.append(req.url) if req.url.startswith("http") else None)
        offline.goto(path.as_uri())
        expect(offline.locator("article")).to_have_count(2)
        expect(offline.locator("article b.review")).to_have_text("主体待核")
        expect(offline.locator("article .verified")).to_have_text("已核验有效")
        for text in ("DEMO-0", "DEMO-1", "本地索引为空", "仅返回第一页", "部分公示列表未返回", "北京时间",
                     "名录截至 2025-12-31", "索引待刷新"):
            expect(offline.locator("main")).to_contain_text(text)
        if shots:
            offline.screenshot(path=shots / "exported-report.png")
        for width in (320, 375, 768):
            offline.set_viewport_size({"width": width, "height": 800})
            assert offline.evaluate("document.documentElement.scrollWidth") <= width
        offline.emulate_media(media="print")
        assert offline.pdf(format="A4").startswith(b"%PDF-")
        assert not remote
        offline.close()


def check(browser_channel: str | None, shots: Path | None, demo: Path | None):
    from qualiquery.core.config import config
    from qualiquery.main import app

    calls = []
    config.mcp.enable = False

    async def query(inst, channel, value, **kwargs):
        calls.append(channel)
        if channel == "algorithm" and calls.count(channel) > 1:
            swapped = calls.count(channel) > 2
            records = [
                {"scope": "青岚", "category": "algorithm", "source_id": "cac_filing",
                 "status": "expired" if (i == 0) == swapped else "valid", "status_basis": "source",
                 "payload": {"subjectName": value}, "license_no": f"PAIR-{i}"}
                for i in range(2)
            ]
            return {"ok": True, "records": records}
        if channel == "algorithm":
            records = [
                {"scope": f"{owner} · 青岚推荐", "category": "algorithm", "source_id": "cac_filing",
                 "status": "valid", "status_basis": "source", "payload": {"subjectName": owner, "note": f"fixture-evidence-{i}"},
                 "snapshot_as_of": "2025-12-31", "stale": i == 1,
                 "observed_at": "2026-06-01T00:00:00Z", "license_no": f"DEMO-{i}"}
                for i, owner in enumerate(["青岚数字科技有限公司", "北岸科技有限公司"])
            ]
            return {"ok": True, "records": records, "hint": "仅返回第一页", "partial": True,
                    "pagination": {"returned": 2, "total": 7, "truncated": True}}
        if channel == "genai":
            return {"ok": True, "records": [], "partial": True, "outcome": "partial",
                    "hint": "部分公示列表未返回", "failed_paths": ["llmr"]}
        if channel == "vatsc_batch":
            return {"ok": False, "error": {"kind": "index_empty", "message": "本地索引为空"}, "outcome": "index_empty"}
        return {"ok": True, "records": [], "outcome": "live_miss"}

    with socket.socket() as sock, patch("qualiquery.core.entity.quick_query", query), sync_playwright() as p:
        sock.bind(("127.0.0.1", 0))
        root = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            browser = p.chromium.launch(channel=browser_channel)
            if demo:
                check_demo(browser, demo, shots)
            page = browser.new_page(viewport={"width": 1440, "height": 1000})
            page.set_default_timeout(6000)
            errors, requests = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("request", lambda req: requests.append(req.url) if "/api/" in req.url else None)
            page.route("**/*", lambda r: r.continue_() if r.request.url.startswith(root + "/") else r.abort())
            page.goto(root + "/?demo=1")
            expect(page.locator("article")).to_have_count(5)
            assert not requests, requests
            page.goto(root + "/entity?value=example.invalid")
            input_box = page.get_by_placeholder("公司名称 / 域名 / 统一社会信用代码")
            expect(input_box).to_have_value("example.invalid")
            page.wait_for_url(root + "/entity")
            page.locator(".qq-sample-chip").first.click()
            expect(input_box).to_have_value("深圳市腾讯计算机系统有限公司")
            input_box.fill("青岚数字科技有限公司")
            expect(page.get_by_text("预计查询", exact=False).first).to_be_visible()
            assert all("青岚" not in url and "%E9%9D%92" not in url for url in requests)
            assert not calls
            if shots:
                page.screenshot(path=shots / "home.png")
            with page.expect_response(lambda res: res.url.endswith("/api/entity") and res.request.method == "POST") as response:
                input_box.press("Enter")
            report = response.value.json()
            assert report["summary"]["valid_count"] == 1
            assert report["summary"]["possibly_unrelated_count"] == 1
            assert report["summary"]["channels_partial"] == 2
            page.wait_for_url("**/entity?snapshot=*")
            expect(page.get_by_text("DEMO-0", exact=False).filter(visible=True).first).to_be_visible()
            expect(page.locator(".qq-entity-coverage")).to_contain_text("结果不完整 2")
            expect(page.locator(".qq-missing-item").filter(has_text="部分公示列表未返回")).to_contain_text("结果不完整")
            before = list(calls)
            if shots:
                page.screenshot(path=shots / "result.png", full_page=True)
            with page.expect_download() as download:
                page.get_by_text("导出 Markdown", exact=True).first.click()
            exported = download.value.path().read_text(encoding="utf-8-sig")
            assert "DEMO-0" in exported and "DEMO-1" in exported and "本地索引为空" in exported
            assert "主体待核" in exported and "仅返回第一页" in exported
            check_html_report(browser, page, shots)
            page.reload()
            expect(page.get_by_text("DEMO-0", exact=False).filter(visible=True).first).to_be_visible()
            page.get_by_text("主体档案", exact=True).first.click()
            expect(page.locator(".n-drawer")).to_contain_text("DEMO-0")
            page.locator(".n-drawer").get_by_role("button", name="证据", exact=True).first.click()
            expect(page.locator(".qq-record-fields")).to_contain_text("fixture-evidence-0")
            expect(page.get_by_text("已校验本地证据文件", exact=False)).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.locator(".qq-record-fields")).to_have_count(0)
            page.keyboard.press("Escape")
            page.set_viewport_size({"width": 375, "height": 850})
            expect(page.locator(".n-drawer")).to_have_count(0)
            menu = page.get_by_role("button", name="打开导航")
            expect(menu).to_be_visible()
            menu.click()
            expect(page.locator(".n-drawer")).to_contain_text("查询历史")
            page.keyboard.press("Escape")
            expect(page.locator(".n-drawer")).to_have_count(0)
            for width in (320, 375, 768):
                page.set_viewport_size({"width": width, "height": 850})
                expect(page.locator(".qq-sider")).to_have_count(0)
                assert page.locator(".qq-entity-page").bounding_box()["width"] >= width - 24
                assert page.evaluate("document.documentElement.scrollWidth") <= width
                if shots and width == 375:
                    page.screenshot(path=shots / "result-mobile.png", full_page=True)
            assert calls == before and not errors, errors
            assert not any("/api/entity?" in url for url in requests)
            page.locator(".qq-scope-toggle").click()
            picker = page.locator("#query-scope")
            await_plan = page.locator(".qq-lookup-hint")
            picker.get_by_text("算法备案", exact=False).first.click()
            picker.get_by_text("生成式 AI 服务备案", exact=False).click()
            expect(await_plan).to_contain_text("预计查询 2 个任务")
            assert page.evaluate("document.documentElement.scrollWidth") <= 768
            assert calls == before
            if shots:
                page.screenshot(path=shots / "scope.png")
            with page.expect_response(lambda res: res.url.endswith("/api/entity") and res.request.method == "POST") as scoped:
                input_box.press("Enter")
            selected = scoped.value.json()
            assert sorted(calls[len(before):]) == ["algorithm", "genai"]
            assert "查询范围：算法备案、生成式 AI 服务备案" in selected["markdown"]
            page.wait_for_url(root + "/entity?snapshot=" + str(selected["history_id"]))
            page.reload()
            expect(page.locator(".qq-entity-card")).to_contain_text("本次仅查")
            expect(page.locator(".qq-scope-toggle")).to_contain_text("生成式 AI")
            expect(await_plan).to_contain_text("预计查询 2 个任务")
            assert len(calls) == len(before) + 2 and not errors, errors
            # Opposite changes on two certificates cancel out in a count-only comparison.
            with page.expect_response(lambda res: res.url.endswith("/api/entity") and res.request.method == "POST") as replay:
                input_box.press("Enter")
            latest = replay.value.json()
            page.wait_for_url(root + "/entity?snapshot=" + str(latest["history_id"]))
            page.get_by_text("主体档案", exact=True).first.click()
            drawer = page.locator(".n-drawer")
            drawer.locator(".n-select").click()
            page.locator(".n-base-select-option").filter(has_text="#" + str(selected["history_id"])).click()
            expect(drawer.locator(".comparison-change")).to_have_count(2)
            expect(drawer.locator(".comparison-change").filter(has_text="PAIR-0")).to_contain_text("有效 → 已过期")
            expect(drawer.locator(".comparison-change").filter(has_text="PAIR-1")).to_contain_text("已过期 → 有效")
            expect(drawer).to_contain_text("以下口径无法比较")
            expect(drawer).to_contain_text("结果不完整 → 结果不完整")
            assert len(calls) == len(before) + 4 and not errors, errors
            if shots:
                page.screenshot(path=shots / "comparison.png")
            print("OK: demo, partial results, export, reload, archived evidence, mobile, scope and certificate comparison")
            page.goto(root + "/settings?tab=mcp")
            connect = page.locator(".connect")
            expect(connect).to_contain_text("quali_demo")
            expect(connect.locator("pre")).to_have_count(0)

            def running(route):
                reply = route.fetch()
                payload = reply.json()
                payload["mcp_http"] = {"running": True, "host": "127.0.0.1", "port": 17123,
                                       "path": "/mcp", "url": "http://127.0.0.1:17123/mcp", "error": None}
                route.fulfill(response=reply, json=payload)

            page.route("**/api/config", running)
            page.reload()
            expect(connect.locator("pre")).to_have_text("codex mcp add qualiquery --url http://127.0.0.1:17123/mcp")
            connect.locator(".n-select").click()
            page.locator(".n-base-select-option").filter(has_text="VS Code").click()
            expect(page.locator(".n-base-select-option").first).to_be_hidden()
            snippet = json.loads(connect.locator("pre").inner_text())
            assert snippet["servers"]["qualiquery"] == {"type": "http", "url": "http://127.0.0.1:17123/mcp"}
            if shots:
                page.screenshot(path=shots / "mcp.png")
            page.set_viewport_size({"width": 375, "height": 800})
            expect(connect).to_be_visible()
            if shots:
                page.screenshot(path=shots / "mcp-mobile.png")
            assert page.evaluate("document.documentElement.scrollWidth") <= 375 and not errors, errors
            print("OK: MCP disabled state, live port, Codex and VS Code setup, mobile")
            browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=Path("apps/web/dist"))
    parser.add_argument("--packaged", action="store_true", help="Require UI assets inside the installed package")
    parser.add_argument("--channel", default=None, help="Installed browser, e.g. chrome")
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--demo", type=Path, help="Standalone HTML from pnpm demo:build")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        os.environ["QUALIQUERY_HOME"] = temp
        if args.packaged:
            os.environ.pop("QUALIQUERY_WEB_DIST", None)
            from qualiquery.main import WEB_DIST

            assert WEB_DIST.name == "web_dist" and (WEB_DIST / "index.html").is_file(), WEB_DIST
        else:
            assert (args.dist / "index.html").is_file(), "Build apps/web first"
            os.environ["QUALIQUERY_WEB_DIST"] = str(args.dist.resolve())
        if args.shots:
            args.shots.mkdir(exist_ok=True, parents=True)
        check(args.channel, args.shots, args.demo)
