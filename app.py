"""Run with python -m streamlit run app.py from clerical_review/."""

from sqlite3 import Error as DatabaseError

import streamlit as st

from review.cluster_ui import show_cluster
from review.database import database_path
from review.demo import cluster_demo, demo_queue
from review.fields import DEFAULT
from review.ingest import CLUSTER_COLUMNS, ImportProblem, inspect_file, load_queue
from review.imports import recall, remember
from review.ui import render, start_session
from review.work_ui import require_login, show_work, supervisor_decision
from review.workflow import Review


def open_queue(queue):
    state = st.session_state
    state.review = Review(queue, state.store)
    state.drafts = {}
    state.only_changes = False


@st.dialog("Import predictions")
def import_file():
    state = st.session_state
    st.write("Upload CSV or Parquet prediction pairs, or a cluster table with "
             "`cluster_id` and one row per record. Reopen identical files to resume.")
    file = st.file_uploader("Prediction file", type=["csv", "parquet"])
    if file is not None:
        raw = file.getvalue()
        try:
            schema = inspect_file(file.name, raw)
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
            if state.store.role != "solo":
                st.caption("Your account remembers one encrypted file and its identifier choices "
                           "for next sign-in. Use Work → Forget dataset to remove the saved copy.")
            if st.button("Open queue", type="primary"):
                queue = load_queue(file.name, raw, tuple(selected))
                if state.store.role != "solo":
                    remember(state.store, file.name, raw, tuple(selected))
                open_queue(queue)
                st.rerun()
        except DatabaseError:
            st.error("Could not open the dataset. Check database storage and retry.")
        except ImportProblem as error:
            st.error(str(error))
    if st.button("Load cluster demo"):
        open_queue(cluster_demo())
        st.rerun()
    if st.button("Load synthetic demo"):
        open_queue(demo_queue())
        st.rerun()


@st.dialog("Export decisions")
def export_file():
    review = st.session_state.review
    st.write(f"Export {len(review.reviewed):,} reviewed pairs with match decisions, "
             "cleanup flags and comments.")
    if review.queue.identifiers:
        st.text("Included identifiers · " + ", ".join(review.queue.identifiers))
    else:
        st.caption("No record identifiers selected. Use the pair number to link back to the file.")
    if review.queue.cluster_columns:
        st.text("Cluster columns · " + ", ".join(review.queue.cluster_columns))
    st.caption("Pair numbers follow the review queue. Import CSV cells as text "
               "in spreadsheet software to preserve identifiers and avoid formula evaluation.")
    st.download_button("Download CSV", review.export_csv(),
                       file_name=f"decisions-{review.queue.key[:10]}.csv",
                       mime="text/csv", type="primary", on_click="ignore")


st.set_page_config(page_title="Pairwise · Clerical review", layout="wide")
st.html("""<style>
[data-testid="stHeader"] {display:none}
[data-testid="stAppViewContainer"], [data-testid="stApp"] {background:#f4f6f9}
[data-testid="stMainBlockContainer"] {padding:0!important; max-width:none!important}
</style>""")
state = st.session_state
start_session(database_path())
require_login(state.store)
if "review" not in state:
    queue = None
    if state.store.role != "solo":
        try:
            queue = recall(state.store)
        except ImportProblem as error:
            st.warning(str(error))
    open_queue(queue if queue is not None else demo_queue())
render()
modal = state.pop("modal", None)
if modal == "work":
    show_work()
elif modal == "supervise":
    supervisor_decision()
elif modal == "import":
    import_file()
elif modal == "export":
    export_file()
elif modal == "cluster":
    profile = state.get("field_profile", DEFAULT)
    cluster = state.review.membership.cluster(state.cluster_label, profile)
    show_cluster(cluster, profile, state.review.preview_cluster(cluster))
