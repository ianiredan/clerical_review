from datetime import date
from decimal import Decimal

import pandas as pd
import pytest

from review.comparison import compare, source_text
from review.demo import demo_csv
from review.ingest import ImportProblem, load_queue


def test_demo_is_stable_and_exercises_all_states():
    raw = demo_csv()
    assert raw == demo_csv()
    queue = load_queue("demo.csv", raw)
    assert len(queue) == 120 and len(queue.fields) == 14
    row = queue.row(0)
    assert {compare(f, row[f + "_l"], row[f + "_r"]).status for f in queue.fields} == {
        "exact", "different", "empty", "missing"
    }


def test_csv_keeps_original_text_and_pairs_in_first_seen_order():
    raw = ('\ufeffz_r,meta,x_l,z_l,x_r,orphan_l\n'
           '"one, two",2,001,NA," A \nB ",foo\n'
           'NULL,3,,None, ,x\n').encode()
    q = load_queue("data.CSV", raw)
    assert q.fields == ("z", "x")
    assert q.row(0)["x_r"] == " A \nB "
    assert q.row(0)["z_r"] == "one, two"
    assert q.row(0)["x_l"] == "001"
    assert q.row(0)["z_l"] == "NA"
    assert q.row(1)["z_r"] == "NULL"
    assert q.row(1)["x_l"] == ""
    assert q.row(1)["x_r"] == " "


def test_parquet_preserves_nulls_and_scalar_types():
    df = pd.DataFrame({
        "id_l": pd.array([2**60 + 1, None], dtype="Int64"), "id_r": ["001", ""],
        "date_l": [date(1981, 2, 3), None], "date_r": [None, None],
        "amt_l": [Decimal("1.2300"), None], "amt_r": [None, Decimal("0.1200")],
    })
    queue = load_queue("demo.parquet", df.to_parquet(index=False))
    row = queue.row(0)
    assert queue.fields == ("id", "date", "amt")
    assert source_text(row["id_l"]) == str(2**60 + 1)
    assert row["id_r"] == "001"
    assert source_text(row["date_l"]) == "1981-02-03"
    assert source_text(row["amt_l"]) == "1.2300"
    assert source_text(queue.row(1)["id_l"]) is None


@pytest.mark.parametrize("name, raw", [
    ("bad.txt", b"a_l,a_r\n1,2"), ("bad.csv", b""),
    ("empty.csv", b"a_l,a_r\n"), ("bad.csv", b"a_l,b_r\n1,2"),
    ("bad.csv", b"a_l,a_r\n1"), ("bad.csv", b"a_l,a_r\n1,2,3"),
    ("bad.csv", b"a_l,a_r,a_l\n1,2,3"), ("bad.csv", b"a_l,a_r\n\xff,2"),
    ("bad.parquet", b"not parquet"),
])
def test_bad_file(name, raw):
    with pytest.raises(ImportProblem):
        load_queue(name, raw)


@pytest.mark.parametrize("a,b,status", [
    ("001", "1", "different"), ("a", "A", "different"), ("A", "A ", "different"),
    ("", pd.NA, "empty"), (None, None, "empty"), (None, 0, "missing"),
    ("NA", None, "missing"), (0, "0", "exact"), (" ", " ", "exact"),
])
def test_comparison(a, b, status):
    assert compare("field", a, b).status == status


def test_character_ranges_are_original_code_points():
    result = compare("surname", "🦉Renée", "🦉Renee!")
    assert result.edits == [(4, 5, 4, 5), (6, 6, 6, 7)]
    assert result.left == "🦉Renée" and result.right == "🦉Renee!"
    assert compare("name", "Clare", "Care").edits == [(1, 2, 1, 1)]


def test_numeric_only_parquet_does_not_cast_identifiers_to_probability_type():
    df = pd.DataFrame({"id_l": [2**60 + 1], "id_r": [1], "match_probability": [0.93]})
    queue = load_queue("demo.parquet", df.to_parquet(index=False))
    assert queue.row(0) == {"id_l": 2**60 + 1, "id_r": 1, "match_probability": 0.93}
    assert source_text(queue.row(0)["id_r"]) == "1"


def test_parquet_quoted_names_and_projection():
    data = {'a."b_l': ["x"], 'a."b_r': ["y"], 'weight': [1.2], 'unpaired_l': [2.3]}
    q = load_queue("i.parquet", pd.DataFrame(data).to_parquet(index=False))
    assert q.row(0) == {'a."b_l': "x", 'a."b_r': "y"}


def test_parquet_keeps_zoned_timestamps():
    stamp = pd.Timestamp("2019-06-20T18:10:12.123456789", tz="Europe/Paris")
    df = pd.DataFrame({"time_l": [stamp], "time_r": [None]})
    record = load_queue("time.parquet", df.to_parquet(index=False)).row(0)
    assert source_text(record["time_l"]) == str(stamp)


def test_reject_invalid_identifier_columns():
    raw = b"id_l,id_r,match_probability\n1,2,0.9\n"
    for name in ("absent_r", "match_probability", "comment"):
        with pytest.raises(ImportProblem, match="identifier"):
            load_queue("test.csv", raw, (name,))
