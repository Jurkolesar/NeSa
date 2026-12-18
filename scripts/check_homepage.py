"""Offline browser smoke test. Start Elostirion on port 8765 before running."""

from playwright.sync_api import expect, sync_playwright


def check(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
    # A simulated phone call must never change an office work order.
    page.on("request", lambda r: errors.append(r.url) if r.method == "POST" else None)
    page.goto("http://127.0.0.1:8765/")
    get = page.locator
    expect(get("#title")).to_have_text("Elostirion")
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
    expect(get("#speed")).to_have_text("75 km/h")
    expect(get("#wind-alert")).to_contain_text("Weather hold")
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
    get("#listen").click()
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
    page.goto("http://127.0.0.1:8765/#orders/open")
    expect(get("h1")).to_have_text("Work orders")
    assert not errors, errors
    page.close()
    print(f"{width}x{height} passed")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for viewport in [(1366, 768), (800, 950), (390, 844), (320, 670)]:
            check(browser, *viewport)
