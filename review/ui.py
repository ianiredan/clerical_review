"""Translate workflow state into a single Streamlit component, one pair at a time."""
from copy import copy
from pathlib import Path
from sqlite3 import Error as DatabaseError

import streamlit as st

from .comparison import source_text
from .database import WorkError
from .fields import DEFAULT, FieldProfile, display_fields, load_profile
from .filters import matching_positions
from .resume import tabs
from .store import SQLiteStore
from .workflow import LABELS, Review

ASSETS = Path(__file__).parent / "frontend"
read_ticket = st.components.v2.component(
    "pairwise.resume", js=(ASSETS / "resume.js").read_text(encoding="utf-8")
)
desk = st.components.v2.component(
    "pairwise.desk",
    html=(ASSETS / "desk.html").read_text(encoding="utf-8"),
    css=(ASSETS / "desk.css").read_text(encoding="utf-8"),
    js=(ASSETS / "value.js").read_text(encoding="utf-8") + (ASSETS / "desk.js").read_text(encoding="utf-8"),
)


def start_session(path):
    state = st.session_state
    if "store" in state:
        return
    result = read_ticket(key="resume", on_ticket_change=lambda: None)
    if result.ticket is None:
        st.stop()
    state.store = SQLiteStore(path)
    restored = tabs.take(result.ticket, state.store)
    if restored and restored.review:
        state.review = restored.review
        state.drafts = restored.drafts
        state.only_changes = restored.only_changes
    # Remove the bootstrap component before showing the normal login or desk layout.
    st.rerun()


def remember_picker():
    """Use the same one-use tab handoff while the queue selection page is open."""
    state = st.session_state
    state.tab_token = tabs.save(state.get("tab_token"), None, {}, False, store=state.store)
    read_ticket(key="picker_ticket", data={"ticket": state.tab_token})


def view(review: Review, drafts: dict, profile: FieldProfile = DEFAULT) -> dict:
    queue = review.queue
    record = queue.row(review.position)
    decision = review.decision
    record_a = source_text(record.get("source_dataset_l")) or "Record A"
    record_b = source_text(record.get("source_dataset_r")) or "Record B"
    status_key = "unreviewed"
    status = "Unreviewed"
    if decision:
        status_key = decision.determination or "cleanup"
        status = LABELS.get(status_key, "Manual cleanup")
        if decision.cleanup and decision.determination:
            status += " + cleanup"
    pair = review.pair
    original = pair.original
    saved = (original.comment, original.cleanup) if original else ("", False)
    draft = drafts.get(review.position)
    comment, cleanup = draft[1:] if review.editable and draft and draft[0] == pair.revision else saved
    if pair.final:
        status = "Final · " + status
    return {
        "role": review.store.role, "actor": review.store.actor,
        "owner": pair.owner, "expires": pair.expires,
        "undoSize": review.undo_size, "editable": review.editable, "pending": len(review.pending),
        "reviewer": pair.reviewer, "supervisor": pair.supervisor,
        "original": LABELS.get(original.determination, "Manual cleanup") if original else "",
        "reason": pair.final.comment if pair.final else "",
        "name": queue.name, "key": queue.key, "version": review.version,
        "clusters": review.membership.summaries(review.position),
        "number": review.position + 1, "total": len(queue),
        "hasLevels": bool(review.levels),
        "filters": [
            f"{profile.label(name)} · {', '.join(map(review.levels[name].display, choices))}"
            for name, choices in review.filters.items()
        ],
        "firstPair": review.positions[0] + 1, "lastPair": review.positions[-1] + 1,
        "scope": len(review.positions), "fileCount": len(review.reviewed),
        "count": (len(review.reviewed) if review.allowed is None
                  else len(review.reviewed.intersection(review.allowed))),
        "notice": review.notice,
        "status": status, "statusKey": status_key,
        "comment": comment, "cleanup": cleanup,
        "probability": source_text(record.get("match_probability")),
        "weight": source_text(record.get("match_weight")),
        "record_a": record_a, "record_b": record_b,
        "fields": list(display_fields(queue, record, profile)),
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
    if review.editable:
        state.drafts[pos] = (review.pair.revision, comment, cleanup)
    state.only_changes = event["onlyChanges"]
    if action == "import":
        state.pop("maintenance", None)
    if action == "cluster":
        label = event.get("cluster")
        if label in review.membership.labels(pos):
            state.pop("batch_error", None)
            state.cluster_label = label
            state.modal = "cluster"
        review.version += 1
        return
    try:
        if action in ("import", "export", "work", "supervise", "filters"):
            state.modal = action
            if action in ("export", "supervise"):
                review.refresh()
            else:
                review.version += 1
            return
        review.act(action, comment, cleanup, pair_number=event.get("pairNumber"))
    except WorkError as error:
        review.notice = str(error)
        try:
            review.refresh()
        except WorkError:
            # The main sign-in check will discard a deauthorized session.
            return
        return
    except DatabaseError:
        review.version += 1
        review.notice = "Database error. Check storage and retry."
        return
    if action in LABELS or action == "cleanup":
        state.drafts.pop(pos, None)
    elif action == "undo":
        state.drafts.pop(review.position, None)


@st.dialog("Filter pairs")
def comparison_filters():
    """Preview a combination of Splink levels before moving the reviewer's lock."""
    state = st.session_state
    review = state.review
    profile = state.get("field_profile", DEFAULT)
    st.caption("Choose one or more Splink labels for each comparison. A pair must meet "
               "every comparison you select. Leave a field blank to include all levels.")
    selection = {}
    for index, (name, level) in enumerate(review.levels.items()):
        choices = st.multiselect(
            profile.label(name), level.options, default=review.filters.get(name, ()),
            format_func=level.display, placeholder="All levels", key=f"levels_{review.queue.key}_{review.version}_{index}",
        )
        if choices:
            selection[name] = tuple(choices)
    positions = matching_positions(review.levels, selection, len(review.queue))
    size = len(positions)
    st.text(f"{size:,} of {len(review.queue):,} pairs in this selection")
    if not size:
        st.info("No pairs match. Remove a label or choose another combination.")
    if st.button("Apply filters", type="primary", disabled=not size):
        try:
            # Keep the current desk intact if acquiring a new lease fails.
            updated = copy(review)
            updated.set_filters(selection)
            state.review = updated
            st.rerun()
        except WorkError as error:
            st.error(str(error))
        except DatabaseError:
            st.error("Could not update the queue. Check database access and retry.")


def render():
    state = st.session_state
    if "field_profile" not in state:
        try:
            state.field_profile = load_profile(ASSETS.parents[1] / "fields.toml")
        except (OSError, ValueError) as error:
            st.warning(f"Using default fields. Check fields.toml. {error}")
    profile = state.get("field_profile", DEFAULT)
    for warning in profile.warnings:
        st.warning(warning)
    model = view(state.review, state.drafts, profile)
    model["onlyChanges"] = state.only_changes
    state.tab_token = tabs.save(state.get("tab_token"), state.review, state.drafts, state.only_changes)
    model["ticket"] = state.tab_token
    desk(key="desk", data=model, on_action_change=on_action)
