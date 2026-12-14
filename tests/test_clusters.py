import csv
from io import StringIO

import pandas as pd
import pytest

from review.clusters import Membership
from review.cluster_ui import matrix, pair_rows, pair_title
from review.demo import cluster_demo, demo_queue
from review.fields import DEFAULT, FieldProfile, display_fields
from review.ingest import ImportProblem, inspect_file, load_queue
from review.store import SQLiteStore
from review.workflow import Review


def export(review):
    return list(csv.DictReader(StringIO(review.export_csv().decode("utf-8-sig"))))


def test_plain_queues_keep_old_identity_and_export(tmp_path):
    review = Review(demo_queue(), SQLiteStore(tmp_path / "reviews.db"))
    assert review.membership.labels(0) == ()
    review.act("match")
    assert "cluster_id" not in export(review)[0]


def test_prediction_groups_keep_duplicate_pair_numbers_and_decisions(tmp_path):
    raw = (b"cluster_id,id_l,id_r,name_l,name_r,match_weight\n"
           b"001,01,02,Alex,Alec,3.41\n"
           b"002,01,04,Alex,Lee,1.11\n"
           b"001,02,03,Alec,Alexis,4.29\n"
           b"001,01,02,Alex,Alec,3.41\n"
           b",03,05,Alexis,Rae,2.31\n")
    queue = load_queue("pairs.csv", raw)
    store = SQLiteStore(tmp_path / "reviews.db")
    review = Review(queue, store)
    assert review.membership.labels(0) == ("001",)
    assert review.membership.labels(4) == ()
    cluster = review.membership.cluster("001", DEFAULT)
    assert cluster.pairs == {0: (0, 1), 2: (1, 2), 3: (0, 1)}
    assert len(cluster.members) == 3
    assert [field.label for field in cluster.fields] == ["ID", "Name"]
    review.act("match", "First only")
    review.act("go_to", pair_number=4)
    assert review.decision is None
    review.act("cleanup")
    reopened = Review(load_queue("same.csv", raw), store)
    assert reopened.reviewed == {0, 3}
    assert [(r["pair_number"], r["cluster_id"]) for r in export(reopened)] == [
        ("1", "001"), ("4", "001")]
    reopened.act("undo")
    assert reopened.reviewed == {0}
    assert reopened.position == 3
    assert "Reviewed" in pair_title(cluster, 0, reopened.reviewed)


def test_cross_cluster_pair_does_not_merge_groups(tmp_path):
    raw = (b"cluster_id_l,cluster_id_r,id_l,id_r\n"
           b"01,02,1,2\n01,01,1,3\n,02,4,5\n")
    queue = load_queue("cross.csv", raw)
    assert queue.fields == ("id",)
    assert "cluster_id_l" not in inspect_file("cross.csv", raw).options("l")
    review = Review(queue, SQLiteStore(tmp_path / "reviews.db"))
    assert review.membership.labels(0) == ("01", "02")
    assert review.membership.labels(2) == ("02",)
    left = review.membership.cluster("01", DEFAULT)
    right = review.membership.cluster("02", DEFAULT)
    assert left.pairs == {0: (0, None), 1: (0, 1)}
    assert right.pairs == {0: (None, 0), 2: (None, 1)}
    assert "Outside" in pair_title(left, 0, set())
    review.act("non_match")
    row, = export(review)
    assert (row["cluster_id_l"], row["cluster_id_r"]) == ("01", "02")


def test_record_identity_includes_source_key_and_conflicting_values():
    raw = (b"cluster_id,source_dataset_l,source_dataset_r,id_l,id_r,name_l,name_r\n"
           b"1,A,B,1,1,Alex,Alex\n1,A,B,1,1,Alex,Alexa\n1,A,B,,,Alex,Alex\n")
    cluster = Membership(load_queue("records.csv", raw)).cluster("1", DEFAULT)
    assert cluster.pairs == {0: (0, 1), 1: (0, 2), 2: (3, 4)}
    assert cluster.incomplete_keys and cluster.conflicting_keys
    assert cluster.members[0].source == "A" and cluster.members[1].source == "B"


def test_unpaired_composite_keys_and_configured_labels():
    data = (b"cluster_id,area_l,local_l,area_r,remote_r,x_l,x_r\n"
            b"10,N,001,S,001,A,B\n10,N,001,S,002,A,C\n")
    keys = ("area_l", "local_l", "area_r", "remote_r")
    q = load_queue("custom.csv", data, keys)
    profile = FieldProfile(order=("x",), labels={"x": "Value"})
    cluster = Membership(q).cluster("10", profile)
    assert [f.label for f in cluster.fields] == ["Area", "Local / Remote", "Value"]
    assert cluster.members[1].values == ("S", "001", "B")
    assert len(cluster.members) == 3


@pytest.mark.parametrize("fmt", ["csv", "parquet"])
def test_native_members_use_first_anchor_per_group_and_stable_order(fmt, tmp_path):
    frame = pd.DataFrame({
        "cluster_id": ["01", "02", "01", None, "02", "01", "03"],
        "unique_id": ["001", "012", "003", "004", "015", "006", "007"],
        "surname": list("ABCDEFG"), "match_probability": [0.8]*7,
    })
    raw = frame.to_csv(index=False).encode() if fmt == "csv" else frame.to_parquet(index=False)
    queue = load_queue("clusters." + fmt, raw)
    assert queue.member_file and len(queue) == 3
    assert queue.fields == ("unique_id", "surname")
    assert list(queue.rows["unique_id_l"]) == ["001", "012", "001"]
    assert list(queue.rows["unique_id_r"]) == ["003", "015", "006"]
    assert "match_probability" not in queue.rows
    cluster = Membership(queue).cluster("01", DEFAULT)
    assert cluster.pairs == {0: (0, 1), 2: (0, 2)}
    review = Review(queue, SQLiteStore(tmp_path / "test.db"))
    review.act("needs_review")
    row, = export(review)
    assert (row["cluster_id"], row["unique_id_l"], row["unique_id_r"]) == ("01", "001", "003")


