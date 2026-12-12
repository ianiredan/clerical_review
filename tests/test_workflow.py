import csv
from io import StringIO
import sqlite3

import pandas as pd
import pytest

from review.demo import demo_csv
from review.ingest import inspect_file, load_queue
from review.store import Decision, SQLiteStore
from review.ui import view
from review.workflow import Review


@pytest.fixture
def review(tmp_path):
    return Review(load_queue("pairs.csv", demo_csv(3)), SQLiteStore(tmp_path / "reviews.db"))


def exported(review):
    return list(csv.DictReader(StringIO(review.export_csv().decode("utf-8-sig"))))


def test_skip_wrap_and_completion(review):
    review.act("previous")
    assert review.position == 0
    review.act("skip")
    assert review.position == 1 and not review.reviewed
    review.act("match")
    assert review.position == 2
    review.act("next")
    assert review.position == 2
    review.act("non_match")
    assert review.position == 0 and review.reviewed == {1, 2}
    review.act("needs_review")
    assert review.position == 0
    assert len(review.reviewed) == 3
    assert [r["determination"] for r in exported(review)] == ["needs_review", "match", "non_match"]


def test_cleanup_and_match_are_independent(review):
    review.act("cleanup", "Missing ID")
    assert review.position == 1
    review.act("previous")
    assert review.decision == Decision(None, True, "Missing ID")
    assert exported(review)[0]["determination"] == ""
    review.act("match", "Fix case", cleanup=True)
    review.act("previous")
    assert review.decision == Decision("match", True, "Fix case")
    review.act("non_match", "Corrected", cleanup=False)
    review.act("previous")
    assert review.decision == Decision("non_match", False, "Corrected")
    review.act("cleanup", "Check again")
    review.act("previous")
    assert review.decision == Decision("non_match", True, "Check again")
    assert len(exported(review)) == len(review.reviewed) == 1


def test_undo_revisions_across_restarts(review):
    review.act("match", "Original")
    review.act("previous")
    review.act("needs_review", "Changed", True)
    review.act("skip")
    new = Review(load_queue("renamed.csv", demo_csv(3)), SQLiteStore(review.store.path))
    assert new.position == 1 and new.reviewed == {0}
    new.act("undo")
    assert new.position == 0 and new.decision == Decision("match", False, "Original")
    assert new.reviewed == {0}
    new.act("undo")
    assert not new.reviewed and new.decision is None and not exported(new)
    new.act("undo")
    assert new.position == 0


def test_changed_file_and_duplicate_pairs_are_distinct(review):
    review.act("match")
    raw = b"unique_id_l,unique_id_r\n001,002\n001,002\n"
    other = Review(load_queue("pairs.csv", raw), review.store)
    assert not other.reviewed
    other.act("match", 'A, "quoted"\ncomment ✓')
    other.act("cleanup")
    rows = exported(other)
    assert [r["pair_number"] for r in rows] == ["1", "2"]
    assert rows[0]["unique_id_l"] == "001"
    assert rows[0]["comment"] == 'A, "quoted"\ncomment ✓'
    assert rows[1]["cleanup"] == "1" and rows[1]["determination"] == ""
    assert rows[1]["dataset_sha256"] == other.queue.key
    assert "match_probability" not in rows[0]
    other.act("undo")
    assert len(exported(review)) == 1


def test_single_pair_and_invalid_revision(review):
    single = Review(load_queue("single.csv", b"a_l,a_r\n1,2"), review.store)
    single.act("skip")
    single.act("match")
    assert single.position == 0 and len(exported(single)) == 1
    with pytest.raises(sqlite3.IntegrityError):
        single.store.save(single.queue.key, 0, Decision(None, False, "bad"))
    assert single.decision == Decision("match", False, "")
    single.act("undo")
    assert not single.reviewed


def test_source_dataset_names_define_record_headers(review):
    raw = (b"source_dataset_l,source_dataset_r,unique_id_l,unique_id_r\n"
           b"North Registry,Central Registry,001,002\n")
    sourced = Review(load_queue("sourced.csv", raw), review.store)

    model = view(sourced, {})

    assert model["record_a"] == "North Registry"
    assert model["record_b"] == "Central Registry"
    assert [field["label"] for field in model["fields"]] == ["Unique ID"]


def test_write_failure_does_not_move_or_mark_pair(review, monkeypatch):
    def fail(*args):
        raise sqlite3.OperationalError("Test failure")

    monkeypatch.setattr(review.store, "save", fail)
    with pytest.raises(sqlite3.OperationalError):
        review.act("non_match")
    assert review.position == 0 and not review.reviewed


def test_jump_next_unreviewed_wrap_and_undo(review):
    review.act("go_to", pair_number=2)
    assert review.position == 1 and not review.reviewed
    review.act("match", "pair two")
    review.act("go_to", pair_number=1)
    review.act("skip")
    assert review.position == 2
    review.act("skip")
    assert review.position == 0
    review.act("go_to", pair_number=2)
    assert review.decision.comment == "pair two"
    review.act("go_to", pair_number=3)
    review.act("undo")
    assert review.position == 1 and not review.reviewed


