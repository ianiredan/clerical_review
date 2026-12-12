from io import BytesIO
from pathlib import Path

import pytest

from review.aliases import load_aliases
from review.fields import display_fields, load_profile
from review.ingest import load_queue


def profile(tmp_path, contents):
    config = tmp_path / "fields.toml"
    config.write_text(contents, encoding="utf-8")
    return load_profile(config)


def test_separate_files_are_field_specific_and_preserve_raw_differences(tmp_path):
    (tmp_path / "names.csv").write_text("canonical,alias\nGabriel,Gabe\n")
    (tmp_path / "cities.csv").write_text("canonical,alias\nAlder Bay,Alderbay\n")
    settings = profile(tmp_path, """
        [fields.first_name]
        alias_file = "names.csv"
        [fields.city]
        alias_file = "cities.csv"
    """)
    assert not settings.warnings
    raw = (b"first_name_l,first_name_r,city_l,city_r\n"
           b"Gabriel,GABE,Alderbay,Alder Bay\n"
           b"Alderbay,Alder Bay,Gabriel,GABE\n")
    queue = load_queue("data.csv", raw)
    first, city = display_fields(queue, queue.row(0), settings)
    for row in (first, city):
        assert row["hint"] == "Possible alias"
        assert row["status"] == "different" and row["edits"]
    assert (first["left"], first["right"]) == ("Gabriel", "GABE")
    assert all("hint" not in row for row in display_fields(queue, queue.row(1), settings))


def test_index_keeps_overlapping_groups_separate(tmp_path):
    file = tmp_path / "known names.csv"
    file.write_text("canonical,alias\nRobert,Bob\nRobert,Rob\nRobert,Bob\n"
                    "Robert,Bobby\nRoberta,Bobby\nRoberta,Berta\n", encoding="utf-8-sig")
    for link in (str(file), file.as_uri()):
        index = load_aliases(link, tmp_path)
        assert index.matches("ROB", "Bob")
        assert index.matches("bobby", "Robert")
        assert index.matches("bobby", "Roberta")
        assert not index.matches("Bob", "Berta")
        assert not index.matches("Robert", "Roberta")
        assert not index.matches("BOB", "Bob")
        assert not index.matches("Bob ", "Rob")


def test_shared_https_link_fetched_once_per_profile(monkeypatch, tmp_path):
    calls = []

    def fetch(link, timeout):
        calls.append((link, timeout))
        return BytesIO('alias,canonical\n"Harbour, North",Nordhavn\nKøbenhavn,Copenhagen\n'.encode())

    monkeypatch.setattr("review.aliases.urlopen", fetch)
    url = "https://example.invalid/aliases.csv"
    settings = profile(tmp_path, f"""
        [fields.city]
        alias_file = "{url}"
        [fields.municipality]
        alias_file = "{url}"
    """)
    assert calls == [(url, 10)]
    assert settings.rules["city"][0]("København", "COPENHAGEN")
    assert settings.rules["municipality"][0]("Nordhavn", "Harbour, North")


@pytest.mark.parametrize("text", [None, "", "canonical,alias\n", "other,alias\na,b",
                                  "canonical,alias\nA,B\nX,\n", "canonical,alias\na,b,c"])
def test_bad_csv_is_skipped_without_dropping_other_rules(tmp_path, text):
    if text is not None:
        (tmp_path / "bad.csv").write_text(text)
    settings = profile(tmp_path, """
        order = ["city", "dob"]
        [fields.city]
        label = "Town"
        alias_file = "bad.csv"
        [fields.dob]
        date_format = "%Y-%m-%d"
    """)
    assert len(settings.warnings) == 1 and "city" in settings.warnings[0]
    assert settings.order == ("city", "dob") and settings.label("city") == "Town"
    assert not settings.rules["city"]
    assert settings.rules["dob"][0]("2000-03-04", "2000-04-03")


def test_https_error_does_not_expose_link(monkeypatch, tmp_path):
    def fail(link, timeout):
        raise OSError(link)

    monkeypatch.setattr("review.aliases.urlopen", fail)
    settings = profile(tmp_path, '[fields.name]\nalias_file = "https://example.invalid/?key=hidden"')
    assert settings.warnings and "hidden" not in settings.warnings[0]


def test_example_files():
    directory = Path(__file__).resolve().parents[1] / "aliases"
    assert load_aliases("names.example.csv", directory).matches("Gabriel", "Gabe")
    assert load_aliases("cities.example.csv", directory).matches("West Haven", "Westhaven")


def test_inline_and_file_groups_combine_without_duplicate_hints(tmp_path):
    (tmp_path / "names.csv").write_text("canonical,alias\nGabriel,Gabe\nJune,Junie\n")
    settings = profile(tmp_path, """
        [fields.name]
        aliases = [["Gabriel", "Gabe"], ["Robert", "Rob"]]
        alias_file = "names.csv"
    """)
    raw = b"name_l,name_r\nGabriel,Gabe\nRobert,Rob\nJune,Junie\n"
    queue = load_queue("pairs.csv", raw)
    for position in range(len(queue)):
        row, = display_fields(queue, queue.row(position), settings)
        assert row["hint"] == "Possible name variant"
