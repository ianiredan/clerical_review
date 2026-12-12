"""Translate workflow state into a single Streamlit component, one pair at a time."""
from dataclasses import asdict
from itertools import zip_longest
from pathlib import Path
from sqlite3 import Error as DatabaseError

import streamlit as st

from .comparison import Comparison, compare, field_label, source_text
from .ingest import Queue
from .workflow import LABELS, Review

ASSETS = Path(__file__).parent / "frontend"
desk = st.components.v2.component(
    "pairwise.desk",
    html=(ASSETS / "desk.html").read_text(encoding="utf-8"),
    css=(ASSETS / "desk.css").read_text(encoding="utf-8"),
    js=(ASSETS / "desk.js").read_text(encoding="utf-8"),
)


def display_fields(queue: Queue, record: dict):
    """Keep keys visible for identification without treating them as match evidence."""
    keys = dict.fromkeys(col[:-2] for col in queue.identifiers if col[:-2] != "source_dataset")
    # Keep paired fields intact even if the reviewer selected just one side.
    for name in keys:
        if name in queue.fields:
            yield Comparison(field_label(name), "identifier", source_text(record[name + "_l"]),
                             source_text(record[name + "_r"]), [])

    # Different datasets can have unrelated key names or unequal numbers of key parts.
    unpaired = [col for col in queue.identifiers if col[:-2] not in queue.fields]
    left = [col for col in unpaired if col.endswith("_l")]
    right = [col for col in unpaired if col.endswith("_r")]
    for a, b in zip_longest(left, right):
        label = " / ".join(field_label(col[:-2]) for col in (a, b) if col)
        yield Comparison(label, "identifier", source_text(record.get(a)),
                         source_text(record.get(b)), [])

    for name in queue.fields:
        if name != "source_dataset" and name not in keys:
            yield compare(name, record[name + "_l"], record[name + "_r"])


def view(review: Review, drafts: dict) -> dict:
    queue = review.queue
    record = queue.row(review.position)
    decision = review.decision
    record_a = source_text(record.get("source_dataset_l")) or "Record A"
    record_b = source_text(record.get("source_dataset_r")) or "Record B"
    status = "Unreviewed"
    if decision:
        status = LABELS.get(decision.determination, "Manual cleanup")
        if decision.cleanup and decision.determination:
            status += " + cleanup"
    comment, cleanup = drafts.get(review.position, (
        decision.comment if decision else "", decision.cleanup if decision else False,
    ))
    return {
        "name": queue.name, "key": queue.key, "version": review.version,
        "number": review.position + 1, "total": len(queue),
        "count": len(review.reviewed), "notice": review.notice,
        "status": status, "comment": comment, "cleanup": cleanup,
        "probability": source_text(record.get("match_probability")),
        "weight": source_text(record.get("match_weight")),
        "record_a": record_a, "record_b": record_b,
        "fields": [asdict(field) for field in display_fields(queue, record)],
    }


def on_action():
    state = st.session_state
    review = state.review
    event = state.desk.action
    if event["key"] != review.queue.key or event["version"] != review.version:
        return
    action = event["action"]
    pos = review.position
    comment, cleanup = event["comment"], event["cleanup"]
    state.drafts[pos] = (comment, cleanup)
    state.only_changes = event["onlyChanges"]
    if action in ("import", "export"):
        state.modal = action
        review.version += 1
        return
    try:
        review.act(action, comment, cleanup, pair_number=event.get("pairNumber"))
    except DatabaseError:
        review.version += 1
        review.notice = "Database error. Check storage and retry."
        return
    if action in LABELS or action == "cleanup":
        state.drafts.pop(pos, None)
    elif action == "undo":
        state.drafts.pop(review.position, None)


def render():
    state = st.session_state
    model = view(state.review, state.drafts)
    model["onlyChanges"] = state.only_changes
    desk(key="desk", data=model, on_action_change=on_action)
