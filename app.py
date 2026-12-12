"""Run with python -m streamlit run app.py from clerical_review/."""
import os
from pathlib import Path

import streamlit as st

from review.demo import demo_csv
from review.ingest import ImportProblem, load_queue
from review.store import SQLiteStore
from review.ui import render
from review.workflow import Review

DEFAULT_DB = Path(__file__).parent / "local" / "decisions.sqlite3"
DEMO = "Synthetic demo.csv"


def open_queue(name, content):
    queue = load_queue(name, content)
    state = st.session_state
    state.review = Review(queue, state.store)
    state.drafts = {}
    state.only_changes = False


@st.dialog("Import predictions")
def import_file():
    st.write("Choose a UTF-8 CSV or Parquet file with paired fields such as "
             "`surname_l` and `surname_r`. Reopen the same file to resume saved decisions.")
    file = st.file_uploader("Prediction file", type=["csv", "parquet"])
    st.caption("Switching queues discards unsaved comment drafts.")
    if st.button("Open queue", type="primary", disabled=file is None):
        try:
            open_queue(file.name, file.getvalue())
        except ImportProblem as error:
            st.error(str(error))
        else:
            st.rerun()
    if st.button("Load synthetic demo"):
        open_queue(DEMO, demo_csv())
        st.rerun()


@st.dialog("Export decisions")
def export_file():
    review = st.session_state.review
    st.write(f"Export {len(review.reviewed):,} reviewed pairs with their identifiers, "
             "match decisions, cleanup flags and comments.")
    st.caption("The original file order determines pair numbers. Import CSV cells as text "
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
if "review" not in state:
    state.store = SQLiteStore(Path(os.environ.get("REVIEW_DB", DEFAULT_DB)).expanduser())
    open_queue(DEMO, demo_csv())
render()
modal = state.pop("modal", None)
if modal == "import":
    import_file()
elif modal == "export":
    export_file()
