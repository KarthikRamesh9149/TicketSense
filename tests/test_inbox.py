"""Browser checks against the production bundle with no network dependency or API key."""

from collections.abc import Iterator
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest
from playwright.sync_api import Page, expect, sync_playwright


@pytest.fixture(scope="module")
def inbox_url() -> Iterator[str]:
    directory = Path("dist")
    assert (directory / "index.html").is_file(), "Run npm run build before browser tests."
    handler = partial(SimpleHTTPRequestHandler, directory=str(directory))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@pytest.fixture(scope="module")
def chromium():
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            yield browser
        finally:
            browser.close()


def audit(page: Page):
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    problems = page.evaluate("async () => (await axe.run()).violations.map(v => v.id)")
    assert not problems


@pytest.mark.parametrize("width,height", [(1440, 900), (390, 844)])
def test_inbox_workflow(chromium, inbox_url, width, height):
    page = chromium.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    page.set_default_timeout(5000)
    page.add_init_script(path="node_modules/axe-core/axe.min.js")
    errors = []
    requests = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def handle(route):
        if route.request.method == "GET":
            route.fulfill(json={"live": True, "status": "ok"})
            return
        requests.append(route.request.post_data_json)
        if len(requests) > 1:
            route.fulfill(status=429, headers={"Retry-After": "60"}, json={"error": "rate_limited"})
            return
        route.fulfill(
            json={
                "intent": "track_order",
                "action": "SHARE_STATUS",
                "confidence": "high",
                "order_id": "KRT-104801",
                "needs_human": False,
                "verified": True,
                "activity": ["Checked the order record"],
                "request_id": "browser-test",
                "reply": "Order KRT-104801 shipped with SwiftShip.",
            }
        )

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    page.route("**/api/desk", handle)
    page.goto(inbox_url)
    expect(page.locator(".row")).to_have_count(6)
    audit(page)
    click("Settings")
    expect(page.get_by_role("dialog")).to_contain_text("Live AI")
    audit(page)
    page.keyboard.press("Escape")
    click("New ticket")
    audit(page)
    click("Track order")
    page.get_by_role("dialog").get_by_role("button", name="Analyse with AI").click()
    expect(page.locator(".verified")).to_be_visible()
    assert set(requests[0]) == {"text", "ticket_id"}
    assert "KRT-104801" in requests[0]["text"]
    page.locator(".activity summary").click()
    expect(page.locator(".activity li").first).to_have_text("Checked the order record")
    audit(page)
    click("Edit")
    page.get_by_label("Edit reply").fill("Reviewed this order.")
    audit(page)
    click("Save reply")
    expect(page.locator(".verified")).to_have_count(0)
    click("Analyse again")
    page.get_by_role("dialog").get_by_role("button", name="Analyse again", exact=True).click()
    expect(page.locator(".warn")).to_contain_text("minute")
    expect(page.locator(".reply")).to_contain_text("Reviewed this order.")
    click("Resolve ticket")
    click("Reopen ticket")
    page.reload()
    if width < 800:
        page.locator(".row").first.click()
    expect(page.locator(".reply")).to_contain_text("Reviewed this order.")
    if width < 800:
        click("Inbox")
    click("Settings")
    click("Reset inbox")
    click("Confirm reset")
    expect(page.locator(".row")).to_have_count(6)
    assert not errors
    page.close()
