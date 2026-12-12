"""Optional end-to-end test against a disposable local Streamlit instance."""
import csv
from io import StringIO
from pathlib import Path
import sys

import pandas as pd
from playwright.sync_api import expect, sync_playwright


def smoke(page, port, screenshot):
    page.set_default_timeout(6000)
    page.on("pageerror", lambda error: print("Frontend error", error))
    page.goto(f"http://127.0.0.1:{port}")
    pair = page.locator("#number")
    expect(pair).to_have_text("1", timeout=15000)
    expect(page.locator("tbody tr")).to_have_count(14)
    expect(page.locator("#score")).to_be_hidden()
    if screenshot:
        page.screenshot(path=screenshot, full_page=True)
    page.set_viewport_size({"width": 1024, "height": 768})
    expect(page.locator('[data-action="match"]')).to_be_in_viewport()
    expect(page.locator("tbody tr").last).to_be_in_viewport()
    page.locator("#shortcuts").click()
    expect(page.get_by_text("Leave comment box")).to_be_visible()
    page.keyboard.press("2")
    expect(pair).to_have_text("1")
    page.keyboard.press("Escape")
    page.locator("#reveal").click()
    expect(page.locator("#score")).to_be_visible()
    page.keyboard.press("c")
    page.keyboard.type("Check 1234")
    expect(pair).to_have_text("1")
    page.keyboard.press("Escape")
    page.locator("#also").check()
    page.keyboard.press("1")
    expect(pair).to_have_text("2")
    expect(page.locator("#score")).to_be_hidden()
    page.reload()
    expect(pair).to_have_text("2")
    page.keyboard.press("ArrowLeft")
    expect(pair).to_have_text("1")
    expect(page.locator("#comment")).to_have_value("Check 1234")
    expect(page.locator("#status")).to_have_text("Match + cleanup")
    page.locator('[data-action="export"]').click()
    with page.expect_download() as event:
        page.get_by_text("Download CSV", exact=True).click()
    content = Path(event.value.path()).read_text(encoding="utf-8-sig")
    result, = csv.DictReader(StringIO(content))
    assert result["comment"] == "Check 1234" and result["cleanup"] == "1"
    page.keyboard.press("Escape")
    expect(page.get_by_text("Download CSV", exact=True)).to_be_hidden()
    page.keyboard.press("u")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    page.locator("#comment").fill("Unsaved draft")
    page.locator('[data-action="next"]').click()
    expect(pair).to_have_text("2")
    expect(page.locator("#comment")).to_have_value("")
    page.keyboard.press("ArrowLeft")
    expect(pair).to_have_text("1")
    expect(page.locator("#comment")).to_have_value("Unsaved draft")
    page.locator('[data-action="skip"]').click()
    expect(pair).to_have_text("2")
    page.keyboard.press("d")
    expect(page.locator("tr.exact")).to_have_count(0)
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "example.csv", "mimeType": "text/csv",
        "buffer": b"id_l,id_r\n0001,0002\n0003,0004\n",
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("example.csv")
    expect(page.locator("tbody td").first).to_have_text("0001")
    page.locator('[data-action="cleanup"]').click()
    expect(pair).to_have_text("2")
    page.keyboard.press("u")
    expect(pair).to_have_text("1")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")


    page.locator('[data-action="import"]').click()
    data = pd.DataFrame({"id_l": ["<b>01</b>", "02"], "id_r": ["01", "02"]})
    page.locator('input[type="file"]').set_input_files({
        "name": "example.parquet", "mimeType": "application/octet-stream",
        "buffer": data.to_parquet(index=False),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("example.parquet")
    expect(page.locator("tbody td").first).to_have_text("<b>01</b>")
    page.keyboard.press("2")
    expect(pair).to_have_text("2")
    page.keyboard.press("3")
    expect(page.locator("#percent")).to_have_text("100%")
    expect(page.locator("#status")).to_have_text("Needs review")
    page.keyboard.press("u")
    expect(page.locator("#percent")).to_have_text("50%")
    page.keyboard.press("u")
    expect(page.locator("#percent")).to_have_text("0%")


if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        try:
            smoke(browser.new_page(viewport={"width": 1366, "height": 830}),
                  int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
        finally:
            browser.close()
    print("Browser smoke test passed")
