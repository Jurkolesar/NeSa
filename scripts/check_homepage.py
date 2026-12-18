"""Read-only browser smoke test. Run against a local Elostirion server."""

import os

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:" + os.environ.get("ELO_TEST_PORT", "8765")


def check_motion(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    expect(page.locator("#stage")).to_have_text("risk assessment", timeout=15000)
    page.locator("#motion").click()
    expect(page.locator("#stage span")).to_have_css("opacity", "1")
    for name in ("outage planning", "crew dispatch", "grid inspections"):
        page.locator("#trace").click()
        expect(page.locator("#stage")).to_have_text(name)
    assert not errors, errors
    page.close()
    print("Animated and manual stages passed")


def check(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
    # A simulated phone call must never change an office work order.
    page.on("request", lambda r: errors.append(r.url) if r.method == "POST" else None)
    page.goto(BASE)
    get = page.locator
    expect(get(".wordmark")).to_have_text("Elostirion")
    expect(get("#stage")).to_have_text("grid inspections")
    get("#trace").click()
    expect(get("#stage")).to_have_text("risk assessment")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(get("#motion")).to_have_attribute("aria-label", "Play animation")
    get("#motion").click()
    expect(get("#motion")).to_have_attribute("aria-label", "Pause animation")
    get("#motion").click()
    if get("#menu").is_visible():
        get("#menu").click()
        expect(get("nav")).to_be_visible()
        page.keyboard.press("Escape")
        expect(get("nav")).not_to_be_visible()

    get("#weather").click()
    expect(get("#weather")).to_have_attribute("aria-pressed", "true")
    get('.horizon a').click()
    expect(get("#forecast")).to_have_attribute("aria-pressed", "true")
    get("#forecast").click()
    expect(get("#weather")).to_have_attribute("aria-pressed", "false")
    get("#forecast").click()
    get(".pin").first.click()
    expect(get("#viewer")).to_be_visible()
    expect(get("#reading")).to_have_text("Risk 97 / 100")
    get("#detail").click()
    expect(get("#detail")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("ArrowRight")
    expect(get("#finding")).to_have_text("Shackle corrosion")
    expect(get("#detail")).to_have_attribute("aria-pressed", "false")
    get("#explore").click()
    expect(get("#viewer")).not_to_be_visible()
    if width > 740:
        expect(get('nav a[href="#workflow"]')).to_have_attribute("aria-current", "location")
        assert get("#workflow > .eyebrow").bounding_box()["y"] >= get("header").bounding_box()["height"]
    expect(get("#speed")).to_have_text("75 km/h")
    expect(get("#wind-alert")).to_contain_text("Weather hold")
    get('[data-gust="42"]').hover()
    expect(get('.presets [aria-pressed="true"]')).to_have_text("Storm")
    get('[data-gust="42"]').click()
    expect(get("#wind-alert")).to_contain_text("Site clearance still required")
    expect(get("#score")).to_have_text("72 / 100")
    expect(get("#weather")).to_have_attribute("aria-pressed", "false")
    get("header .brand").click()
    get(".actions .primary").click()
    get("#samples button").nth(2).click()
    expect(get("#tower")).to_contain_text("Human review")
    get(".photo").click()
    expect(get("#reading")).to_have_text("Human review")
    page.keyboard.press("Escape")
    get("#samples button").nth(1).click()
    get("#to-risk").click()
    get('[data-gust="75"]').click()
    expect(get("#score")).to_have_text("82 / 100")
    get("#gust").press("Home")
    expect(get("#score")).to_have_text("67 / 100")
    get("#to-plan").click()
    get(".schedule-bar button").last.click()
    expect(get("#crew")).to_contain_text("5 hours")
    get("#plan a").click()
    expect(get("#crew")).to_contain_text("4 hours")
    expect(get("#download")).not_to_be_visible()
    get("#approve").click()
    with page.expect_download() as downloaded:
        get("#download").click()
    pack = downloaded.value.path().read_text()
    assert all(item in pack for item in ["T-001", "T-004", "Thursday", "Simulated", "not a switching instruction"])
    get("#reset").click()
    expect(get("#approve")).to_be_visible()
    expect(get("#download")).not_to_be_visible()

    get("header .brand").click()
    if get("#listen").is_visible():
        get("#listen").click()
    else:
        get("#menu").click()
        get('nav a[href="#voice"]').click()
        get("#toggle").click()
    page.wait_for_function("document.querySelector('audio').currentTime > 0.1")
    get("#rate").click()
    expect(get("#rate")).to_have_text("1.5×")
    get(".transcript button").nth(2).click()
    expect(get(".transcript button").nth(2)).to_have_class("current")
    get("#toggle").click()
    expect(get("#toggle")).to_have_attribute("aria-label", "Play call")
    get("summary").last.click()
    expect(get("details").last.locator("p")).to_be_visible()
    get("a.office").click()
    expect(get("h1")).to_have_text("Operations overview")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(get("html")).to_have_css("background-color", "rgb(6, 5, 8)")
    state = page.request.get(BASE + "/dashboard").json()
    if not state["calls_enabled"]:
        expect(get('[data-action="ring"]')).to_be_disabled()
    if state["workspace"] == "operational" and not state["towers"]:
        expect(get(".stat strong")).to_have_text(["0"] * 4)
        expect(get(".intake button")).to_have_text("Add tower")
        expect(get(".intake button")).to_have_css("background-color", "rgb(206, 180, 255)")
        get(".intake button").click()
        expect(get("#resource")).to_be_visible()
        page.keyboard.press("Escape")
    # An empty office mounts the compact scene without any public demo controls.
    if get("office-landscape").count():
        expect(get("office-landscape canvas")).to_have_count(2)
        page.wait_for_function("""() => document.querySelector(
            'office-landscape canvas'
        ).getContext('2d').getImageData(0, 0, 1, 1).data[3] > 0""")
    get('nav a[href="#resources"]').click()
    get('a[href="#resources/stock"]').click()
    expect(get(".resource-row")).to_have_count(len(state["stock"]))
    get('nav a[href="#calls"]').click()
    if not state["calls_enabled"]:
        expect(get(".phone-tools")).to_have_text("Calling is not configured on this server.")
    page.goto(BASE + "/#orders/open")
    expect(get("h1")).to_have_text("Work orders")
    page.get_by_role("button", name="Switch to light theme").press("Enter")
    expect(get("html")).to_have_css("color-scheme", "light")
    expect(get(".orders")).to_have_css("background-color", "rgb(255, 255, 255)")
    page.reload()
    expect(get("h1")).to_have_text("Work orders")
    expect(get("html")).to_have_css("background-color", "rgb(249, 248, 254)")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    get("header .brand").click()
    expect(get("html")).to_have_css("color-scheme", "light")
    expect(get('meta[name="theme-color"]')).to_have_attribute("content", "#f9f8fe")
    page.get_by_role("button", name="Switch to dark theme").click()
    expect(get("html")).to_have_css("color-scheme", "dark")
    get("a.office").click()
    expect(get("html")).to_have_css("color-scheme", "dark")
    assert not errors, errors
    page.close()
    print(f"{width}x{height} passed")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        check_motion(browser)
        for viewport in [(1366, 768), (800, 950), (390, 844), (320, 670)]:
            check(browser, *viewport)
