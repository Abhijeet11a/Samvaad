"""Run after a hosted build with Chrome and Python Playwright. All traffic is synthetic."""
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(__file__).resolve().parents[1] / "apps/web/dist"
ORIGIN = "https://studio.example"


def check_actions(page, dialog, width):
    buttons = [dialog.get_by_role("button", name=name, exact=True)
               for name in ("Switch account", "Sign out", "Delete account")]
    for viewport in (320, 375, 390, 470, 1366):
        page.set_viewport_size({"width": viewport, "height": 844})
        dialog.locator("h1").focus()
        for button in buttons:
            page.keyboard.press("Tab")
            expect(button).to_be_focused()
        frame = dialog.bounding_box()
        assert frame["x"] >= 12 and frame["x"] + frame["width"] <= viewport - 12
        assert dialog.evaluate("d => d.scrollWidth <= d.clientWidth")
        a, b, danger = [button.bounding_box() for button in buttons]
        assert a["height"] == b["height"] >= 44 and danger["height"] >= 44
        assert danger["y"] - b["y"] - b["height"] >= 24
        if viewport <= 480:
            assert a["width"] == b["width"] == danger["width"]
            assert b["y"] - a["y"] - a["height"] == 12
        else:
            assert a["y"] == b["y"] and b["x"] - a["x"] - a["width"] == 12
        for button in buttons:
            expect(button).to_be_in_viewport(ratio=1)
            assert button.evaluate("b => b.scrollWidth <= b.clientWidth && b.scrollHeight <= b.clientHeight")
    page.set_viewport_size({"width":width, "height":844})