@pytest.mark.parametrize("number", [0, -1, 4, 1.5, True, None, "2"])
def test_out_of_range_jump_does_not_move_or_save(review, number):
    review.act("next")
    review.act("go_to", pair_number=number)
    assert review.position == 1 and not review.reviewed
    assert "1 to 3" in review.notice


@pytest.mark.parametrize("format", ["csv", "parquet"])
def test_select_independent_and_composite_identifiers(review, format):
    df = pd.DataFrame({
        "source_dataset_l": ["A", "A"], "source_dataset_r": ["B", "B"],
        "id_l": ["1", "2"], "id_r": ["3", "4"],
        "local_key_l": ["010", "020"], "region_l": ["XX", "YY"],
        "external_id_r": [2**60, 2**60 + 1], "unused_r": ["a", "b"],
    })
    name = f"source.{format}"
    raw = df.to_csv(index=False).encode() if format == "csv" else df.to_parquet(index=False)
    schema = inspect_file(name, raw)
    assert schema.options("l") == ("id_l", "local_key_l", "region_l")
    assert schema.options("r") == ("id_r", "external_id_r", "unused_r")
    ids = ("local_key_l", "region_l", "external_id_r")
    custom = Review(load_queue(name, raw, ids), review.store)
    custom.act("go_to", pair_number=2)
    custom.act("non_match")
    row, = exported(custom)
    assert row["pair_number"] == "2"
    assert (row["source_dataset_l"], row["source_dataset_r"]) == ("A", "B")
    assert [row[col] for col in ids] == ["020", "YY", str(2**60 + 1)]
    assert not {"id_l", "id_r", "unused_r"}.intersection(row)
    # Different export choices must not orphan decisions for the same file.
    default = Review(load_queue(name, raw), review.store)
    assert exported(default)[0]["id_l"] == "2"
    assert "local_key_l" not in exported(default)[0]
    no_ids = Review(load_queue(name, raw, ()), review.store)
    assert "id_l" not in exported(no_ids)[0]


@pytest.mark.parametrize("scores,values,expected", [
    ("match_probability,match_weight", "0.5000,0", ("0.5000", "0")),
    ("match_probability", "0.01", ("0.01", None)),
    ("match_weight", "-12.030", (None, "-12.030")),
    ("match_probability,match_weight", ",", (None, None)),
])
def test_optional_scores_do_not_enter_comparisons_or_export(review, scores, values, expected):
    raw = f"id_l,id_r,{scores}\n001,002,{values}\n".encode()
    imported = Review(load_queue("scores.csv", raw), review.store)
    model = view(imported, {})
    assert (model["probability"], model["weight"]) == expected
    assert [field["label"] for field in model["fields"]] == ["ID"]
    imported.act("match")
    assert not {"match_probability", "match_weight"}.intersection(exported(imported)[0])


@pytest.mark.parametrize("right", ["0001", "0002", ""])
def test_selected_identifier_moves_to_top_without_comparison(review, right):
    raw = f"name_l,name_r,code_l,code_r\nAna,Anna,0001,{right}\n".encode()
    queue = load_queue("keys.csv", raw, ("code_l", "code_r"))
    key, name = view(Review(queue, review.store), {})["fields"]
    assert key == {"label": "Code", "status": "identifier", "left": "0001",
                   "right": right or None, "edits": []}
    assert name["label"] == "Name" and name["status"] == "different" and name["edits"]


def test_keys_only_when_selected_and_source_metadata_stays_in_header(review):
    raw = (b"source_dataset_l,source_dataset_r,a_l,a_r,id_l,id_r\n"
           b"North,South,1,1,001,002\n")
    for keys, expected in [((), ["exact", "different"]), (("id_l",), ["identifier", "exact"])]:
        queue = load_queue("keys.csv", raw, keys)
        model = view(Review(queue, review.store), {})
        assert [field["status"] for field in model["fields"]] == expected
        assert model["record_a"] == "North" and model["record_b"] == "South"
        assert next(f for f in model["fields"] if f["label"] == "ID")["right"] == "002"


def test_unpaired_key_components_precede_comparison_fields(review):
    raw = b"name_l,name_r,region_l,register_l,account_r\nLee,Lee,A,0007,X99\n"
    queue = load_queue("keys.csv", raw, ("register_l", "region_l", "account_r"))
    fields = view(Review(queue, review.store), {})["fields"]
    assert [(f["label"], f["left"], f["right"], f["status"]) for f in fields] == [
        ("Register / Account", "0007", "X99", "identifier"),
        ("Region", "A", None, "identifier"),
        ("Name", "Lee", "Lee", "exact"),
    ]
