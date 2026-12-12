"""Run with python -m streamlit run app.py from clerical_review/."""
import os
from pathlib import Path

import streamlit as st

from review.demo import demo_queue
from review.ingest import ImportProblem, inspect_file, load_queue
from review.store import SQLiteStore
from review.ui import render
from review.workflow import Review

DEFAULT_DB = Path(__file__).parent / "local" / "decisions.sqlite3"


def open_queue(queue):
    state = st.session_state
    state.review = Review(queue, state.store)
    state.drafts = {}
    state.only_changes = False


@st.dialog("Import predictions")
def import_file():
    st.write("Choose a UTF-8 CSV or Parquet file with paired fields such as "
             "`surname_l` and `surname_r`. Reopen the same file to resume saved decisions.")
    file = st.file_uploader("Prediction file", type=["csv", "parquet"])
    if file is not None:
        raw = file.getvalue()
        try:
            schema = inspect_file(file.name, raw)
            st.markdown("**Record identifiers**")
            st.caption("Selected keys appear first without comparison highlighting and are "
                       "included in the CSV export. The two sides can use different column names.")
            selected = []
            for side, label in (("l", "Left (_l)"), ("r", "Right (_r)")):
                options = schema.options(side)
                selected.extend(st.multiselect(
                    label, options, default=[col for col in schema.defaults if col in options],
                    key=f"ids_{file.file_id}_{side}", placeholder="Select identifiers (optional)",
                ))
            st.caption("Switching queues discards unsaved comment drafts.")
            if st.button("Open queue", type="primary"):
                open_queue(load_queue(file.name, raw, tuple(selected)))
                st.rerun()
        except ImportProblem as error:
            st.error(str(error))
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
    open_queue(demo_queue())
render()
modal = state.pop("modal", None)
if modal == "import":
    import_file()
elif modal == "export":
    export_file()
