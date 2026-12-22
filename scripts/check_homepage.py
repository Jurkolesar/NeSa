"""Read-only browser smoke test. Run against a local Elostirion server."""

import os

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:" + os.environ.get("ELO_TEST_PORT", "8765")


def check_slide_navigation(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900}, reduced_motion="no-preference")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.add_init_script("""addEventListener('pagereveal', event => {
        window.navigationReady = event.viewTransition?.ready;
    })""")
    page.goto(BASE)
    page.locator("#forward").click()
    expect(page.locator("#number")).to_have_text("02")
    page.wait_for_function("document.querySelector('.turbines use').getAnimations()[0].currentTime > 300")
    page.locator("a.office").click()
    expect(page.locator(".stats")).to_be_visible()
    if page.evaluate("'onpagereveal' in window"):
        page.wait_for_function("'navigationReady' in window")
        assert page.evaluate("window.navigationReady instanceof Promise")
        page.evaluate("window.navigationReady")
    expect(page.locator("h1")).to_have_text("Operations overview")
    assert not errors, errors
    page.close()
    print("Weather slide to office navigation passed")


def check_motion(browser):
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(BASE)
    layers = [page.locator(selector).first for selector in (
        ".mountains", ".clouds", ".lines", ".current path", ".ticker ul"
    )]
    for layer in layers:
        expect(layer).to_have_css("animation-play-state", "running")
    page.wait_for_function("document.querySelector('.lines').getAnimations()[0].currentTime > 300")
    page.locator(".counter i").evaluate("el => el.getAnimations()[0].currentTime = 11900")
    expect(page.locator("#number")).to_have_text("02")
    page.locator("#back").click()
    page.locator("#motion").click()
    for layer in layers:
        expect(layer).to_have_css("animation-play-state", "paused")
    for target in ("#demo", "#voice", "#grid"):
        page.locator("#forward").click()
        expect(page.locator("#explore-slide")).to_have_attribute("href", target)
        expect(page.locator(".panorama[aria-hidden=false]")).to_have_count(1)
        if target == "#demo":
            rotor = page.locator(".turbines use").first
            expect(rotor).to_have_css("animation-play-state", "paused")
            page.locator("#motion").click()
            expect(rotor).to_have_css("animation-play-state", "running")
            page.wait_for_function("document.querySelector('.turbines use').getAnimations()[0].currentTime > 100")
    expect(rotor).to_have_css("animation-play-state", "paused")
    page.locator("#explore-slide").click()
    expect(page.locator("#grid")).to_have_class("block enter")
    expect(page.locator(".lines")).to_have_css("animation-play-state", "paused")
    page.locator("a.office").click()
    expect(page.locator(".stats")).to_be_visible()
    expect(page.locator(".lead")).to_have_css("position", "relative")
    page.wait_for_function("document.querySelector('.lead').getAnimations({subtree:true}).some(a => a.animationName === 'pan-line' && a.currentTime > 100)")
    page.locator("#motion").click()
    expect(page.locator("#motion")).to_have_attribute("aria-label", "Play animation")
    page.locator("header .brand").click()
    expect(page.locator(".counter i")).to_have_css("animation-play-state", "paused")
    assert not errors, errors
    page.close()
    print("Panorama, ticker and slide controls passed")


def check_roles(browser):
    context = browser.new_context(reduced_motion="reduce")
    manager = context.new_page()
    manager.goto(BASE)
    manager.evaluate("localStorage.setItem('elo-view', 'TECH-02')")
    manager.locator("a.office").click()
    expect(manager.locator(".stats")).to_be_visible()
    state = manager.request.get(BASE + "/dashboard").json()
    if state["demo"]:
        for tech in state["technicians"]:
            crew = context.new_page()
            crew.set_viewport_size({"width": 390, "height": 844})
            crew.goto(BASE)
            crew.locator("a.field").click()
            expect(crew.locator(".roster")).to_be_visible()
            crew.get_by_role("link", name=tech["name"], exact=False).click()
            expect(crew).to_have_url(BASE + "/technician.html?as=" + tech["id"])
            crew.reload()
            expect(crew.locator("h1")).to_have_text(tech["name"])
            expect(crew.locator('nav, [data-action="upload"], [data-action="approve"]')).to_have_count(0)
            assigned = [o["id"] for o in state["orders"] if o["technician_id"] == tech["id"]]
            assert sorted(assigned) == sorted(crew.evaluate("data.orders.map(order => order.id)"))
            assert crew.evaluate("document.documentElement.scrollWidth === innerWidth")
            manager.reload()
            expect(manager.locator("#view-switch")).to_have_value("")
            expect(crew.locator("#view-switch")).to_have_value(tech["id"])
        crew.locator("#view-switch").select_option("")
        expect(crew).to_have_url(BASE + "/office.html")
        expect(crew.locator(".stats")).to_be_visible()
    context.close()
    print("Manager and technician page separation passed")


