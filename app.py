"""Run with python -m streamlit run app.py from clerical_review/."""

import streamlit as st

from review.cluster_ui import show_cluster
from review.database import QueueChanged, database_path
from review.fields import DEFAULT
from review.queue_ui import choose_queue, import_file, start_queue
from review.ui import comparison_filters, render, start_session
from review.work_ui import require_login, show_work, supervisor_decision


@st.dialog("Export decisions")
def export_file():
    review = st.session_state.review
    st.write(f"Export {len(review.reviewed):,} reviewed pairs with match decisions, "
             "cleanup flags and comments.")
    if review.filters:
        st.caption("Export includes all reviewed pairs in the file, including those outside your filters.")
    if review.queue.identifiers:
        st.text("Included identifiers · " + ", ".join(review.queue.identifiers))
    else:
        st.caption("No record identifiers selected. Use the pair number to link back to the file.")
    if review.queue.cluster_columns:
        st.text("Cluster columns · " + ", ".join(review.queue.cluster_columns))
    st.caption("Pair numbers follow the review queue. Import CSV cells as text "
               "in spreadsheet software to preserve identifiers and avoid formula evaluation.")
    try:
        data = review.export_csv()
    except QueueChanged:
        st.rerun()
    st.download_button("Download CSV", data,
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
start_queue()
render()
modal = state.pop("modal", None)
if modal == "filters":
    comparison_filters()
elif modal == "work":
    show_work()
elif modal == "supervise":
    supervisor_decision()
elif modal == "import":
    if state.store.role == "solo":
        import_file()
    else:
        choose_queue()
elif modal == "export":
    export_file()
elif modal == "cluster":
    profile = state.get("field_profile", DEFAULT)
    cluster = state.review.membership.cluster(state.cluster_label, profile)
    show_cluster(cluster, profile, state.review.preview_cluster(cluster))
