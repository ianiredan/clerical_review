"""Run against a disposable instance with lead, alex and blair accounts."""
import os
import sys

from playwright.sync_api import expect, sync_playwright


def login(browser, name, *, practice=False):
    page = browser.new_context(viewport={"width": 1366, "height": 860}).new_page()
    page.set_default_timeout(10000)
    page.goto(f"http://127.0.0.1:{int(sys.argv[1])}")
    page.get_by_label("Username", exact=True).fill(name)
    page.get_by_label("Password", exact=True).fill(os.environ["TEST_PASSWORD"])
    page.get_by_role("button", name="Sign in").click()
    if practice:
        page.get_by_text("Practice with synthetic data", exact=True).click()
        page.get_by_text("Load synthetic demo", exact=True).click()
        expect(page.locator("#account")).to_contain_text(name)
    return page


def click(page, action):
    page.locator(f'[data-action="{action}"]').click()


def team(browser):
    first = login(browser, "alex", practice=True)
    expect(first.locator("#queue-state")).to_contain_text("Shared queue")
    expect(first.locator("#number")).to_have_text("1")
    expect(first.locator('[data-action="skip"]')).to_have_text("Next available")
    expect(first.locator("#lock")).to_contain_text("Locked here")
    second = login(browser, "blair", practice=True)
    expect(second.locator("#number")).to_have_text("2")
    click(second, "previous")
    expect(second.locator("#lock")).to_contain_text("Locked by alex")
    expect(second.locator('[data-action="match"]')).to_be_disabled()
    first.locator("#comment").fill("Check original")
    first.keyboard.press("Escape")
    first.keyboard.press("3")
    expect(first.locator("#number")).to_have_text("2")
    lead = login(browser, "lead", practice=True)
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
    # A second session claims one pair while the first is deciding a cluster.
    def demo(page):
        click(page, "import")
        page.get_by_text("Practice with synthetic data", exact=True).click()
        page.get_by_text("Load cluster demo", exact=True).click()
        expect(page.locator("#filename")).to_have_text("Synthetic clusters.csv")

    demo(first)
    first.get_by_text("View cluster C-001", exact=True).click()
    first.get_by_label("Match pair 1", exact=True).check()
    demo(second)
    expect(second.locator("#number")).to_have_text("2")
    first.get_by_text("Save 3 decisions", exact=True).click()
    expect(first.get_by_text("Nothing saved.", exact=False)).to_be_visible()
    expect(first.locator("#reviewed")).to_have_text("0 reviewed")
    first.get_by_role("button", name="Refresh cluster").click()
    locked = first.locator('.cluster-grid tr[data-record="R3"]')
    expect(locked.get_by_text("Locked · blair", exact=True)).to_be_visible()
    expect(locked.get_by_role("checkbox")).to_have_count(0)
    first.get_by_label("Match pair 1", exact=True).check()
    first.get_by_text("Save 2 decisions", exact=True).click()
    expect(first.locator("#reviewed")).to_have_text("2 reviewed")
    expect(first.locator("#number")).to_have_text("4")
    demo(lead)
    lead.get_by_text("View cluster C-001", exact=True).click()
    grid = lead.locator(".cluster-grid")
    expect(grid.locator("tr[data-record]")).to_have_count(4)
    expect(grid.get_by_role("checkbox")).to_have_count(0)
    expect(grid.locator('tr[data-record="R2"] .badge')).to_have_text("Saved · Match")
    expect(grid.locator('tr[data-record="R4"] .badge')).to_have_text("Saved · Non-match")
    lead.keyboard.press("Escape")
    expect(grid).to_be_hidden()
    click(first, "undo")
    expect(first.locator("#reviewed")).to_have_text("0 reviewed")
    expect(first.locator("#number")).to_have_text("1")
    click(first, "work")
    first.get_by_role("button", name="Sign out").click()
    expect(first.get_by_role("button", name="Sign in")).to_be_visible()
    click(second, "previous")
    expect(second.locator("#number")).to_have_text("1")
    expect(second.locator("#lock")).to_contain_text("Locked here")

    # Only the supervisor uploads. Reviewers start at a signed-in queue picker.
    waiting = login(browser, "alex")
    expect(waiting.get_by_text("No shared queues yet.", exact=False)).to_be_visible()
    expect(waiting.locator('input[type="file"]')).to_have_count(0)
    waiting.reload()
    expect(waiting.get_by_text("No shared queues yet.", exact=False)).to_be_visible()
    click(lead, "import")
    lead.locator('input[type="file"]').set_input_files({
        "name": "remember.csv", "mimeType": "text/csv",
        "buffer": b"id_l,id_r,name_l,name_r\n001,002,Ada,Adah\n003,004,Ben,Benny\n005,006,Lee,Li\n",
    })
    lead.get_by_label("Queue name", exact=True).fill("December trial")
    lead.get_by_role("button", name="Publish queue").click()
    expect(lead.locator("#filename")).to_have_text("December trial")
    click(second, "import")
    expect(second.locator('input[type="file"]')).to_have_count(0)
    second.get_by_role("button", name="Open queue").click()
    expect(second.locator("#filename")).to_have_text("December trial")
    click(second, "match")
    expect(second.locator("#number")).to_have_text("2")
    click(second, "next")
    expect(second.locator("#number")).to_have_text("3")
    for _ in range(2):
        second.reload()
        expect(second.locator("#account")).to_contain_text("blair")
        expect(second.locator("#filename")).to_have_text("December trial")
        expect(second.locator("#number")).to_have_text("3")
        expect(second.locator("#lock")).to_contain_text("Locked here")
        expect(second.locator("#reviewed")).to_have_text("1 reviewed")
    # Independent tabs still require sign-in.
    fresh = second.context.new_page()
    fresh.goto(second.url)
    expect(fresh.get_by_role("button", name="Sign in")).to_be_visible()
    fresh.close()
    click(second, "work")
    second.get_by_role("button", name="Sign out").click()
    expect(second.get_by_role("button", name="Sign in")).to_be_visible()
    second.reload()
    expect(second.get_by_role("button", name="Sign in")).to_be_visible()
    again = login(browser, "blair")
    expect(again.locator("#filename")).to_have_text("December trial")
    expect(again.locator("#number")).to_have_text("2")
    expect(again.locator("#reviewed")).to_have_text("1 reviewed")
    expect(again.locator("tr.identifier td").first).to_have_text("003")
    waiting.get_by_role("button", name="Refresh list").click()
    expect(waiting.get_by_text("1 of 3 pairs reviewed", exact=True)).to_be_visible()
    if len(sys.argv) > 2:
        waiting.screenshot(path=sys.argv[2] + ".picker.png", full_page=True)
    waiting.get_by_role("button", name="Open queue").click()
    expect(waiting.locator("#number")).to_have_text("3")
    expect(waiting.locator("tr.identifier td").first).to_have_text("005")
    expect(waiting.locator("#lock")).to_contain_text("Locked here")
    click(again, "work")
    again.get_by_role("button", name="Clear queue selection").click()
    expect(again.locator("#notice")).to_contain_text("Next sign-in")
    expect(again.locator("#filename")).to_have_text("December trial")
    click(again, "work")
    again.get_by_role("button", name="Sign out").click()
    expect(again.get_by_role("button", name="Sign in")).to_be_visible()
    reset = login(browser, "blair")
    expect(reset.get_by_role("button", name="Open queue")).to_be_visible()
    expect(reset.get_by_text("1 of 3 pairs reviewed", exact=True)).to_be_visible()

    # When several queues exist the reviewer must explicitly choose a named version.
    click(lead, "import")
    lead.get_by_text("Publish a queue", exact=True).click()
    lead.locator('input[type="file"]').set_input_files({
        "name": "second.csv", "mimeType": "text/csv",
        "buffer": b"id_l,id_r,name_l,name_r\n101,102,Chris,Christine\n",
    })
    lead.get_by_role("button", name="Publish queue").click()
    expect(lead.locator("#filename")).to_have_text("second.csv")
    reset.get_by_role("button", name="Refresh list").click()
    expect(reset.get_by_role("button", name="Open queue")).to_have_count(0)
    reset.get_by_role("combobox").click()
    reset.get_by_role("option", name="second.csv").click()
    reset.get_by_role("button", name="Open queue").click()
    expect(reset.locator("#filename")).to_have_text("second.csv")
    expect(reset.locator("tr.identifier td").first).to_have_text("101")
    expect(waiting.locator("#filename")).to_have_text("December trial")


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        try:
            team(browser)
        finally:
            browser.close()
    print("Team browser smoke test passed")
