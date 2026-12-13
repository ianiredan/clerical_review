"""Cluster comparison and multi-pair decisions."""
from html import escape
from pathlib import Path
from sqlite3 import Error as DatabaseError

import streamlit as st

from .batch import Batch, scores
from .clusters import Cluster
from .database import WorkError
from .workflow import LABELS
from .fields import FieldProfile, compare_field

ASSETS = Path(__file__).parent / "frontend"
CSS = (ASSETS / "cluster.css").read_text(encoding="utf-8")
batch_editor = st.components.v2.component(
    "pairwise.batch",
    html=(ASSETS / "batch.html").read_text(encoding="utf-8"),
    css=(ASSETS / "batch.css").read_text(encoding="utf-8"),
    js=(ASSETS / "batch.js").read_text(encoding="utf-8"),
)
PAGE_SIZE = 8


def _value(text, edits=()):
    if text is None:
        return '<span aria-label="Missing">—</span>'
    result, cursor = [], 0
    for _, _, start, end in edits:
        result.append(escape(text[cursor:start]))
        result.append(f"<mark>{escape(text[start:end])}</mark>")
        cursor = end
    result.append(escape(text[cursor:]))
    return "".join(result)


def member_title(cluster: Cluster, index: int) -> str:
    member = cluster.members[index]
    keys = [v for f, v in zip(cluster.fields, member.values) if f.name is None and v]
    return " · ".join(part for part in [f"R{index + 1}", member.source, *keys] if part)


def matrix(cluster: Cluster, profile: FieldProfile, reference: int, others: list[int]) -> str:
    """Only render the visible page. Every cell compares to the same reference."""
    base = cluster.members[reference]
    html = [f"<style>{CSS}</style>", '<div class="cluster-grid" tabindex="0">',
            '<table aria-label="Cluster members"><thead><tr><th>Field</th>']
    for index in [reference, *others]:
        source = cluster.members[index].source
        title = f"R{index + 1}" + (" · Reference" if index == reference else "")
        subtitle = f"<small>{escape(source)}</small>" if source else ""
        html.append(f'<th scope="col">{title}{subtitle}</th>')
    html.append("</tr></thead><tbody>")
    for i, field in enumerate(cluster.fields):
        html.append(f'<tr><th scope="row">{escape(field.label)}</th><td>{_value(base.values[i])}</td>')
        for index in others:
            cell = compare_field(field, base.values[i], cluster.members[index].values[i], profile)
            hint = f'<small>{escape(cell["hint"])}</small>' if "hint" in cell else ""
            text = _value(cell["right"], cell["edits"])
            status = cell["status"]
            html.append(f'<td class="{status}" title="{status.capitalize()}">{text}{hint}</td>')
        html.append("</tr>")
    html.append("</tbody></table></div>")
    return "".join(html)


def pair_title(cluster: Cluster, position: int, reviewed: set[int]) -> str:
    a, b = cluster.pairs[position]
    left = f"R{a + 1}" if a is not None else "Outside"
    right = f"R{b + 1}" if b is not None else "Outside"
    status = "Reviewed" if position in reviewed else "Unreviewed"
    return f"Pair {position + 1} · {left} ↔ {right} · {status}"


def _decisions(cluster, batch):
    state = st.session_state
    review = state.review
    if review.store.role == "supervisor" or not batch.pairs:
        return
    values, ranking, leader, note = scores(review.queue, batch)
    rows = []
    for pos, pair in batch.pairs.items():
        a, b = cluster.pairs[pos]
        name = f"Pair {pos+1} · R{a+1} ↔ R{b+1}"
        status, kind, details = "", "", []
        if pair.effective:
            kind = pair.effective.determination or "cleanup"
            status = ("Final" if pair.final else "Saved") + " · " + LABELS.get(kind, "Cleanup")
        elif pair.owner and not pair.mine:
            status = f"Locked · {pair.owner}"
        else:
            revision, comment, cleanup = state.drafts.get(pos, (None, "", False))
            if revision is None and comment:
                details.append("Comment retained")
            if revision is None and cleanup:
                details.append("Cleanup flagged")
        rows.append(dict(pos=pos, name=name, status=status, kind=kind,
                         detail=" · ".join(details), **values[pos]))
    key = f"batch_{batch.key}_{review.version}"
    result = batch_editor(
        key=key, data=dict(key=key, rows=rows, ranking=ranking, leader=leader, note=note),
        on_commit_change=lambda: None,
    )
    event = result.commit
    if event and event.get("key") == key and "batch_error" not in state:
        try:
            review.decide_cluster(batch, event.get("matches"), event.get("none"), state.drafts)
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


@st.dialog("Cluster comparison", width="large")
def show_cluster(cluster: Cluster, profile: FieldProfile, batch: Batch):
    review = st.session_state.review
    current = review.position
    size = len(cluster.members)
    positions = list(cluster.pairs)
    reviewed = {pos for pos, pair in batch.pairs.items() if pair.effective}
    count = len(reviewed)
    reviewed.update(review.reviewed.difference(batch.pairs))
    st.text(f"Cluster {cluster.label}   ·   {size:,} records   ·   "
            f"{count:,} of {len(batch.pairs):,} internal pairs reviewed")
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
        review.act("go_to", pair_number=position + 1)
        st.rerun()
    _decisions(cluster, batch)
    others = [i for i in range(size) if i != reference]
    if len(others) > PAGE_SIZE:
        first = st.selectbox("Comparison columns", list(range(0, len(others), PAGE_SIZE)),
                             format_func=lambda i: f"{i + 1}–{min(i + PAGE_SIZE, len(others))} "
                                                   f"of {len(others)}")
        others = others[first:first + PAGE_SIZE]
    st.html(matrix(cluster, profile, reference, others))
