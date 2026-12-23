"""Saker for desktop signs in through the browser, then opens #/handoff in the page that is already open."""
import json
import os

from playwright.sync_api import expect, sync_playwright
from test_work_journey import stack  # noqa: F401


def test_finished_browser_sign_in_reaches_the_open_app(stack):  # noqa: F811
    used = []

    def exchange(route):
        used.append(route.request.post_data_json["token"])
        route.fulfill(status=200, content_type="application/json", body=json.dumps({"access_token": stack["token"]}))

    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(executable_path=os.getenv("E2E_CHROME_PATH") or None, args=["--no-sandbox"])
        page = browser.new_page()
        page.add_init_script("window.__SAKER_DESKTOP__ = { version: '1.4.1', platform: 'windows' };")
        page.route("**/account/handoff/exchange", exchange)
        page.goto(stack["url"] + "/#/")
        expect(page.get_by_role("button", name="Continue with your browser")).to_be_visible()
        # What the app does when the browser hands back: only the part after # changes, so nothing loads by itself.
        page.evaluate("location.hash = '#/handoff?token=one-time'")
        expect(page.get_by_label("Describe the task")).to_be_visible(timeout=15_000)
        assert used == ["one-time"]
        assert "one-time" not in page.url
        browser.close()