def test_native_duplicate_rows_without_keys_remain_distinct():
    raw = b"cluster_id,name\nX,A\nX,A\nX,A\n"
    queue = load_queue("cluster.csv", raw)
    assert Membership(queue).cluster("X", DEFAULT).pairs == {0: (0, 1), 1: (0, 2)}


def test_no_multi_record_cluster_rejected():
    with pytest.raises(ImportProblem, match="two or more"):
        load_queue("single.csv", b"cluster_id,name\nA,Sam\nB,Lee\n,Sam\n,Lee\n")


def test_matrix_has_one_row_per_member_and_retains_source_text_and_edits():
    """The browser renders the original text and hints as text nodes."""
    raw = b"cluster_id,id,name\nC,01,<script>\nC,02,<scripts>\nC,03,\n"
    q = load_queue("test.csv", raw)
    profile = FieldProfile(labels={"name":"<Name>"}, rules={"name":(lambda a,b: "<hint>",)})
    cluster = Membership(q).cluster("C", profile)
    rows = matrix(cluster, profile, 0)
    assert [row["index"] for row in rows] == [0, 1, 2]
    assert rows[0]["cells"][1]["value"] == "<script>"
    assert rows[1]["cells"][0]["status"] == "identifier"
    assert rows[1]["cells"][0]["value"] == "02"
    assert rows[1]["cells"][1]["hint"] == "<hint>"
    assert rows[1]["cells"][1]["edits"] == [(7, 7, 7, 8)]
    assert rows[2]["cells"][1]["status"] == "missing"
    assert [row["index"] for row in matrix(cluster, profile, 2)] == [2, 0, 1]


def test_checkbox_placement_for_reversed_overlapping_and_external_pairs():
    """Each internal queue position appears once, even for repeated endpoints."""
    raw = (b"cluster_id_l,cluster_id_r,id_l,id_r\nC,C,A,B\nC,C,C,A\nC,C,B,C\n"
           b"C,C,B,A\nC,D,A,Z\nC,C,A,A\n")
    cluster = Membership(load_queue("links.csv", raw)).cluster("C")
    assert pair_rows(cluster, 0) == {0: 1, 1: 2, 2: 2, 3: 1, 5: 0}
    assert pair_rows(cluster, 2) == {0: 1, 1: 0, 2: 1, 3: 1, 5: 0}


def test_large_cluster_shows_all_members_with_no_page_limit():
    """All candidates remain selectable, including the last row of a large group."""
    raw = "cluster_id,id,name\n" + "".join(f"C,{i},Member {i}\n" for i in range(125))
    cluster = Membership(load_queue("many.csv", raw.encode())).cluster("C")
    rows = matrix(cluster, DEFAULT, 0)
    assert len(rows) == 125
    assert rows[-1]["cells"][0]["value"] == "124"
    assert pair_rows(cluster, 0) == {i: i+1 for i in range(124)}


def test_demo_cluster_has_no_score_or_cluster_comparison_fields():
    queue = cluster_demo()
    fields = list(display_fields(queue, queue.row(0)))
    assert len(queue) == 5 and len(Membership(queue).positions) == 2
    assert fields[0]["status"] == "identifier"
    assert all(f["label"] != "Cluster id" for f in fields)


def test_summary_counts_members_not_pairs_and_reuses_count(monkeypatch):
    raw = (b"cluster_id,id_l,id_r\n"
           b"A,1,2\nA,2,3\nA,3,1\nA,1,2\nB,7,8\nB,8,7\n,1,9\n")
    index = Membership(load_queue("predictions.csv", raw))
    assert index.summaries(0) == [
        {"label": "A", "size": 3, "uncertain": False, "partial": False}
    ]
    assert index.summaries(4)[0]["size"] == 2
    assert index.summaries(6) == []
    monkeypatch.setattr(index, "cluster", lambda label: pytest.fail("recounted group"))
    assert index.summaries(3) == index.summaries(0)


def test_summary_is_scoped_to_each_side_and_source():
    raw = (b"cluster_id_l,cluster_id_r,source_dataset_l,source_dataset_r,id_l,id_r\n"
           b"A,B,North,South,1,1\nA,A,North,South,1,1\nA,A,North,North,1,2\n")
    index = Membership(load_queue("links.csv", raw))
    assert index.summaries(0) == [
        {"label": "A", "size": 3, "uncertain": False, "partial": True},
        {"label": "B", "size": 1, "uncertain": False, "partial": True},
    ]
    assert not index.summaries(1)[0]["partial"]


def test_summary_counts_native_rows_even_if_identical():
    raw = b"cluster_id,name\nX,Sam\nY,Lee\nX,Sam\nX,Sam\nY,Lee\n"
    index = Membership(load_queue("members.csv", raw))
    for pos, expected in enumerate([3, 3, 2]):
        summary, = index.summaries(pos)
        assert summary["size"] == expected == len(index.cluster(summary["label"]).members)
        assert not summary["uncertain"]


@pytest.mark.parametrize("second", [b"1,,3,Alex,Al\n", b"1,1,3,Alexa,Al\n"])
def test_summary_marks_incomplete_or_conflicting_keys(second):
    raw = b"cluster_id,id_l,id_r,name_l,name_r\n1,1,2,Alex,Alec\n" + second
    index = Membership(load_queue("pairs.csv", raw))
    summary, = index.summaries(0)
    assert summary["size"] == len(index.cluster("1").members) == 4
    assert summary["uncertain"]
