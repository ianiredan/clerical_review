import csv
from io import StringIO
import sqlite3

import pytest

from review.demo import demo_csv
from review.ingest import load_queue
from review.store import Decision, SQLiteStore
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


def test_write_failure_does_not_move_or_mark_pair(review, monkeypatch):
    def fail(*args):
        raise sqlite3.OperationalError("Test failure")

    monkeypatch.setattr(review.store, "save", fail)
    with pytest.raises(sqlite3.OperationalError):
        review.act("non_match")
    assert review.position == 0 and not review.reviewed
