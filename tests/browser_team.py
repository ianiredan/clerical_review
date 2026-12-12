"""Run against a disposable instance with lead, alex and blair accounts."""
import os
import sys

from playwright.sync_api import expect, sync_playwright


def login(browser, name):
    page = browser.new_page(viewport={"width": 1366, "height": 860})
    page.set_default_timeout(10000)
    page.goto(f"http://127.0.0.1:{int(sys.argv[1])}")
    page.get_by_label("Username", exact=True).fill(name)
    page.get_by_label("Password", exact=True).fill(os.environ["TEST_PASSWORD"])
    page.get_by_role("button", name="Sign in").click()
    expect(page.locator("#account")).to_contain_text(name)
    return page


def click(page, action):
    page.locator(f'[data-action="{action}"]').click()


def team(browser):
    first = login(browser, "alex")
    expect(first.locator("#queue-state")).to_contain_text("Shared queue")
    expect(first.locator("#number")).to_have_text("1")
    expect(first.locator('[data-action="skip"]')).to_have_text("Next available")
    expect(first.locator("#lock")).to_contain_text("Locked here")
    second = login(browser, "blair")
    expect(second.locator("#number")).to_have_text("2")
    click(second, "previous")
    expect(second.locator("#lock")).to_contain_text("Locked by alex")
    expect(second.locator('[data-action="match"]')).to_be_disabled()
    first.locator("#comment").fill("Check original")
    first.keyboard.press("Escape")
    first.keyboard.press("3")
    expect(first.locator("#number")).to_have_text("2")
    lead = login(browser, "lead")
    expect(lead.locator("#status")).to_have_text("Needs review")
    expect(lead.locator("#comment")).to_have_value("Check original")
    if len(sys.argv) > 2:
        lead.screenshot(path=sys.argv[2], full_page=True)
    click(lead, "supervise")
    lead.get_by_text("Non-match", exact=True).last.click()
    lead.get_by_text("Manual cleanup required", exact=True).click()
    lead.get_by_label("Reason (required)").fill("Confirmed separate records")
    lead.get_by_role("button", name="Save final decision").click()
    expect(lead.locator("#status")).to_have_text("Final · Non-match + cleanup")
    click(second, "refresh")
    expect(second.locator("#lock")).to_contain_text("Final decision by lead")
    expect(second.locator("#comment")).to_have_value("Check original")
    click(lead, "work")
    expect(lead.get_by_text("Shared queue", exact=True)).to_be_visible()
    expect(lead.get_by_role("button", name="Apply assignment")).to_have_count(0)
    lead.get_by_text("Pair 1 history").click()
    expect(lead.get_by_text("Supervisor decision · lead", exact=False)).to_be_visible()
    lead.keyboard.press("Escape")
    click(lead, "supervise")
    lead.get_by_label("Reason (required)").fill("Further evidence")
    lead.get_by_role("button", name="Reopen pair").click()
    expect(lead.locator("#status")).to_have_text("Needs review")
    click(first, "work")
    first.get_by_role("button", name="Sign out").click()
    expect(first.get_by_role("button", name="Sign in")).to_be_visible()
    click(second, "skip")
    expect(second.locator("#number")).to_have_text("2")
    expect(second.locator("#lock")).to_contain_text("Locked here")


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        try:
            team(browser)
        finally:
            browser.close()
    print("Team browser smoke test passed")
