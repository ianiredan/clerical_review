"""Native dialogs for access, shared work and adjudication."""
from sqlite3 import Error as DatabaseError

import streamlit as st

from .database import WorkError
from .imports import forget, has_import
from .library import forget_choice
from .resume import tabs
from .store import Decision
from .workflow import LABELS


def _end_session(store):
    tabs.discard(st.session_state.get("tab_token"))
    store.invalidate()
    st.session_state.clear()
    st.rerun()


def require_login(store):
    if store.role:
        with store.connection() as db:
            if store.authorized(db):
                return
        _end_session(store)
    if "review" in st.session_state:
        # A page reload may have transferred this connection's lease to its successor.
        _end_session(store)
    with st.container(horizontal_alignment="center"):
        st.space("large")
        with st.container(width=420):
            st.subheader("Pairwise · Clerical review")
            with st.form("login", clear_on_submit=True):
                name = st.text_input("Username")
                password = st.text_input("Password", type="password")
                if st.form_submit_button("Sign in", type="primary", width="stretch"):
                    try:
                        store.login(name.strip(), password)
                    except WorkError as error:
                        st.error(str(error))
                    else:
                        st.rerun()
    st.stop()


def sign_out(store):
    """Release the current pair and discard the tab checkpoint before signing out."""
    if st.button("Sign out"):
        store.release()
        _end_session(store)


def _finish(review, notice):
    review.refresh()
    review.notice = notice
    st.rerun()


def _workload(review):
    rows = review.store.workload(review.queue.key)
    if not rows:
        st.info("Create a reviewer account on the server to start reviewing.")
        return
    st.caption("Reviewers automatically take the next available pair. Counts cover this file.")
    st.dataframe(rows, hide_index=True, column_config={
        "reviewer": "Reviewer", "reviewed": "Reviewed", "active_locks": "Active locks",
    })


def _history(review):
    events = review.store.history(review.queue.key, review.position)
    if not events:
        st.caption("No events recorded for this pair since audit logging began.")
    for event in events:
        action = event["action"].replace("_", " ").capitalize()
        with st.expander(f"{action} · {event['actor']} · {event['occurred_at']}"):
            st.json(event["details"])


@st.dialog("Work and history")
def show_work():
    review = st.session_state.review
    store = review.store
    st.text(f"{store.actor} · {store.role.capitalize()}  /  {review.queue.name}")
    try:
        work, history = st.tabs(["Shared queue", f"Pair {review.position+1} history"])
        with work:
            if store.role == "solo":
                st.write("This database is in solo mode. To enable team review, create "
                         "a supervisor and reviewer from the application directory.")
                st.code("python -m review.accounts supervisor lead\n"
                        "python -m review.accounts reviewer alex")
                st.caption("See the README for setup and upgrade instructions.")
            elif store.role == "supervisor":
                _workload(review)
            else:
                pending = sorted(review.available_positions())
                scope = " in this selection" if review.filters else ""
                st.write(f"Available for review · {len(pending):,} of {len(review.positions):,}{scope}")
                if pending:
                    pos = st.selectbox("Available pair", pending, format_func=lambda i: str(i+1))
                    if st.button("Open pair", type="primary"):
                        review.act("go_to", pair_number=pos + 1)
                        st.rerun()
                st.caption("Next available skips completed pairs and locks held by other sessions.")
        with history:
            _history(review)
        if store.role != "solo":
            st.caption("Your last shared queue reopens at sign-in. Clear the selection to "
                       "choose a queue next time. This leaves all team data intact.")
            if st.button("Clear queue selection"):
                forget_choice(store)
                _finish(review, "Next sign-in will show the queue list")
            if has_import(store):
                st.caption("An older private upload is still stored for your account. "
                           "Removing it leaves shared queues and reviews intact.")
                if st.button("Remove private upload"):
                    forget(store)
                    _finish(review, "Removed your private upload")
            sign_out(store)
    except WorkError as error:
        st.error(str(error))
    except DatabaseError:
        st.error("Database unavailable. Close this dialog and retry.")


@st.dialog("Supervisor decision")
def supervisor_decision():
    review = st.session_state.review
    pair = review.pair
    if review.store.role != "supervisor" or not pair.original:
        st.warning("Select a reviewed pair as a supervisor.")
        return
    st.subheader(f"Pair {review.position + 1}")
    for actor, decision in [(pair.reviewer, pair.original), (pair.supervisor, pair.final)]:
        if decision:
            label = LABELS.get(decision.determination, "No determination")
            st.text(f"{actor} · {label}" + (" + cleanup" if decision.cleanup else ""))
            if decision.comment:
                st.text(decision.comment)
    with st.form(f"final_{review.queue.key}_{review.position}_{pair.version}"):
        if pair.final:
            st.caption("Reopening restores the original review and keeps the final decision in history.")
        else:
            result = st.radio("Final decision", ["Match", "Non-match"], index=None, horizontal=True)
            cleanup = st.checkbox("Manual cleanup required", value=pair.original.cleanup)
        reason = st.text_area("Reason (required)")
        if st.form_submit_button("Reopen pair" if pair.final else "Save final decision", type="primary"):
            try:
                key, pos = review.queue.key, review.position
                if pair.final:
                    review.store.reopen(key, pos, reason, pair.version)
                    _finish(review, f"Reopened pair {pos+1}")
                else:
                    determination = {"Match": "match", "Non-match": "non_match"}.get(result)
                    review.store.adjudicate(key, pos, Decision(determination, cleanup, reason),
                                            pair.version)
                    _finish(review, f"Final decision saved for pair {pos+1}")
            except WorkError as error:
                st.error(str(error))
            except DatabaseError:
                st.error("Database unavailable. Close this dialog and retry.")
