"""Queue selection and supervisor publication, separate from pair review."""
from sqlite3 import Error as DatabaseError

import streamlit as st

from .database import WorkError
from .demo import cluster_demo, demo_queue
from .imports import has_import
from .ingest import CLUSTER_COLUMNS, ImportProblem, inspect_file, load_queue
from .library import catalog, last_shared, open_shared, publish
from .ui import remember_picker
from .work_ui import sign_out
from .workflow import Review


def open_queue(queue):
    """Start a fresh review of the selected dataset and clear only this tab's drafts."""
    state = st.session_state
    state.review = Review(queue, state.store)
    state.drafts = {}
    state.only_changes = False


def _upload(store):
    """Share the same schema checks and identifier controls for solo and team imports."""
    shared = store.role == "supervisor"
    if not shared and store.role != "solo":
        raise WorkError("Only a supervisor can publish a queue.")
    st.write("Upload CSV or Parquet prediction pairs, or a cluster table with "
             "`cluster_id` and one row per record.")
    if shared:
        st.caption("All signed-in users in this workspace can open the queue and export decisions. "
                   "Choose a distinct name for each version.")
    file = st.file_uploader("Prediction file", type=["csv", "parquet"])
    if file is not None:
        raw = file.getvalue()
        try:
            schema = inspect_file(file.name, raw)
            if shared:
                title = st.text_input("Queue name", value=file.name, max_chars=100,
                                      key=f"title_{file.file_id}")
            st.markdown("**Record identifiers**")
            st.caption("Selected keys appear first without comparison highlighting and are "
                       "included in the CSV export. The two sides can use different column names.")
            if schema.member_file:
                st.info("Cluster members detected. The first record in each cluster is paired "
                        "with each additional member. Singletons and blank cluster IDs are skipped.")
                keys = st.multiselect(
                    "Record identifiers", [c[:-2] for c in schema.options("l")],
                    default=[c[:-2] for c in schema.defaults if c.endswith("_l")],
                    key=f"member_ids_{file.file_id}",
                )
                selected = [f"{key}_{side}" for key in keys for side in "lr"]
            else:
                selected = []
                for side, label in (("l", "Left (_l)"), ("r", "Right (_r)")):
                    options = schema.options(side)
                    selected.extend(st.multiselect(
                        label, options, default=[col for col in schema.defaults if col in options],
                        key=f"ids_{file.file_id}_{side}", placeholder="Select identifiers (optional)",
                    ))
                if any(col in schema.header for col in CLUSTER_COLUMNS):
                    st.caption("Cluster IDs detected. Select stable identifiers on both sides "
                               "to group repeated appearances of the same record.")
            st.caption("Switching queues discards unsaved comment drafts.")
            if st.button("Publish queue" if shared else "Open queue", type="primary"):
                if shared:
                    queue = publish(store, title, file.name, raw, tuple(selected))
                else:
                    queue = load_queue(file.name, raw, tuple(selected))
                open_queue(queue)
                st.rerun()
        except ImportProblem as error:
            st.error(str(error))


def _demos():
    """Allow practice without replacing a remembered queue."""
    if st.button("Load cluster demo"):
        open_queue(cluster_demo())
        st.rerun()
    if st.button("Load synthetic demo"):
        open_queue(demo_queue())
        st.rerun()


def _shared(store):
    """List only supervisor publications. The file and keys are fixed for every reviewer."""
    queues = {item["dataset"]: item for item in catalog(store)}
    if queues:
        current = st.session_state.get("review")
        key = st.selectbox("Choose a queue", list(queues),
                           format_func=lambda k: queues[k]["title"],
                           index=0 if len(queues) == 1 else None,
                           placeholder="Search by queue name")
        if key:
            item = queues[key]
            count, total = item["reviewed"], item["pair_count"]
            st.progress(count / total, text=f"{count:,} of {total:,} pairs reviewed")
            date = item["published_at"][:10]
            st.text(f"Published by {item['publisher']} · {date} · {total-count:,} remaining")
            if current and current.queue.key == key:
                st.caption("You have this queue open.")
            else:
                if current:
                    st.caption("Switching queues releases your lock and clears unsaved drafts.")
                if st.button("Open queue", type="primary", key=f"open_{key}"):
                    open_queue(open_shared(store, key))
                    st.rerun()
    elif store.role == "reviewer":
        st.info("No shared queues yet. Ask a supervisor to publish a file, then refresh the list.")
    # A button click reruns the picker and reloads the catalog.
    st.button("Refresh list", type="tertiary")
    if store.role == "supervisor":
        with st.expander("Publish a queue", expanded=not queues):
            _upload(store)
    with st.expander("Practice with synthetic data"):
        _demos()


def _picker(store):
    """Keep storage and import errors in the picker so the current desk stays usable."""
    try:
        if store.role == "solo":
            _upload(store)
            _demos()
        else:
            _shared(store)
    except (WorkError, ImportProblem) as error:
        st.error(str(error))
    except DatabaseError:
        st.error("Could not open the dataset. Check database storage and retry.")


@st.dialog("Import predictions")
def import_file():
    """Open the solo import dialog."""
    _picker(st.session_state.store)


@st.dialog("Shared queues")
def choose_queue():
    """Switch team queues without leaving the review desk."""
    _picker(st.session_state.store)


def start_queue():
    """Resume a team selection or show a signed-in picker without claiming a demo pair."""
    state = st.session_state
    store = state.store
    if "review" in state:
        return
    if store.role == "solo":
        open_queue(demo_queue())
        return
    if "checked_selection" not in state:
        state.checked_selection = True
        try:
            queue = last_shared(store)
            if queue is not None:
                open_queue(queue)
                return
        except (ImportProblem, WorkError) as error:
            state.selection_error = str(error)
        except DatabaseError:
            state.selection_error = "Could not restore your last queue. Try opening it below."
    remember_picker()
    with st.container(horizontal_alignment="center"):
        st.space("large")
        with st.container(width=640, border=True):
            st.subheader("Pairwise · Shared queues")
            st.text(f"{store.actor} · {store.role.capitalize()}")
            if state.get("selection_error"):
                st.warning(state.selection_error)
            if has_import(store):
                st.info("Your previous private upload remains private. A supervisor must "
                        "publish the original file to continue its reviews here.")
            _picker(store)
            sign_out(store)
    st.stop()
