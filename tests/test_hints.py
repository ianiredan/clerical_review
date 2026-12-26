from pathlib import Path
from shutil import copyfile

import pytest

from review.fields import Field, compare_field, display_fields, load_profile
from review.ingest import load_queue
from review.ordinals import ordinal_hint
from review.rules import compile_rules, hint_text, nickname_hint


@pytest.fixture(scope="module")
def profile(tmp_path_factory):
    """Exercise the project settings without reading anyone's private nickname list."""
    root = Path(__file__).parents[1]
    workspace = tmp_path_factory.mktemp("profile")
    copyfile(root / "fields.toml", workspace / "fields.toml")
    (workspace / "aliases").mkdir()
    for example in (root / "aliases").glob("*.example.csv"):
        copyfile(example, workspace / "aliases" / example.name)
    # Supply synthetic names for the optional, locally maintained lookup too.
    copyfile(workspace / "aliases/names.example.csv", workspace / "aliases/standard_name_lookup.csv")
    local = workspace / "local" / "aliases"
    local.mkdir(parents=True)
    (local / "extra-nicknames.csv").write_text("canonical,alias\nAlexandra,Lexa\n")
    configured = load_profile(workspace / "fields.toml")
    assert not configured.warnings
    return configured


@pytest.mark.parametrize("left,right,expected", [
    ("First", "1ST", "1 = 1st = First"),
    ("Third", "3rd", "3 = 3rd = Third"),
    ("East Fifth Ave", "EAST 5 AVE", "5 = 5th = Fifth"),
    ("twelfth", "12TH", "12 = 12th = Twelfth"),
    ("TWENTIETH", "20th", "20 = 20th = Twentieth"),
    ("West Twenty-First", "West 21st", "21 = 21st = Twenty-first"),
    ("Thirty second", "32ND", "32 = 32nd = Thirty-second"),
    ("Fiftieth", "50th", "50 = 50th = Fiftieth"),
    ("Ninety-Ninth St", "99th St", "99 = 99th = Ninety-ninth"),
    ("One Hundredth", "100th", "100 = 100th = One hundredth"),
    ("One hundred and eleventh", "111th", "111 = 111th = One hundred and eleventh"),
    ("Two Hundred Twenty-Third", "223rd", "223 = 223rd = Two hundred and twenty-third"),
    ("9", "9th", "9 = 9th = Ninth"),
    ("999", "999th", "999 = 999th = Nine hundred and ninety-ninth"),
    ("123 First St", "123 1 St", "1 = 1st = First"),
    ("First & Second", "1 & 2nd", "1 = 1st = First · 2 = 2nd = Second"),
])
def test_equivalent_ordinal_in_either_direction(left, right, expected):
    """Show a stable explanation for each changed street number."""
    assert ordinal_hint(left, right) == ordinal_hint(right, left) == expected


@pytest.mark.parametrize("name", ["street_name", "std_street_name"])
@pytest.mark.parametrize("a,b", [("1", "First"), ("1st", "First"), ("1", "1st")])
def test_street_forms_are_advisory(profile, name, a, b):
    """Verify every pairing in the supplied profile without rewriting either cell."""
    field = Field("Street", name + "_l", name + "_r", name)
    for left, right in ((a, b), (b, a)):
        row = compare_field(field, left, right, profile)
        assert row["hint"] == "1 = 1st = First"
        assert (row["left"], row["right"]) == (left, right)
        assert row["status"] == "different" and row["edits"]


@pytest.mark.parametrize("a,b", [
    ("0th", "0"), ("1000", "1000th"), ("1", "1st 2"), ("1", "1A"),
    ("Third", "4th"), ("Third", "3th"), ("11st", "Eleventh"), ("112nd", "112"),
    ("Firstwood", "1stwood"), ("West Third", "East 3rd"),
    ("Twenty-first", "22nd"), ("Third Avenue", "3rd Street"),
    ("First", "FIRST"), ("11th", "11TH"), ("12", "13"), ("Main", "MAIN"),
])
def test_ordinal_requires_same_number_and_other_text(a, b):
    assert ordinal_hint(a, b) is None


