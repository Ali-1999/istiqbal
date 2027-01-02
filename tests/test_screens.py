"""Opens the dashboard in a real browser. Skipped where Playwright and its Chromium are not installed."""
import threading
import time

import pytest
import uvicorn

from app.main import app

sync = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def url(monkeypatch):
    monkeypatch.setenv("DEMO", "1")
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    end = time.time() + 15
    while not server.started and thread.is_alive() and time.time() < end:
        time.sleep(0.05)
    assert server.started
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(10)


def test_top_bar_fits_every_screen_width(url):
    with sync.sync_playwright() as p:
        try:
            browser = p.chromium.launch()
        except sync.Error as e:
            pytest.skip(str(e).splitlines()[0])
        page = browser.new_page()
        # A real install shows the account menu, which the demo does not have.
        page.route("**/api/me", lambda r: r.fulfill(json={"role": "owner", "demo": False, "try_it": True, "name": "Hessa Mohammed"}))
        page.goto(url + "/#overview")
        page.wait_for_selector(".page")
        page.click(".acct summary")
        wrong = []
        for width in (320, 375, 600, 760, 761, 768, 820, 900, 1000, 1001, 1024, 1180, 1366):
            page.set_viewport_size({"width": width, "height": 800})
            m = page.evaluate("""() => { const r = s => document.querySelector(s).getBoundingClientRect();
                return { wide: document.documentElement.scrollWidth, out: r("#out").right, bar: r(".top").bottom, biz: r(".biz").bottom, nav: r("nav").right }; }""")
            if m["wide"] > width or m["out"] > width or m["nav"] > width or m["biz"] > m["bar"]:
                wrong.append((width, m))
        browser.close()
    assert not wrong