def check(page, width):
    signed = False
    sent = []
    status_checks = []

    def respond(route):
        nonlocal signed
        url = route.request.url
        if not url.startswith(ORIGIN + "/"):
            return route.abort()
        path = urlsplit(url).path
        if path.startswith("/assets/") or path == "/mark.svg":
            return route.fulfill(path=ROOT / path[1:])
        if path in ("/", "/signed-in"):
            html = (ROOT / "index.html").read_text(encoding="utf8")
            return route.fulfill(content_type="text/html", body=html.replace(
                "<head>", '<head><meta name="samvaad-mode" content="public">'))
        if path == "/api/auth/google":
            signed = True
            return route.fulfill(content_type="text/html", body="<script>location.replace('/signed-in')</script>")
        if path == "/api/feedback":
            sent.append(route.request.post_data_json)
            return route.fulfill(json={"ok": True})
        if path == "/api/logout":
            signed = False
            return route.fulfill(json={"ok": True})
        if path == "/api/account":
            if signed and width < 600:
                return route.fulfill(json=dict(signedIn=True, email="reader@example.invalid", unlimited=True, remaining=0, limit=0, accountLimit=3000))
            return route.fulfill(json=dict(signedIn=signed, **({"email":"reader@example.invalid"} if signed else {}), remaining=3000 if signed else 500,
                                           limit=3000 if signed else 500, accountLimit=3000))
        if path == "/api/status":
            status_checks.append(path)
            if len(status_checks) == 1:
                return route.fulfill(status=503, json={})
            return route.fulfill(json={"sarvam": len(status_checks) > 2})
        if path == "/api/analyze":
            progress = page.get_by_role("progressbar")
            expect(progress).to_be_visible()
            assert progress.get_attribute("aria-valuenow") is None
            return route.fulfill(status=402, headers={"X-Samvaad-Quota": "exceeded"},
                                 json={"detail":"Sign in for more words."})
        return route.fulfill(json={"/api/session":{"token":"fixture"}, "/api/projects":[],
                                  "/api/catalog":dict(voices=[], languages=["en-IN"], sounds=[], emotions=[])}.get(path, {}))

    if width < 600:
        page.add_init_script("delete Object.hasOwn; delete Crypto.prototype.randomUUID")
    page.context.route("**/*", respond)
    page.set_default_timeout(6500)
    errors = []
    page.on("pageerror", errors.append)
    page.goto(ORIGIN + "/signed-in")
    expect(page.get_by_text("You’re signed out", exact=True)).to_be_visible()
    page.goto(ORIGIN)
    expect(page.get_by_text("500 guest words left")).to_be_visible()
    script = page.locator("textarea").first
    script.fill("Keep my draft")
    generate = page.get_by_role("button", name="Generate audio").first
    retry = page.get_by_role("button", name="Check again")
    expect(page.locator(".meta").first).to_contain_text("Couldn’t check audio availability")
    expect(generate).to_be_disabled()
    retry.click()
    expect(page.locator(".meta").first).to_contain_text("temporarily unavailable")
    expect(generate).to_be_disabled()
    retry.click()
    expect(generate).to_be_enabled()
    expect(script).to_have_value("Keep my draft")
    script.fill("")
    if width < 600:
        page.locator(".theme-toggle").click()
    page.get_by_role("button", name="Try a sample").click()
    script = page.locator("textarea").first
    sample = script.input_value()
    assert "Aarav: [Nervously]" in sample and "Maa: [Laughs]" in sample
    assert "dupatta" in sample and page.url.endswith("/sample")
    expect(page.get_by_role("button", name="Edit in studio")).to_be_visible()
    page.get_by_role("button", name="Feedback", exact=True).click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_be_visible()
    box = dialog.bounding_box()
    assert 0 <= box["x"] and box["x"] + box["width"] <= width + 1

    dialog.get_by_label("Message").fill("Private suggestion")
    dialog.get_by_text("Send feedback").click()
    expect(dialog.get_by_text("Thank you.", exact=False)).to_be_visible()
    assert sent == [dict(category="idea", message="Private suggestion", contact="")]
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Generate audio").first.click()
    expect(page).to_have_url(ORIGIN + "/login")
    expect(page.get_by_text("Sign in for more words.", exact=True).first).to_be_visible()
    expect(dialog).to_have_count(0)
    with page.context.expect_page() as opened:
        page.locator(".google-auth").click()
    opened.value.wait_for_url("**/signed-in")
    expect(opened.value.get_by_text("Signed in", exact=True)).to_be_visible()
    opened.value.close()
    page.bring_to_front()
    expect(page).to_have_url(ORIGIN + "/", timeout=10000)
    expect(dialog).not_to_be_visible()
    account = page.get_by_role("button", name="Account", exact=True)
    expect(account).to_be_visible()
    expect(page.get_by_role("link", name="Log in", exact=True)).to_have_count(0)
    expect(page.locator(".word-balance")).to_contain_text("Unlimited account words" if width<600 else "3,000 account words left")
    account.click()
    expect(page).to_have_url(ORIGIN + "/account")
    expect(dialog).to_have_count(0)
    dialog = page.locator(".account-page")
    expect(dialog.get_by_text("reader@example.invalid")).to_be_visible()
    expect(dialog.get_by_text("Sign out", exact=True)).to_be_visible(timeout=10000)
    if width < 600:
        expect(dialog.get_by_text("Unlimited account words")).to_be_visible()
        expect(page.locator(".word-balance")).to_contain_text("Unlimited account words")
    else:
        expect(dialog.locator(".allowance")).to_contain_text("3,000 of 3,000")
    page.get_by_text("Back to site").click()
    expect(script).to_have_value(sample)
    account.click()
    check_actions(page, dialog, width)
    page.once("dialog", lambda d: d.dismiss())
    dialog.get_by_text("Switch account").click()
    expect(dialog).to_be_visible()
    page.on("dialog", lambda d: d.accept())
    if width < 600:
        dialog.get_by_text("Switch account").click()
        page.wait_for_url("**/signed-in")
        page.get_by_text("Open a new studio").click()
        expect(page.locator(".word-balance")).to_contain_text("Unlimited account words")
    else:
        dialog.get_by_text("Sign out", exact=True).click()
        expect(page.get_by_text("500 guest words left")).to_be_visible()
    expect(script).to_have_value("")
    assert not errors, errors
    print(width, "feedback, quota, sign-in, script, logout OK")


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        for width in (1366, 390):
            page = browser.new_page(viewport={"width":width, "height":844}, reduced_motion="reduce")
            check(page, width)
            page.context.close()
        browser.close()
