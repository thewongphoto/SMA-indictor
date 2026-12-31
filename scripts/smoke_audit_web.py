"""Controlled phone journeys on the production bundle. No remote prices or delivery."""
import time
from pathlib import Path

from playwright.sync_api import expect
from scripts.yahoo_test_data import bars_ending

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "artifacts/history-web"



def check_phone_journey(pw, browser, engine, url):
    profile = pw.devices["iPhone 13"].copy()
    profile.pop("default_browser_type")
    profile.update(viewport={"width": 390, "height": 844}, device_scale_factor=1,
                   color_scheme="dark", service_workers="block")
    with browser.new_context(**profile) as context:
        exercise(engine, context.new_page(), url)


def exercise(engine, page, url):
    errors, requests = [], []
    page.on("pageerror", lambda e: errors.append(str(e)))
    bars = bars_ending()
    security = dict(key="YAHOO:AAPL", ticker="AAPL", symbol="AAPL", name="Apple Inc.", region="US",
                    currency="USD", timezone="America/New_York", logo_url="/logos/apple.png")
    data = dict(security=security, dates=[b["date"] for b in bars], preview=False, stale=False,
                prices=[bar["adj_close"] * (.97 if i < 1600 else 1) for i, bar in enumerate(bars)],
                currency="USD", scenario="Yahoo EOD", fetched_at=time.time() - 90000)

    def history(route):
        assert route.request.post_data_json["key"] == security["key"]
        requests.append("history")
        if requests.count("history") == 2:
            route.fulfill(status=503, json={"error": "Temporarily unavailable"})
        else:
            route.fulfill(json=data)

    def search(route):
        requests.append("search")
        route.fulfill(json={"results": [security]})

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def capture(name):
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path=str(OUT / f"{engine}-audit-{name}.png"))

    page.route("**/api/market/search", search)
    page.route("**/api/market/history", history)
    page.route("**/api/push/public-config", lambda r: r.fulfill(json={"ready": True, "owner": False}))
    page.goto(url)
    button("Find a security").click()
    page.get_by_placeholder("Company name or ticker").fill("Apple")
    button("Search").click()
    page.get_by_role("button", name="Apple Inc.").click()
    button("Find best SMA for 12 signals / year").click()
    button("Save").wait_for(timeout=150000)
    expect(page.locator(".frequency-match")).to_contain_text("7.2 fewer per year")
    expect(page.locator(".frequency-values b")).to_have_text(["12", "4.8"])
    backtest = page.locator(".backtest")
    table = backtest.get_by_role("table", name="Investment strategy comparison")
    expect(backtest.locator(".segments [aria-pressed=true]")).to_have_text("Max")
    expect(table.locator(".backtest-gap strong")).to_have_text(["+$8.77", "−$10.58"])
    backtest.get_by_role("button", name="Custom", exact=True).click()
    backtest.get_by_label("Years of history").fill("0.01")
    backtest.get_by_role("button", name="Apply", exact=True).click()
    expect(backtest).to_contain_text("No upward crossings", timeout=30000)
    expect(table.locator(".backtest-value strong")).to_have_text(["$0.00"] * 3)
    expect(table.locator(".backtest-value small")).to_have_text(["—"] * 3)
    expect(table.locator(".backtest-gap strong")).to_have_text(["—"] * 2)
    expect(table.locator(".backtest-gap small")).to_have_text(["Baseline", "—", "—"])
    backtest.get_by_role("button", name="1Y", exact=True).click()
    expect(backtest).to_contain_text("$500 invested per strategy", timeout=30000)
    expect(backtest.locator(".backtest-summary")).to_have_text("5 buys each · Nov 2025 – Nov 2026")
    expect(table.locator("tbody th small")).to_have_text(["SMA (337 days)", "500 samples"])
    expect(table.locator(".backtest-value strong")).to_have_text(["$533.65", "$508.70", "$524.58"])
    expect(table.locator(".backtest-value small.positive")).to_have_text(["+6.7%", "+1.7%", "+4.9%"])
    expect(table.locator(".backtest-gap strong")).to_have_text(["−$24.95", "−$9.07"])
    expect(table.locator(".backtest-gap small")).to_have_text(["Baseline", "−4.7%", "−1.7%"])
    ranges = page.locator(".ranges")
    for width in (320, 390):
        page.set_viewport_size({"width": width, "height": 720})
        boxes = ranges.locator("button").evaluate_all(
            "els=>els.map(el => el.getBoundingClientRect().toJSON())")
        assert len(boxes) == 7 and all(b["left"] >= 0 and b["right"] <= width and
                                       min(b["width"], b["height"]) >= 44 for b in boxes), boxes
        assert len({b["top"] for b in boxes}) == (2 if width == 320 else 1)
        ranges.get_by_role("button", name="Max", exact=True).click()
        expect(page.locator(".frequency-values b")).to_have_text(["12", "4.8"])
        capture(f"ranges-{width}")
        expect(backtest.locator(".segments [aria-pressed=true]")).to_have_text("1Y")
        assert table.evaluate("""table => table.getBoundingClientRect().right <= innerWidth &&
            [...table.querySelectorAll('td,th')].every(cell => cell.scrollWidth <= cell.clientWidth)""")
        backtest.evaluate("el => el.scrollIntoView({block:'start'})")
        capture(f"comparison-{width}")
        ranges.get_by_role("button", name="1Y", exact=True).click()
    page.set_viewport_size({"width": 390, "height": 844})
    button("4").click()
    expect(button("Save")).to_be_disabled()
    capture("pending")
    button("Recalculate for 4 signals / year").click()
    expect(button("Save")).to_be_enabled(timeout=150000)
    expect(page.locator(".frequency-values b")).to_have_text(["4", "4.0"])
    expect(page.locator(".frequency-match")).to_contain_text("Matches to one decimal")
    button("Save").click()
    drawer = page.get_by_role("dialog", name="Saved SMA lines")
    expect(drawer).to_contain_text("4 signals/year")
    expect(drawer.locator(".delivery")).to_have_text("Add to Home Screen")
    button("Close").click()
    button("Home").click()
    expect(page.locator(".quote-status")).to_contain_text("USD · Adjusted close")
    page.locator(".card-heading").click()
    expect(page.locator(".saved-row")).to_contain_text("Add to Home Screen")
    button("Alerts").click()
    expect(page.locator(".delivery")).to_have_text("Add to Home Screen")
    line_toggle = page.get_by_role("switch", name="Alerts for ")
    line_toggle.click()
    expect(page.locator(".delivery")).to_have_text("Line alerts off")
    line_toggle.click()
    expect(page.locator(".delivery")).to_have_text("Add to Home Screen")
    capture("alerts")
    button("Home").click()
    page.locator(".saved-row").click()
    expect(page.locator(".quote-status")).to_contain_text("Refresh failed", timeout=30000)
    capture("failed-refresh")
    button("Home").click()
    expect(page.locator(".quote-status")).to_contain_text("Refresh failed")
    data["fetched_at"] = time.time()
    button("Retry AAPL prices").click()
    expect(page.locator(".quote-warning")).to_have_count(0)
    assert requests == ["search", "history", "history", "history"], requests
    button("Charts").click()
    expect(page.locator(".quote-warning")).to_have_count(0)
    expect(button("Saved")).to_be_visible()
    button("12").click()
    button("Recalculate for 12 signals / year").click()
    preview = page.locator('[data-series="active"]')
    expect(preview).to_have_attribute("stroke-dasharray", "12 8", timeout=120000)
    color = preview.get_attribute("stroke")
    assert color != page.locator('[data-series^="saved-"]').get_attribute("stroke")
    expect(page.locator(".chart-legend")).to_contain_text("Preview")
    page.locator(".chart-section").evaluate("el => el.scrollIntoView()")
    capture("preview")
    button("Save").click()
    button("Save as a new line").click()
    expect(drawer.get_by_role("switch")).to_have_count(2)
    button("Close").click()
    expect(page.locator('[data-series^="saved-"]').last).to_have_attribute("stroke", color)
    expect(preview).to_have_count(0)
    # Archive the last two lines, reopen Home, undo, then check the persistent route.
    for remaining in (1, 0):
        button("Edit").last.click()
        button("Archive line").click()
        expect(button("Edit")).to_have_count(remaining)
    button("Home").click()
    expect(button("View archive (2)")).to_be_visible()
    capture("empty-archive")
    button("Undo").click()
    expect(page.locator(".card-heading")).to_have_count(1)
    expect(button("Undo")).to_have_count(0)
    button("Charts").click()
    button("Edit").click()
    button("Archive line").click()
    expect(button("Edit")).to_have_count(0)
    page.reload()
    button("View archive (2)").click()
    button("Restore").first.click()
    expect(button("Restore")).to_have_count(1)
    button("Home").click()
    expect(page.locator(".card-heading")).to_have_count(1)
    assert not errors, errors
    print(engine, "PASS targets, ranges, comparison, no buys, save, alerts, quote retry, preview colours, archive and Undo", flush=True)