@pytest.mark.parametrize("name,variant", [
    ("Robert", "BOB"), ("William", "Bill"), ("Catherine", "Cathy"), ("Gabriel", "Gabe"),
])
def test_possible_nickname_is_symmetric_and_takes_priority_over_alias(profile, name, variant):
    for field_name in ("first_name", "middle_name"):
        checks = profile.rules[field_name]
        assert hint_text(checks, name, variant) == "Possible nickname"
        assert hint_text(checks, variant, name) == "Possible nickname"


def test_nicknames_do_not_infer_relationships_or_strip_sources():
    assert nickname_hint("William", "Robert") is None  # Both have Bill in the dictionary.
    assert nickname_hint("Robert", "Bob ") is None
    assert nickname_hint("Bob", "BOB") is None


def test_active_profile_hints_are_field_specific_and_advisory(profile):
    raw = (b"id_l,id_r,first_name_l,first_name_r,city_l,city_r,std_street_name_l,"
           b"std_street_name_r,street_type_l,street_type_r,surname_l,surname_r\n"
           b"001,002,Catherine,Katherine,Vancouver,Van,Third,3rd,Avenue,Ave,Robert,Bob\n")
    queue = load_queue("example.csv", raw)
    record = queue.row(0)
    fields = {f["label"]: f for f in display_fields(queue, record, profile)}
    assert "Possible alias" in fields["First name"]["hint"].split(" · ")
    assert fields["City"]["hint"] == "Possible alias"
    assert fields["Street type"]["hint"] == "Equivalent abbreviation"
    assert fields["Std street name"]["hint"] == "3 = 3rd = Third"
    assert "hint" not in fields["Surname"]
    assert all(f["status"] == "different" and f["edits"] for f in fields.values() if "hint" in f)
    assert queue.row(0) == record


def test_additional_nickname_file_respects_direct_links_only(tmp_path):
    (tmp_path / "names.csv").write_text("canonical,alias\nLongname,Short\nLongname,Tiny\n")
    path = tmp_path / "fields.toml"
    path.write_text('[fields.given]\nnickname_file = "names.csv"')
    check, = load_profile(path).rules["given"]
    assert check("SHORT", "Longname") == "Possible nickname"
    assert check("Tiny", "Short") is None


def test_identifiers_missing_and_equal_values_bypass_rules(profile):
    key = Field("ID", "id_l", "id_r")
    assert "hint" not in compare_field(key, "Third", "3rd", profile)
    street = Field("Street", "street_l", "street_r", "street_name")
    for value in ("", None, "Third"):
        assert "hint" not in compare_field(street, "Third", value, profile)


@pytest.mark.parametrize("key,a,b,hint", [
    ("detect_initials", "J.", "Jane", "Matching initial"),
    ("detect_initials", "Jane", "K", ""),
    ("detect_phonetic_similarity", "Smith", "Smyth", "Possible phonetic similarity"),
    ("detect_spelling_variants", "McDonald", "MacDonald", "Possible spelling variant"),
    ("ignore_spacing", "V8X 2A3", "V8X2A3", "Formatting difference only"),
    ("ignore_punctuation", "O'Neill", "ONeill", "Formatting difference only"),
    ("detect_digit_transposition", "123456789", "123465789", "Adjacent digit transposition"),
    ("detect_digit_transposition", "123456789", "123465780", ""),
    ("detect_digit_transposition", "ABC", "ACB", ""),
])
def test_optional_rules_and_disable_switch(key, a, b, hint):
    assert hint_text(compile_rules({key: True}), a, b) == hint
    assert not compile_rules({key: False})


def test_date_checks_respect_format_and_require_valid_dates():
    rules = compile_rules({"date_format": "%Y-%m-%d", "detect_year_difference": True,
                           "detect_digit_transposition": True})
    assert hint_text(rules, "1965-03-07", "1956-03-07") == "Possible year digit transposition"
    assert hint_text(rules, "1965-03-07", "1966-03-07") == "One-year difference"
    assert hint_text(rules, "1965-03-07", "1965-07-03") == "Possible day/month swap"
    assert hint_text(rules, "1965-03-07", "1956-03-08") == ""
    assert hint_text(rules, "1965-02-30", "1956-02-30") == ""


@pytest.mark.parametrize("config", [
    {"normalize_ordinals": "yes"}, {"detect_nicknames": 1},
    {"detect_year_difference": True}, {"detect_digit_transposition": "false"},
])
def test_invalid_switches_rejected(config):
    with pytest.raises(ValueError):
        compile_rules(config)
