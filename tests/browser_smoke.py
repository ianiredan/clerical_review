"""Optional end-to-end test against a disposable local Streamlit instance."""
import csv
from io import StringIO
from pathlib import Path
import sys

import pandas as pd
from playwright.sync_api import expect, sync_playwright


def download_one_decision(page):
    page.locator('[data-action="export"]').click()
    with page.expect_download() as event:
        page.get_by_text("Download CSV", exact=True).click()
    content = Path(event.value.path()).read_text(encoding="utf-8-sig")
    result, = csv.DictReader(StringIO(content))
    page.keyboard.press("Escape")
    expect(page.get_by_text("Download CSV", exact=True)).to_be_hidden()
    return result


def smoke(page, port, screenshot):
    page.set_default_timeout(6000)
    page.on("pageerror", lambda error: print("Frontend error", error))
    page.goto(f"http://127.0.0.1:{port}")
    pair = page.locator("#number")
    expect(pair).to_have_text("1", timeout=15000)
    expect(page.locator("tbody tr")).to_have_count(14)
    expect(page.locator("#cluster-links")).to_be_hidden()
    first = page.locator("tbody tr").first
    expect(first).to_have_class("identifier")
    expect(first.locator("th")).to_have_text("Unique ID")
    expect(first.locator("i, mark")).to_have_count(0)
    expect(first.locator("td").first).to_have_css("background-color", "rgb(255, 255, 255)")
    expect(page.locator("tr.different mark").first).to_be_visible()
    expect(page.locator("#score")).to_be_hidden()
    if screenshot:
        page.screenshot(path=screenshot, full_page=True)
    page.set_viewport_size({"width": 1024, "height": 768})
    expect(page.locator('[data-action="match"]')).to_be_in_viewport()
    expect(page.locator("tbody tr").last).to_be_in_viewport()
    page.keyboard.press("g")
    target = page.locator("#destination")
    target.fill("121")
    target.press("Enter")
    expect(target).to_be_visible()
    target.fill("120")
    target.press("Enter")
    expect(pair).to_have_text("120")
    page.keyboard.press("n")
    expect(pair).to_have_text("1")
    page.locator("#jump").click()
    page.locator("#cancel-jump").click()
    expect(pair).to_have_text("1")
    page.locator("#shortcuts").click()
    expect(page.get_by_text("Leave comment box")).to_be_visible()
    page.keyboard.press("2")
    expect(pair).to_have_text("1")
    page.keyboard.press("Escape")
    page.locator("#reveal").click()
    expect(page.locator("#score")).to_be_visible()
    expect(page.locator("#probability")).to_have_text("0.36852")
    expect(page.locator("#weight")).to_have_text("-0.77699")
    page.locator("#reveal").click()
    expect(page.locator("#score")).to_be_hidden()
    page.locator("#reveal").click()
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
    badge = page.locator("#status")
    expect(badge).to_have_text("Match + cleanup")
    expect(badge).to_have_css("background-color", "rgb(210, 244, 231)")
    result = download_one_decision(page)
    assert result["comment"] == "Check 1234" and result["cleanup"] == "1"
    page.keyboard.press("u")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    for shortcut, label, color in [
        ("1", "Match", "rgb(210, 244, 231)"),
        ("2", "Non-match", "rgb(255, 224, 223)"),
        ("3", "Needs review", "rgb(255, 237, 187)"),
        ("4", "Manual cleanup", "rgb(233, 228, 255)"),
    ]:
        page.keyboard.press(shortcut)
        expect(pair).to_have_text("2")
        page.keyboard.press("ArrowLeft")
        expect(badge).to_have_text(label)
        expect(badge).to_have_css("background-color", color)
        page.keyboard.press("u")
        expect(badge).to_have_text("Unreviewed")
        expect(badge).to_have_css("background-color", "rgb(230, 235, 241)")
    page.locator("#comment").fill("Unsaved draft")
    page.locator("#jump").click()
    target.fill("2")
    target.press("Enter")
    expect(pair).to_have_text("2")
    expect(page.locator("#comment")).to_have_value("")
    page.keyboard.press("ArrowLeft")
    expect(pair).to_have_text("1")
    expect(page.locator("#comment")).to_have_value("Unsaved draft")
    page.locator('[data-action="skip"]').click()
    expect(pair).to_have_text("2")
    page.keyboard.press("d")
    expect(page.locator("tr.exact")).to_have_count(0)
    expect(first).to_have_class("identifier")
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "example.csv", "mimeType": "text/csv",
        "buffer": (b"id_l,id_r,register_l,account_r\n"
                   b"0001,0002,0012,0345\n0003,0004,1123,0678\n"),
    })
    selectors = page.locator('[data-testid="stMultiSelect"] input')
    for index, field in enumerate(("register_l", "account_r")):
        selector = selectors.nth(index)
        selector.fill(field)
        page.get_by_role("option", name=field, exact=True).click()
        selector.press("Escape")
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("example.csv")
    expect(page.locator("#reveal")).to_be_disabled()
    expect(page.locator("tbody td").first).to_have_text("0001")
    expect(page.locator("tr.identifier td")).to_have_text(["0001", "0002", "0012", "0345"])
    expect(page.locator("tbody mark, tbody i")).to_have_count(0)
    page.locator("#filter").check()
    expect(page.locator("#nothing")).to_be_visible()
    expect(page.locator("tr.identifier")).to_have_count(2)
    page.keyboard.press("d")
    expect(page.locator("#nothing")).to_be_hidden()
    page.locator('[data-action="cleanup"]').click()
    expect(pair).to_have_text("2")
    result = download_one_decision(page)
    assert result["register_l"] == "0012" and result["account_r"] == "0345"
    assert result["id_l"] == "0001" and result["id_r"] == "0002"
    page.keyboard.press("u")
    expect(pair).to_have_text("1")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")

    page.locator('[data-action="import"]').click()
    data = pd.DataFrame({"id_l": ["<b>01</b>", "02"], "id_r": ["01", "02"],
                         "match_weight": [-2.75, None], "match_probability": [None, 0.0]})
    page.locator('input[type="file"]').set_input_files({
        "name": "example.parquet", "mimeType": "application/octet-stream",
        "buffer": data.to_parquet(index=False),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("example.parquet")
    expect(page.locator("tbody td").first).to_have_text("<b>01</b>")
    page.locator("#reveal").click()
    expect(page.locator("#probability")).to_have_text("Unavailable")
    expect(page.locator("#weight")).to_have_text("-2.75")
    page.keyboard.press("2")
    expect(pair).to_have_text("2")
    expect(page.locator("#score")).to_be_hidden()
    page.locator("#reveal").click()
    expect(page.locator("#probability")).to_have_text("0.0")
    expect(page.locator("#weight")).to_have_text("Unavailable")
    page.keyboard.press("3")
    expect(page.locator("#percent")).to_have_text("100%")
    expect(page.locator("#status")).to_have_text("Needs review")
    page.keyboard.press("u")
    expect(page.locator("#percent")).to_have_text("50%")
    page.keyboard.press("u")
    expect(page.locator("#percent")).to_have_text("0%")

    page.locator('[data-action="import"]').click()
    page.get_by_text("Load cluster demo", exact=True).click()
    expect(page.locator("#filename")).to_have_text("Synthetic clusters.csv")
    expect(page.locator(".cluster-size")).to_have_text("4 records")
    expect(page.get_by_text("Multiple potential matches", exact=True)).to_be_visible()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("size.png")), full_page=True)
    page.locator("#comment").fill("Draft on first")
    page.get_by_text("View cluster C-001", exact=True).click()
    grid = page.locator(".cluster-grid")
    expect(grid.locator("tr[data-record]")).to_have_count(4)
    expect(grid.locator('tr[data-record] td:nth-child(2)')).to_have_text(["0017","0104","0206","0221"])
    expect(grid.locator('tr[data-record="R3"]').get_by_label("Match pair 2")).to_be_visible()
    expect(grid.locator("td.different mark").first).to_be_visible()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("cluster.png")))
    page.keyboard.press("1")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    page.get_by_label("Match pair 2", exact=True).check()
    page.get_by_role("combobox", name="Compare against").click()
    page.get_by_role("option", name="R3 · North · 0206").click()
    expect(grid.locator('thead .record')).to_contain_text("R3 · Reference")
    expect(page.get_by_label("Match pair 2", exact=True)).to_be_checked()
    page.get_by_role("combobox", name="Review pair").click()
    page.get_by_role("option", name="Pair 2 · R1 ↔ R3 · Unreviewed").click()
    page.get_by_text("Open pair", exact=True).click()
    expect(pair).to_have_text("2")
    expect(page.locator("#comment")).to_have_value("")
    page.locator('[data-action="previous"]').click()
    expect(page.locator("#comment")).to_have_value("Draft on first")
    page.locator('[data-action="match"]').click()
    expect(pair).to_have_text("2")
    result = download_one_decision(page)
    assert result["cluster_id"] == "C-001" and result["unique_id_r"] == "0104"
    page.locator('[data-action="undo"]').click()
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "members.csv", "mimeType": "text/csv",
        "buffer": b"cluster_id,id,name\n001,01,Alex\n001,02,Alec\n001,03,Alexis\n",
    })
    expect(page.get_by_text("Cluster members detected.", exact=False)).to_be_visible()
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#total")).to_have_text("2")
    expect(page.locator(".cluster-size")).to_have_text("3 records")
    page.get_by_text("View cluster 001", exact=True).click()
    expect(grid.locator("tr[data-record]")).to_have_count(3)
    page.keyboard.press("Escape")
    expect(grid).to_be_hidden()

    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "pairs.csv", "mimeType": "text/csv",
        "buffer": (b"cluster_id_l,cluster_id_r,id_l,id_r,name_l,name_r\n"
                   b"01,02,A,B,Alex,Sam\n01,01,A,C,Alex,Alec\n02,02,B,D,Sam,Samantha\n"),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#cluster-links button")).to_have_count(2)
    expect(page.locator(".cluster-size")).to_have_text(["2 records", "2 records"])
    page.get_by_text("Cluster 02", exact=True).click()
    expect(grid.locator("tr[data-record] td:nth-child(2)")).to_have_text(["B", "D"])
    page.keyboard.press("Escape")
    expect(grid).to_be_hidden()
    expect(pair).to_have_text("1")
    page.locator('[data-action="next"]').click()
    expect(pair).to_have_text("2")
    expect(page.locator(".cluster-size")).to_have_text("2 records")
    expect(page.locator("#cluster-links button")).to_have_count(0)
    expect(page.get_by_text("Multiple potential matches", exact=True)).to_be_hidden()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("two.png")), full_page=True)

    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "hints.csv", "mimeType": "text/csv",
        "buffer": (Path(__file__).parents[1] / "examples/review-hints.csv").read_bytes(),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("hints.csv")
    expect(page.locator(".field-hint")).to_have_text(
        ["Known nickname", "21 = 21st = Twenty-first", "Known alias"])
    expect(page.locator("tbody tr.different")).to_have_count(3)
    expect(page.locator("tbody mark").first).to_be_visible()
    page.locator("#filter").check()
    expect(page.locator(".field-hint")).to_have_count(3)
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    page.get_by_text("View cluster A", exact=True).click()
    expect(grid.locator("td.different small")).to_have_text(
        ["Known nickname", "21 = 21st = Twenty-first", "Known alias"])
    page.keyboard.press("Escape")
    expect(grid).to_be_hidden()
    page.locator('[data-action="next"]').click()
    expect(pair).to_have_text("2")
    expect(page.locator(".field-hint")).to_have_count(0)

    # Cluster B compares plain digits, a suffixed ordinal and a written name.
    for number in ("3", "4"):
        page.locator('[data-action="next"]').click()
        expect(pair).to_have_text(number)
    expect(page.locator(".field-hint")).to_have_text("1 = 1st = First")
    page.get_by_text("View cluster B", exact=True).click()
    expect(grid.locator("td.different small")).to_have_text(["1 = 1st = First"] * 2)
    page.keyboard.press("Escape")
    expect(grid).to_be_hidden()

    # Overlapping links share a row without merging their decisions. Source
    # markup is literal text, even inside a cell with character highlights.
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "overlap.csv", "mimeType": "text/csv",
        "buffer": (b"cluster_id,id_l,id_r,name_l,name_r,match_weight\n"
                   b"C,A,B,<b>Lee</b>,Li,1\nC,B,C,Li,Lea,3\nC,C,A,Lea,<b>Lee</b>,2\n"),
    })
    page.get_by_text("Open queue", exact=True).click()
    page.get_by_text("View cluster C", exact=True).click()
    expect(grid.locator("thead td").last).to_have_text("<b>Lee</b>")
    expect(grid.locator("td b")).to_have_count(0)
    overlap = grid.locator('tr[data-record="R3"]')
    expect(overlap.get_by_role("checkbox")).to_have_count(2)
    overlap.get_by_label("Match pair 3", exact=True).check()
    page.get_by_text("Show scores", exact=True).click()
    expect(grid.locator("tbody tr").first).to_have_attribute("data-record", "R3")
    expect(overlap.get_by_label("Match pair 2", exact=True)).not_to_be_checked()
    expect(overlap.get_by_label("Match pair 3", exact=True)).to_be_checked()
    page.get_by_role("combobox", name="Compare against").click()
    page.get_by_role("option", name="R3 · C").click()
    expect(grid.locator("thead .record")).to_have_text("R3 · Reference")
    expect(grid.locator('tr[data-record="R1"]').get_by_label("Match pair 3")).to_be_checked()
    expect(grid.get_by_role("checkbox")).to_have_count(3)
    page.keyboard.press("Escape")
    expect(grid).to_be_hidden()

    # More members than the former page size. The last checkbox stays attached
    # to its actual record through scrolling, filtering and a batch save.
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "large.csv", "mimeType": "text/csv",
        "buffer": ("cluster_id,id,first_name,surname,street_name,city\n" + "".join(
            f"L,{i:03},Sam,Example {i},First,Alder Bay\n" for i in range(1,26))).encode(),
    })
    page.get_by_text("Open queue", exact=True).click()
    page.get_by_text("View cluster L", exact=True).click()
    expect(grid.locator("tr[data-record]")).to_have_count(25)
    expect(grid.get_by_role("checkbox")).to_have_count(24)
    last = grid.locator('tr[data-record="R25"]')
    expect(last.locator('td.identifier')).to_have_text("025")
    last.get_by_label("Match pair 24", exact=True).check()
    expect(grid.locator("thead .record")).to_be_in_viewport()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("large.png")))
    planner = page.get_by_role("region", name="Cluster decision")
    planner.get_by_label("Differences only").check()
    expect(grid.get_by_text("First name", exact=True)).to_be_hidden()
    expect(last.locator('td.identifier')).to_be_visible()
    expect(last.get_by_label("Match pair 24", exact=True)).to_be_checked()
    planner.get_by_text("Save 24 decisions", exact=True).click()
    expect(grid).to_be_hidden()
    expect(page.locator("#reviewed")).to_have_text("24 reviewed")
    page.keyboard.press("g")
    target.fill("24")
    page.keyboard.press("Enter")
    expect(pair).to_have_text("24")
    expect(page.locator("#status")).to_have_text("Match")
    page.keyboard.press("u")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")

    # A non-leading winner plus an exceptional second match, saved and undone together.
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "batch.csv", "mimeType": "text/csv",
        "buffer": (b"cluster_id,id_l,id_r,name_l,name_r,match_probability,match_weight\n"
                   b"A,01,02,Lee,Li,0.31,-1.1\nA,01,03,Lee,Lee,0.99,6.6\n"
                   b"A,01,04,Lee,Lea,0.88,2.8\nB,08,09,Sam,Samm,0.75,1.6\n"),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("batch.csv")
    page.reload()
    expect(page.locator("#filename")).to_have_text("batch.csv")
    expect(page.locator(".cluster-size")).to_have_text("4 records")
    page.locator("#comment").fill("Note for this pair")
    page.locator("#also").check()
    page.get_by_text("View cluster A", exact=True).click()
    planner = page.get_by_role("region", name="Cluster decision")
    expect(planner.locator("#save")).to_be_disabled()
    expect(planner.locator(".score").filter(has_text="0.99")).to_be_hidden()
    planner.get_by_text("Show scores", exact=True).click()
    expect(planner.locator("tbody tr").first).to_contain_text("Pair 2")
    expect(planner.locator("tbody tr").first).to_contain_text("6.6")
    planner.get_by_text("Select highest", exact=True).click()
    expect(planner.get_by_label("Match pair 2")).to_be_checked()
    planner.get_by_label("Match pair 3").check()
    expect(planner.locator("#summary")).to_have_text("2 matches · 1 non-match")
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("batch.png")))
    planner.get_by_text("Save 3 decisions", exact=True).click()
    expect(grid).to_be_hidden()
    expect(pair).to_have_text("4")
    expect(page.locator("#reviewed")).to_have_text("3 reviewed")
    expect(page.locator('[data-action="undo"]')).to_have_text("Undo 3")
    page.locator('[data-action="previous"]').click()
    expect(page.locator("#status")).to_have_text("Match")
    page.locator('[data-action="previous"]').click()
    expect(pair).to_have_text("2")
    expect(page.locator("#status")).to_have_text("Match")
    page.locator('[data-action="previous"]').click()
    expect(page.locator("#status")).to_have_text("Non-match + cleanup")
    expect(page.locator("#comment")).to_have_value("Note for this pair")
    page.keyboard.press("u")
    expect(page.locator("#reviewed")).to_have_text("0 reviewed")
    page.get_by_text("View cluster A", exact=True).click()
    planner.get_by_label("No matches among available pairs").check()
    expect(planner.locator("#summary")).to_have_text("0 matches · 3 non-matches")
    planner.get_by_text("Save 3 decisions", exact=True).click()
    expect(pair).to_have_text("4")

    # Filter by two Splink descriptions, retaining original positions and locks.
    expect(page.locator('[data-action="filters"]')).to_be_hidden()
    page.locator('[data-action="import"]').click()
    page.locator('input[type="file"]').set_input_files({
        "name": "comparisons.csv", "mimeType": "text/csv",
        "buffer": (Path(__file__).parents[1] / "examples/comparison-filters.csv").read_bytes(),
    })
    page.get_by_text("Open queue", exact=True).click()
    expect(page.locator("#filename")).to_have_text("comparisons.csv")
    page.locator('#comment').fill("Draft on unfiltered pair")
    page.get_by_role("button", name="Filter pairs", exact=True).click()

    def select_level(field, option, order):
        page.get_by_role("combobox", name=field, exact=True).click()
        expect(page.get_by_role("option")).to_have_text(["Select all", *order])
        page.get_by_role("option", name=option, exact=True).click()
        page.get_by_text("Choose one or more Splink labels", exact=False).click()

    select_level("Full name", "2 = Exact name", ["1 = Similar name", "2 = Exact name"])
    expect(page.get_by_text("3 of 5 pairs in this selection")).to_be_visible()
    select_level("Address", "2 = Exact address", ["0 = Different address", "2 = Exact address"])
    expect(page.get_by_text("2 of 5 pairs in this selection")).to_be_visible()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("filters.png")))
    page.get_by_role("button", name="Apply filters").click()
    expect(pair).to_have_text("2")
    expect(page.locator("#total")).to_have_text("5")
    expect(page.locator("#scope-size")).to_have_text("2 pairs")
    expect(page.locator("#remaining")).to_have_text("2 remaining")
    expect(page.locator("#criteria")).to_contain_text("2 = Exact name")
    expect(page.locator("#criteria")).to_contain_text("2 = Exact address")
    expect(page.locator('[data-action="previous"]')).to_be_disabled()
    if screenshot:
        page.screenshot(path=str(Path(screenshot).with_name("filtered.png")))
    page.reload()
    expect(pair).to_have_text("2")
    page.get_by_text("View cluster A", exact=True).click()
    expect(grid.get_by_role("checkbox")).to_have_count(1)
    expect(grid.get_by_text("Outside filters", exact=True)).to_have_count(2)
    grid.get_by_label("Match pair 2", exact=True).check()
    planner.get_by_text("Save 1 decision", exact=True).click()
    expect(pair).to_have_text("4")
    expect(page.locator("#remaining")).to_have_text("1 remaining")
    expect(page.locator('[data-action="next"]')).to_be_disabled()
    page.keyboard.press("ArrowLeft")
    expect(pair).to_have_text("2")
    page.keyboard.press("n")
    expect(pair).to_have_text("4")
    page.get_by_role("button", name="Clear filters", exact=True).click()
    expect(page.locator("#selection")).to_be_hidden()
    expect(page.locator("#remaining")).to_have_text("4 remaining")
    page.keyboard.press("g")
    target.fill("1")
    target.press("Enter")
    expect(pair).to_have_text("1")
    expect(page.locator("#comment")).to_have_value("Draft on unfiltered pair")



if __name__ == "__main__":
    with sync_playwright() as engine:
        browser = engine.chromium.launch()
        try:
            smoke(browser.new_page(viewport={"width": 1366, "height": 830}),
                  int(sys.argv[1]), sys.argv[2] if len(sys.argv) > 2 else None)
        finally:
            browser.close()
    print("Browser smoke test passed")
