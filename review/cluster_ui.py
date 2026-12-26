"""Cluster comparison and multi-pair decisions."""
from pathlib import Path
from sqlite3 import Error as DatabaseError

import streamlit as st

from .batch import Batch, scores
from .clusters import Cluster
from .database import QueueChanged, WorkError
from .workflow import LABELS
from .fields import FieldProfile, compare_field

ASSETS = Path(__file__).parent / "frontend"
batch_editor = st.components.v2.component(
    "pairwise.batch",
    html=(ASSETS / "batch.html").read_text(encoding="utf-8"),
    css=(ASSETS / "batch.css").read_text(encoding="utf-8") + (ASSETS / "cluster.css").read_text(encoding="utf-8"),
    js=(ASSETS / "value.js").read_text(encoding="utf-8") + (ASSETS / "batch.js").read_text(encoding="utf-8"),
)


def member_title(cluster: Cluster, index: int) -> str:
    member = cluster.members[index]
    keys = [v for f, v in zip(cluster.fields, member.values) if f.name is None and v]
    return " · ".join(part for part in [f"R{index + 1}", member.source, *keys] if part)


def matrix(cluster: Cluster, profile: FieldProfile, reference: int) -> list[dict]:
    """Return one row per member, with the reference first and source values intact."""
    base = cluster.members[reference]
    rows = []
    for index, member in enumerate(cluster.members):
        cells = []
        for field, left, right in zip(cluster.fields, base.values, member.values, strict=True):
            if index == reference:
                cells.append(dict(value=right, status="reference", edits=[]))
                continue
            result = compare_field(field, left, right, profile)
            cells.append(dict(value=result["right"], status=result["status"],
                              edits=result["edits"], hint=result.get("hint")))
        rows.append(dict(index=index, source=member.source, cells=cells))
    rows.insert(0, rows.pop(reference))
    return rows


def pair_rows(cluster: Cluster, reference: int) -> dict[int, int]:
    """Place each listed pair on exactly one row, even in overlapping or reversed links."""
    rows = {}
    for pos, (a, b) in cluster.pairs.items():
        if a is None or b is None:
            continue
        # Prefer the candidate opposite the reference. Other links stay on the
        # later member's row regardless of which side it occupied in the file.
        rows[pos] = a if b == reference else b if a == reference else max(a, b)
    return rows


def pair_title(cluster: Cluster, position: int, reviewed: set[int]) -> str:
    a, b = cluster.pairs[position]
    left = f"R{a + 1}" if a is not None else "Outside"
    right = f"R{b + 1}" if b is not None else "Outside"
    status = "Reviewed" if position in reviewed else "Unreviewed"
    return f"Pair {position + 1} · {left} ↔ {right} · {status}"


def _decisions(cluster, batch, profile, reference):
    """Bind each inline choice to its original queue position, independent of row order."""
    state = st.session_state
    review = state.review
    readonly = review.store.role == "supervisor"
    values, ranking, leader, note = scores(review.queue, batch)
    targets = pair_rows(cluster, reference)
    choices = []
    for pos in targets:
        a, b = cluster.pairs[pos]
        name = f"Pair {pos+1} · R{a+1} ↔ R{b+1}"
        if pos not in batch.pairs:
            choices.append(dict(pos=pos, member=targets[pos], name=name, status="Outside filters",
                                kind="", detail="", excluded=True))
            continue
        pair = batch.pairs[pos]
        status, kind, details = "", "", []
        if pair.effective:
            kind = pair.effective.determination or "cleanup"
            status = ("Final" if pair.final else "Saved") + " · " + LABELS.get(kind, "Cleanup")
        elif pair.owner and not pair.mine:
            status = f"Locked · {pair.owner}"
        elif readonly:
            status = "Unreviewed"
        else:
            revision, comment, cleanup = state.drafts.get(pos, (None, "", False))
            if revision is None and comment:
                details.append("Comment retained")
            if revision is None and cleanup:
                details.append("Cleanup flagged")
        choices.append(dict(pos=pos, member=targets[pos], name=name, status=status, kind=kind,
                            detail=" · ".join(details), **values[pos]))
    key = f"batch_{batch.key}_{review.version}"
    result = batch_editor(
        key=key, data=dict(key=key, rows=matrix(cluster, profile, reference),
                           labels=[field.label for field in cluster.fields],
                           choices=choices, ranking=ranking, leader=leader, note=note,
                           readonly=readonly),
        on_commit_change=lambda: None,
    )
    event = result.commit
    if not readonly and event and event.get("key") == key and "batch_error" not in state:
        try:
            review.decide_cluster(batch, event.get("matches"), event.get("none"), state.drafts)
        except QueueChanged:
            st.rerun()
        except WorkError as error:
            state.batch_error = (key, str(error))
        except DatabaseError:
            state.batch_error = (key, "Database unavailable. Check the review status before retrying.")
        else:
            st.rerun()
    last_error, message = state.get("batch_error", (None, None))
    if last_error == key:
        st.error(message)
        if st.button("Refresh cluster", help="Clear the selection and load the latest pair states"):
            del state.batch_error
            review.refresh()
            state.modal = "cluster"
            st.rerun()


@st.dialog("Cluster comparison", width=1480)
def show_cluster(cluster: Cluster, profile: FieldProfile, batch: Batch):
    """Keep pair navigation separate from the choice of comparison reference."""
    review = st.session_state.review
    current = review.position
    size = len(cluster.members)
    positions = [pos for pos in cluster.pairs if review.includes(pos)]
    reviewed = {pos for pos, pair in batch.pairs.items() if pair.effective}
    count = len(reviewed)
    reviewed.update(review.reviewed.difference(batch.pairs))
    st.text(f"Cluster {cluster.label}   ·   {size:,} records   ·   "
            f"{count:,} of {len(batch.pairs):,} internal pairs reviewed")
    if len(positions) != len(cluster.pairs):
        st.caption("The full cluster is shown for context. Scores and decisions apply only "
                   "to pairs in your filters.")
    if len(positions) != len(batch.pairs):
        st.caption("Pairs with an endpoint outside this cluster are excluded from cluster decisions.")
    if cluster.incomplete_keys:
        st.caption("Records without complete keys are shown separately for each occurrence.")
    if cluster.conflicting_keys:
        st.caption("Some keys have conflicting values. Each version is shown separately.")
    initial = next(i for i in cluster.pairs[current] if i is not None)
    reference_col, pair_col, open_col = st.columns([4, 5, 2], vertical_alignment="bottom")
    reference = reference_col.selectbox(
        "Compare against", range(size), index=initial, format_func=lambda i: member_title(cluster, i)
    )
    position = pair_col.selectbox(
        "Review pair", positions, index=positions.index(current),
        format_func=lambda pos: pair_title(cluster, pos, reviewed),
    )
    if open_col.button("Open pair", width="stretch"):
        try:
            review.act("go_to", pair_number=position + 1)
        except QueueChanged:
            pass  # Reload the edited queue or return to the picker on the full rerun.
        st.rerun()
    _decisions(cluster, batch, profile, reference)
