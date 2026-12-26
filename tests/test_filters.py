"""Synthetic comparison-level filters across original file positions and team leases."""
import csv
from io import StringIO
from pathlib import Path

import pandas as pd
import pytest

from review.database import WorkError
from review.filters import comparison_levels, matching_positions
from review.ingest import load_queue
from review.resume import TabSessions
from review.store import SQLiteStore
from review.ui import view
from review.workflow import Review

BOTH = {"full_name": ("Exact name",), "address": ("Exact address",)}
RAW = (Path(__file__).parents[1] / "examples/comparison-filters.csv").read_bytes()


@pytest.fixture
def review(tmp_path):
    """Create an isolated solo review of the sample predictions."""
    return Review(load_queue("test.csv", RAW), SQLiteStore(tmp_path / "test.db"))


@pytest.mark.parametrize("fmt", ["csv", "parquet"])
def test_filter_sources_and_combination(fmt):
    """Prefer descriptions, and handle zero, negative levels and absent labels."""
    df = pd.DataFrame({
        "id_l": ["01", "02", "03", "04"], "id_r": ["11", "12", "13", "14"],
        "gamma_full_name": pd.array([2, 1, 0, None], dtype="Int64"),
        "gamma_full_name_label": ["Exact, all names", "Near", None, ""],
        "gamma_address": [0, 0, -1, 2],
        "gamma_address_label": ["Different", "Different", "Unknown", "Exact"],
        "gamma_city_label": ["A", "B", "A", "B"],
        "unrelated": ["ignored"] * 4,
    })
    raw = df.to_csv(index=False).encode() if fmt == "csv" else df.to_parquet(index=False)
    queue = load_queue("pairs." + fmt, raw)
    levels = comparison_levels(queue)
    assert queue.fields == ("id",) and "unrelated" not in queue.rows
    assert set(levels) == {"full_name", "address", "city"}
    assert levels["full_name"].options == ("Near", "Exact, all names", "(Missing)")
    assert levels["address"].options == ("Unknown", "Different", "Exact")
    selected = {"full_name": ("Exact, all names", "Near"), "address": ("Different",)}
    assert matching_positions(levels, selected, 4) == (0, 1)
    assert matching_positions(levels, {**selected, "city": ("B",)}, 4) == (1,)
    assert matching_positions(levels, {"full_name": ("(Missing)",)}, 4) == (2, 3)
    assert queue.row(0)["gamma_full_name_label"] == "Exact, all names"


def test_ordinary_pairs_and_cluster_members_keep_existing_behaviour():
    """Only comparison metadata from prediction pairs enables the filter control."""
    assert not comparison_levels(load_queue("plain.csv", b"name_l,name_r\nA,B\n"))
    assert not comparison_levels(load_queue("empty.csv", b"id_l,id_r,gamma_name_label\nA,B,\n"))
    members = load_queue("rows.csv", b"cluster_id,id,gamma_x\nA,1,2\nA,2,3\n")
    assert not comparison_levels(members)


def test_navigation_progress_and_export_use_original_positions(review):
    review.act("non_match")
    review.set_filters(BOTH)
    assert review.positions == (1, 3)
    model = view(review, {})
    assert (model["number"], model["total"], model["scope"], model["count"]) == (2, 5, 2, 0)
    assert [field["label"] for field in model["fields"]] == ["ID", "Full name", "Address"]
    assert not review.undo_size
    review.act("go_to", pair_number=3)
    assert review.position == 1 and "outside" in review.notice
    review.act("next")
    assert review.position == 3
    review.act("previous")
    assert review.position == 1
    review.act("skip")
    assert review.position == 3
    review.act("match")
    assert review.position == 1
    review.act("needs_review")
    assert review.position == 1
    assert view(review, {})["count"] == 2
    rows = list(csv.DictReader(StringIO(review.export_csv().decode("utf-8-sig"))))
    assert [(r["pair_number"], r["id_r"]) for r in rows] == [("1", "101"), ("2", "102"), ("4", "104")]
    review.act("undo")
    assert review.reviewed == {0, 3}
    review.act("clear_filters")
    assert not review.filters and review.position == 1
    review.act("next")
    assert review.position == 2


def test_empty_and_invalid_selections_preserve_active_filter(review):
    review.set_filters(BOTH)
    for invalid in ({"unknown": ("x",)}, {"address": ("No such label",)},
                    {"full_name": ("Similar name",), "address": ("Different address",)}):
        with pytest.raises(WorkError):
            review.set_filters(invalid)
        assert review.position == 1 and review.filters == BOTH


