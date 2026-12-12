import pytest

from review.fields import DEFAULT, display_fields, load_profile
from review.ingest import load_queue

DATA = (b"source_dataset_l,source_dataset_r,id_l,id_r,town_l,town_r,"
        b"given_l,given_r,dob_l,dob_r,code_l,code_r\n"
        b"A,B,001,002,East,East,Gabriel,GABE,1992-03-12,1992-12-03,ABC,ABD\n")
PROFILE = """
order = ["absent", "dob", "given", "id", "source_dataset"]
[fields.id]
label = "Record key"
aliases = [["001", "002"]]
[fields.given]
label = "First name"
aliases = [["Gabriel", "Gabe"]]
[fields.dob]
date_format = "%Y-%m-%d"
"""


def profile_from(tmp_path, config):
    path = tmp_path / "fields.toml"
    path.write_text(config, encoding="utf-8")
    return load_profile(path)


def test_default_no_hints_and_input_order(tmp_path):
    assert load_profile(tmp_path / "absent.toml") == DEFAULT
    assert profile_from(tmp_path, "# no configuration") == DEFAULT
    queue = load_queue("data.csv", DATA)
    rows = list(display_fields(queue, queue.row(0)))
    assert [r["label"] for r in rows] == ["ID", "Town", "Given", "Date of birth", "Code"]
    assert all("hint" not in row for row in rows)


def test_profile_keeps_keys_first_and_remaining_fields_in_input_order(tmp_path):
    profile = profile_from(tmp_path, PROFILE)
    queue = load_queue("data.csv", DATA)
    record = queue.row(0)
    rows = list(display_fields(queue, record, profile))
    assert [r["label"] for r in rows] == ["Record key", "Date of birth", "First name", "Town", "Code"]
    key, date, name = rows[:3]
    assert key["status"] == "identifier" and not key["edits"] and "hint" not in key
    assert date["hint"] == "Possible day/month swap"
    assert name["hint"] == "Possible name variant"
    assert (name["left"], name["right"]) == ("Gabriel", "GABE")
    assert all(row["status"] == "different" and row["edits"] for row in (date, name))
    assert queue.row(0) == record


@pytest.mark.parametrize("a,b,expected", [
    ("11/03/2000", "03/11/2000", True),
    ("11/03/2000", "03/11/2001", False),
    ("31/02/2000", "02/31/2000", False),
    ("bad date", "03/11/2000", False),
    ("", "11/03/2000", False),
    ("11/03/2000", "11/03/2000", False),
])
def test_date_hints_only_on_valid_same_year_swaps(tmp_path, a, b, expected):
    profile = profile_from(tmp_path, '[fields.born]\ndate_format = "%d/%m/%Y"')
    queue = load_queue("dates.csv", f"born_l,born_r\n{a},{b}\n".encode())
    row, = display_fields(queue, queue.row(0), profile)
    assert ("hint" in row) is expected


@pytest.mark.parametrize("a,b", [
    ("Gabriel", "Gabriel"), ("GABE", "Gabe"), ("Gabriel", "Gabe "),
    ("Gabriel", "Gabi"), ("", "Gabe"),
])
def test_alias_groups_do_not_guess_or_normalize_sources(tmp_path, a, b):
    profile = profile_from(tmp_path, PROFILE)
    queue = load_queue("names.csv", f"given_l,given_r\n{a},{b}\n".encode())
    row, = display_fields(queue, queue.row(0), profile)
    assert "hint" not in row


@pytest.mark.parametrize("config", [
    'order = ["surname", "surname"]', 'order = "surname"', 'unknown = []',
    '[fields.dob]\ndate_format = "guess"', '[fields.given]\naliases = ["Gabriel"]',
    '[fields.given]\naliases = [["Gabe", "GABE"]]', '[fields.given]\nlabel = 1',
    '[fields.given]\nmisspelled = "name"', '[broken',
])
def test_invalid_configuration_is_reported(tmp_path, config):
    with pytest.raises(ValueError):
        profile_from(tmp_path, config)