def check(browser, width, height):
    page = browser.new_page(viewport={"width": width, "height": height}, reduced_motion="reduce")
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on("response", lambda r: errors.append(r.url) if r.status >= 400 else None)
    # A simulated phone call must never change an office work order.
    page.on("request", lambda r: errors.append(r.url) if r.method == "POST" else None)
    page.goto(BASE)
    get = page.locator
    expect(get("header .brand")).to_have_text("Elostirion")
    expect(get(".panorama")).to_have_count(3)
    assert get(".panorama img").evaluate_all("images => images.length === 5 && images.every(i => i.naturalWidth > 0)")
    get("#forward").click()
    expect(get("#number")).to_have_text("02")
    get("#explore-slide").click()
    expect(get("#rank")).to_be_visible()
    get("header .brand").click()
    get("#back").press("ArrowLeft")
    expect(get("#number")).to_have_text("01")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(get("#motion")).to_have_attribute("aria-label", "Play animation")
    expect(get(".panorama img").first).to_have_css("animation-play-state", "paused")
    get("#motion").click()
    expect(get("#motion")).to_have_attribute("aria-label", "Pause animation")
    get("#motion").click()
    if get("#menu").is_visible():
        get("#menu").click()
        expect(get("nav")).to_be_visible()
        page.keyboard.press("Escape")
        expect(get("nav")).not_to_be_visible()

    get(".target").click()
    expect(get("#finding")).to_have_text("Broken insulator")
    get("#dismiss").click()
    get('.horizon a').click()
    assert page.evaluate("""document.querySelector('.ticker').getBoundingClientRect().bottom <= 1 &&
        document.querySelector('#grid .eyebrow').getBoundingClientRect().top >
        document.querySelector('header').getBoundingClientRect().bottom""")
    get("#forecast").click()
    expect(get("#forecast")).to_have_attribute("aria-pressed", "true")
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
    expect(get("#forecast")).to_have_attribute("aria-pressed", "false")
    get("header .brand").click()
    if get("#menu").is_visible():
        get("#menu").click()
    get('nav a[href="#workflow"]').click()
    get('[aria-controls="inspect"]').click()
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
    get("#back").click()
    expect(get("#number")).to_have_text("03")
    get("#explore-slide").click()
    page.wait_for_function("document.querySelector('audio').currentTime > 0.1")
    get("#rate").click()
    expect(get("#rate")).to_have_text("1.5×")
    get(".transcript button").nth(2).click()
    expect(get(".transcript button").nth(2)).to_have_class("current")
    get("#toggle").click()
    expect(get("#toggle")).to_have_attribute("aria-label", "Play call")
    get("summary").last.click()
    expect(get("details").last.locator("p")).to_be_visible()
    expect(get("footer .brand use")).to_have_attribute("href", "#mark")
    expect(get("footer .signature text")).to_have_text("ELOSTIRION")
    expect(get("footer .signature")).to_have_css("stroke", "rgb(250, 250, 250)")
    assert get("footer .signature").bounding_box()["width"] >= width * .88
    get('footer a[href="#top"]').last.click()
    expect(get(".hero")).to_be_in_viewport()
    get("a.office").click()
    expect(get("h1")).to_have_text("Operations overview")
    assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    expect(get("html")).to_have_css("background-color", "rgb(11, 12, 13)")
    expect(get("#motion")).to_have_attribute("aria-label", "Play animation")
    state = page.request.get(BASE + "/dashboard").json()
    if not state["calls_enabled"]:
        expect(get('[data-action="ring"]')).to_be_disabled()
    if state["workspace"] == "operational" and not state["towers"]:
        expect(get(".stat strong")).to_have_text(["0"] * 4)
        expect(get(".intake button")).to_have_text("Add tower")
        expect(get(".intake button")).to_have_css("background-color", "rgb(250, 250, 250)")
        get(".intake button").click()
        expect(get("#resource")).to_be_visible()
        page.keyboard.press("Escape")
    # An empty office mounts the compact scene without any public demo controls.
    if get("office-landscape").count():
        expect(get("office-landscape canvas")).to_have_count(2)
        page.wait_for_function("""() => document.querySelector(
            'office-landscape canvas'
        ).getContext('2d').getImageData(0, 0, 1, 1).data[3] > 0""")
    # Manager navigation hides these tabs; the office still supports deep links.
    page.goto(BASE + "/office.html#resources")
    get('a[href="#resources/stock"]').click()
    expect(get(".resource-row")).to_have_count(len(state["stock"]))
    page.goto(BASE + "/office.html#calls")
    if not state["calls_enabled"]:
        expect(get(".phone-tools")).to_have_text("Calling is not configured on this server.")
    page.goto(BASE + "/#orders/open")
    expect(get("h1")).to_have_text("Work orders")
    assert get('.orders [data-action="approve"]').evaluate_all("""buttons =>
        buttons.every(b => b.getBoundingClientRect().right < b.closest('.orders').getBoundingClientRect().right)
    """)
    page.get_by_role("button", name="Switch to light theme").press("Enter")
    expect(get("html")).to_have_css("color-scheme", "light")
    expect(get(".orders")).to_have_css("background-color", "rgb(255, 255, 255)")
    page.reload()
    expect(get("h1")).to_have_text("Work orders")
    expect(get("html")).to_have_css("background-color", "rgb(245, 245, 244)")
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
        browser = playwright.chromium.launch(channel=os.environ.get("ELO_TEST_CHANNEL"))
        check_roles(browser)
        check_slide_navigation(browser)
        check_motion(browser)
        for viewport in [(1366, 768), (800, 950), (390, 844), (320, 670)]:
            check(browser, *viewport)