def test_filtered_cluster_preserves_excluded_pairs_and_drafts(review):
    cluster = review.membership.cluster("A")
    original = review.preview_cluster(cluster)
    review.set_filters(BOTH)
    batch = review.preview_cluster(cluster)
    assert set(batch.pairs) == {1} and len(cluster.members) == 4
    with pytest.raises(WorkError):
        review.decide_cluster(original, [1], False, {})
    with pytest.raises(WorkError):
        review.decide_cluster(batch, [0], False, {})
    drafts = {2: (None, "Keep this", False)}
    review.decide_cluster(batch, [1], False, drafts)
    assert review.reviewed == {1} and review.position == 3 and 2 in drafts
    assert not review.store.history(review.queue.key, 2)


def test_undo_does_not_partially_reverse_a_filtered_batch(review):
    review.decide_cluster(review.preview_cluster(review.membership.cluster("A")), [1], False, {})
    review.set_filters({"full_name": ("Exact name",)})
    assert not review.undo_size
    with pytest.raises(WorkError):
        review.act("undo")
    review.act("clear_filters")
    assert review.undo_size == 3
    review.act("undo")
    assert not review.reviewed


def test_refresh_preserves_filters_and_uses_the_original_dataset(review):
    review.set_filters(BOTH)
    review.act("next")
    tabs = TabSessions()
    ticket = tabs.save(None, review, {}, False)
    restored = tabs.take(ticket, SQLiteStore(review.store.path)).review
    assert restored.filters == BOTH and restored.position == 3
    restored.act("match")
    assert restored.position == 1 and restored.store.reviewed(review.queue.key) == {3}


@pytest.mark.parametrize("fmt", ["csv", "parquet"])
def test_gamma_order_preserves_pair_membership_across_comparisons(fmt):
    """Use the matching column by stem, even when label columns precede the numbers."""
    df = pd.DataFrame({
        "id_l": list("abcdef"), "id_r": list("uvwxyz"),
        "gamma_full_name_label": ["Alpha", "Zulu", "Near", "Other", "Near", None],
        "gamma_address": [1, 10, 2, 0, 2, -1],
        "gamma_full_name": pd.array([10, -1, 2, 0, 2, None], dtype="Int64"),
        "gamma_address_label": ["Street", "Exact", "Close", "Other", "Close", "Unknown"],
    })
    raw = df.to_csv(index=False).encode() if fmt == "csv" else df.to_parquet(index=False)
    levels = comparison_levels(load_queue("ordered." + fmt, raw))
    names = levels["full_name"]
    assert names.options == ("Zulu", "Other", "Near", "Alpha", "(Missing)")
    assert levels["address"].options == ("Unknown", "Other", "Street", "Close", "Exact")
    assert matching_positions(levels, {"full_name": ("Near",), "address": ("Close",)}, 6) == (2, 4)
    assert matching_positions(levels, {"full_name": ("Alpha",)}, 6) == (0,)


def test_gamma_order_fallbacks_and_repeated_descriptions():
    """Retain all rows for a shared label and keep nonnumeric options deterministic."""
    raw = (b"id_l,id_r,gamma_name,gamma_name_label,gamma_city_label,gamma_age\n"
           b"1,2,10,Same,B,10\n1,3,2,Same,A,2\n1,4,0,,C,-1\n"
           b"1,5,,Unnumbered,,0\n1,6,invalid,Another,,\n")
    levels = comparison_levels(load_queue("fallbacks.csv", raw))
    assert levels["name"].options == ("Same", "Another", "Unnumbered", "(Missing)")
    assert levels["city"].options == ("A", "B", "C", "(Missing)")
    assert "age" not in levels
    assert matching_positions(levels, {"name": ("Same",)}, 5) == (0, 1)


def test_no_generated_gamma_options_or_numeric_prefixes(review):
    """Hide numeric-only comparisons and keep the active filter summary label-only."""
    raw = b"id_l,id_r,gamma_age,gamma_name,gamma_name_label\n1,2,0,2,  \n"
    assert not comparison_levels(load_queue("unlabelled.csv", raw))
    review.set_filters(BOTH)
    assert view(review, {})["filters"] == ["Full name · Exact name", "Address · Exact address"]
