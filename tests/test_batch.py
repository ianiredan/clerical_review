"""Synthetic tests for whole-cluster decisions."""
import csv
from io import StringIO
import sqlite3

import pytest

from review.batch import scores
from review.database import WorkError
from review.demo import cluster_demo
from review.ingest import load_queue
from review.store import Decision, SQLiteStore
from review.workflow import Review


def predictions():
    return load_queue("pairs.csv", (
        b"cluster_id,id_l,id_r,match_probability,match_weight\n"
        b"A,01,02,0.5,0\nA,01,03,0.990,6.631\nA,04,03,0.85,2.51\nB,1,2,1.0,20\n"
    ))


@pytest.fixture
def review(tmp_path):
    return Review(predictions(), SQLiteStore(tmp_path / "solo.db"))


def preview(review, label="A"):
    return review.preview_cluster(review.membership.cluster(label))


def test_multiple_matches_export_audit_and_grouped_undo_after_restart(review):
    plan = preview(review)
    values, order, top, note = scores(review.queue, plan)
    assert top == 1 and order == [1, 2, 0] and "probability" in note
    assert values[1] == {"match_probability": "0.990", "match_weight": "6.631"}
    drafts = {0: (None, "Fix street", True), 3: (None, "Keep", False)}
    review.decide_cluster(plan, [top, 2], False, drafts)
    assert review.position == 3 and review.reviewed == {0, 1, 2}
    assert drafts == {3: (None, "Keep", False)}
    rows = list(csv.DictReader(StringIO(review.export_csv().decode("utf-8-sig"))))
    assert [r["determination"] for r in rows] == ["non_match", "match", "match"]
    assert [r["cleanup"] for r in rows] == ["1", "0", "0"]
    assert rows[0]["comment"] == "Fix street"
    assert rows[1]["id_l"] == "01" and rows[2]["id_l"] == "04"
    key = review.queue.key
    events = [review.store.history(key, i)[0] for i in range(3)]
    assert len({e["details"]["batch_id"] for e in events}) == 1
    assert all(e["details"]["cluster"] == "A" for e in events)
    reopened = Review(predictions(), SQLiteStore(review.store.path))
    assert reopened.undo_size == 3
    reopened.act("undo")
    assert not reopened.reviewed and reopened.position == 0
    for pos in range(3):
        undo, save = reopened.store.history(key, pos)
        assert undo["details"]["batch_id"] == save["details"]["batch_id"]


@pytest.mark.parametrize("selection,none", [([], False), ([0], True), ([3], False),
                                            ([-1], False), ([True], False), (None, True)])
def test_invalid_selection_is_never_treated_as_all_negative(review, selection, none):
    with pytest.raises(WorkError):
        review.decide_cluster(preview(review), selection, none, {})
    assert not review.store.results(review.queue.key)


def test_saved_winner_is_preserved_and_not_replaced_by_runner_up(review):
    review.act("go_to", pair_number=2)
    review.act("match", "Earlier decision")
    plan = preview(review)
    assert scores(review.queue, plan)[2] is None and set(plan.eligible) == {0, 2}
    review.decide_cluster(plan, [], True, {})
    rows = review.store.results(review.queue.key)
    assert [r["determination"] for r in rows] == ["non_match", "match", "non_match"]
    assert rows[1]["comment"] == "Earlier decision"
    review.act("undo")
    assert review.reviewed == {1}


def test_native_members_without_scores_use_existing_anchor_pairs(review):
    native = load_queue("native.csv", b"cluster_id,id\nA,1\nA,2\nA,3\nA,4\nB,5\nB,6\n")
    review = Review(native, review.store)
    plan = preview(review)
    assert scores(review.queue, plan)[1:] == ([], None, "")
    review.decide_cluster(plan, [2], False, {})
    assert review.position == 3 and review.reviewed == {0, 1, 2}
    assert review.store.current(review.queue.key, 2).determination == "match"


def test_outside_pairs_are_excluded(review):
    queue = load_queue("links.csv", b"cluster_id_l,cluster_id_r,id_l,id_r\n"
                       b"A,A,1,2\nA,B,2,3\nA,A,1,4\n")
    review = Review(queue, review.store)
    plan = preview(review)
    assert set(plan.eligible) == {0, 2}
    with pytest.raises(WorkError):
        review.decide_cluster(plan, [1], False, {})
    review.decide_cluster(plan, [0], False, {})
    assert review.position == 1 and review.reviewed == {0, 2}


@pytest.mark.parametrize("rows,leader,reason", [
    (b"A,1,2,,10\nA,1,3,,2\n", 0, "weight"),
    (b"A,1,2,0.9,8\nA,1,3,0.90,7\n", None, "tied"),
    (b"A,1,2,bad,\nA,1,3,0.2,3\n", None, "Incomplete"),
    (b"A,1,2,NaN,3\nA,1,3,0.2,8\n", 1, "weight"),
])
def test_scores_only_offer_an_unambiguous_leader(review, rows, leader, reason):
    queue = load_queue("scores.csv", b"cluster_id,id_l,id_r,match_probability,match_weight\n" + rows)
    plan = preview(Review(queue, review.store))
    _, _, best, note = scores(queue, plan)
    assert best == leader and reason in note


def test_audit_failure_rolls_back_every_pair(review):
    with review.store.connection() as db:
        db.execute("""CREATE TRIGGER fail_last BEFORE INSERT ON audit_events
                      WHEN NEW.position=2 BEGIN SELECT RAISE(ABORT,'test'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        review.decide_cluster(preview(review), [1], False, {})
    assert review.position == 0 and not review.store.results(review.queue.key)
    assert not review.store.history(review.queue.key, 0)


def test_stale_solo_preview_does_not_partially_commit(review):
    plan = preview(review)
    key = review.queue.key
    other = SQLiteStore(review.store.path)
    other.save(key, 2, Decision("needs_review", False, "Earlier"))
    with pytest.raises(WorkError):
        review.decide_cluster(plan, [1], False, {})
    assert other.reviewed(key) == {2}


def test_synthetic_cluster_demo_supports_show_scores(review):
    demo = Review(cluster_demo(), review.store)
    plan = preview(demo, "C-001")
    values, ranking, leader, _ = scores(demo.queue, plan)
    assert leader == 0 and ranking == [0, 1, 2]
    assert values[0]["match_weight"] and values[0]["match_probability"] == "0.972"
