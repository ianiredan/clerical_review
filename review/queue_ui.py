"""Queue selection and supervisor publication, separate from pair review."""
from sqlite3 import Error as DatabaseError

import streamlit as st

from .database import WorkError, current_publication
from .demo import cluster_demo, demo_queue
from .imports import has_import
from .ingest import CLUSTER_COLUMNS, ImportProblem, inspect_file, load_queue
from .library import (catalog, delete_queue, edit_queue, last_shared, open_shared, publish,
                      queue_settings)
from .ui import remember_picker
from .work_ui import sign_out
from .workflow import Review


def open_queue(queue):
    """Start a fresh review of the selected dataset and clear only this tab's drafts."""
    state = st.session_state
    state.review = Review(queue, state.store)
    state.pop("maintenance", None)
    state.pop("selection_error", None)
    state.drafts = {}
    state.only_changes = False


def _identifiers(schema, defaults, prefix):
    """Reuse the same ID choices for publication, private imports and maintenance."""
    st.markdown("**Record identifiers**")
    st.caption("Selected keys appear first without highlighting and are included in exports.")
    if schema.member_file:
        st.info("Cluster members detected. The first record in each cluster is paired "
                "with each additional member. Singletons and blank cluster IDs are skipped.")
        keys = st.multiselect(
            "Record identifiers", [c[:-2] for c in schema.options("l")],
            default=[c[:-2] for c in defaults if c.endswith("_l")],
            key=f"member_ids_{prefix}",
        )
        selected = [f"{key}_{side}" for key in keys for side in "lr"]
    else:
        selected = []
        for container, side in zip(st.columns(2), "lr"):
            options = schema.options(side)
            label = "Left (_l)" if side == "l" else "Right (_r)"
            selected.extend(container.multiselect(
                label, options, default=[col for col in defaults if col in options],
                key=f"ids_{prefix}_{side}", placeholder="Select IDs (optional)",
            ))
        if any(col in schema.header for col in CLUSTER_COLUMNS):
            st.caption("Cluster IDs detected. Select stable identifiers on both sides "
                       "to group repeated appearances of the same record.")
    return tuple(selected)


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
            selected = _identifiers(schema, schema.defaults, file.file_id)
            st.caption("Switching queues discards unsaved comment drafts.")
            if st.button("Publish queue" if shared else "Open queue", type="primary"):
                if shared:
                    queue = publish(store, title, file.name, raw, selected)
                else:
                    queue = load_queue(file.name, raw, selected)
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


def _cancel():
    """Close the editor without submitting any changes."""
    st.session_state.pop("maintenance", None)


def _finished(message):
    """Let the desk or picker show the result after a full rerun."""
    _cancel()
    st.session_state.queue_notice = message
    st.rerun()


def _edit(store, settings, prefix):
    """Collect display labels by field stem so paired columns share one heading."""
    st.markdown("**Edit queue**")
    title = st.text_input("Queue name", settings.title, max_chars=100, key=f"{prefix}_title")
    selected = _identifiers(settings.schema, settings.identifiers, prefix)
    labels = {}
    if selected:
        st.markdown("**ID labels**")
        st.caption("Labels appear in pairs and clusters. Leave blank for the default. "
                   "CSV headers stay unchanged.")
        stems = list(dict.fromkeys(col[:-2] for col in selected))
        for offset in range(0, len(stems), 2):
            for box, stem in zip(st.columns(min(2, len(stems))), stems[offset:offset+2]):
                labels[stem] = box.text_input(f"Label for {stem}", settings.labels.get(stem, ""),
                                               max_chars=80, key=f"{prefix}_label_{stem}")
    st.caption("Key changes can affect cluster grouping for everyone. "
               "Saved decisions stay with their pairs.")
    with st.container(horizontal=True):
        save = st.button("Save changes", type="primary", key=f"{prefix}_save")
        st.button("Cancel", on_click=_cancel)
    if save:
        edit_queue(store, settings.dataset, settings.version, title, selected, labels)
        _finished("Queue settings saved")


def _delete(store, item, prefix):
    """Require the selected queue's exact name before withdrawing its uploaded file."""
    st.markdown("**Delete queue**")
    st.warning("Everyone loses access to this queue. Deletion removes its shared upload, "
               "locks and unsaved drafts. Saved decisions, comments and audit history remain. "
               "Republish the identical file to resume reviews.")
    st.text(f"Active locks · {item['locks']}     Saved pairs · {item['reviewed']:,}")
    st.text(item["title"])
    confirmation = st.text_input("Type the queue name to confirm", key=f"{prefix}_confirm")
    with st.container(horizontal=True):
        remove = st.button("Confirm deletion", disabled=confirmation != item["title"],
                           key=f"{prefix}_remove", type="primary")
        st.button("Cancel", on_click=_cancel)
    if remove:
        delete_queue(store, item["dataset"], item["version"], confirmation)
        _finished("Queue deleted. Saved decisions and audit history retained.")


def _maintenance(store, item):
    """Bind actions to a single published version, even across dialog reruns."""
    state = st.session_state
    dataset, version = item["dataset"], item["version"]
    prefix = f"manage_{dataset}_{version}"
    if "maintenance" in state and state.maintenance[0] != prefix:
        _cancel()
        st.info("Queue selection or settings changed. Check the details before editing.")
    if "maintenance" not in state:
        actions = st.empty()
        with actions.container(horizontal=True):
            if st.button("Edit queue", key=f"{prefix}_edit", icon=":material/edit:"):
                state.maintenance = (prefix, queue_settings(store, dataset, version))
            if st.button("Delete queue", key=f"{prefix}_delete", icon=":material/delete:"):
                state.maintenance = (prefix, None)
        if "maintenance" in state:
            actions.empty()
    if "maintenance" in state:
        with st.container(border=True):
            settings = state.maintenance[1]
            if settings:
                _edit(store, settings, prefix)
            else:
                _delete(store, item, prefix)


def _shared(store):
    """List shared publications and expose maintenance only to supervisors."""
    queues = {item["dataset"]: item for item in catalog(store)}
    if queues:
        current = st.session_state.get("review")
        active = current.queue.key if current else None
        default = list(queues).index(active) if active in queues else (0 if len(queues) == 1 else None)
        key = st.selectbox("Choose a queue", list(queues),
                           format_func=lambda k: queues[k]["title"],
                           index=default, on_change=_cancel,
                           placeholder="Search by queue name")
        if key:
            item = queues[key]
            summary = st.empty()
            with summary.container():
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
            if store.role == "supervisor":
                _maintenance(store, item)
                if "maintenance" in st.session_state:
                    summary.empty()
                    return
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


@st.dialog("Shared queues", width=680)
def choose_queue():
    """Switch team queues without leaving the review desk."""
    _picker(st.session_state.store)


def start_queue():
    """Resume a team selection or show a signed-in picker without claiming a demo pair."""
    state = st.session_state
    store = state.store
    notice = state.pop("queue_notice", "")
    if "review" in state:
        review = state.review
        try:
            if review.queue.publication is not None:
                with store.access() as db:
                    version = current_publication(db, review.queue)
                if version is None:
                    raise WorkError("This queue was deleted. Choose another queue.")
                if version != review.queue.publication:
                    # Preserve the pair, filters, lock and drafts when only settings change.
                    state.pop("modal", None)
                    review.update_settings(open_shared(store, review.queue.key, remember=False))
                    review.notice = "Queue settings changed. Check this pair before continuing."
            if notice:
                review.notice = notice
            return
        except (WorkError, ImportProblem) as error:
            state.checked_selection = True
            for field in ("review", "drafts", "modal", "maintenance"):
                state.pop(field, None)
            if not notice:
                state.selection_error = str(error)
        except DatabaseError:
            st.error("Could not check queue settings. Refresh the page to retry.")
            st.stop()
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
            if notice:
                st.success(notice)
            if state.get("selection_error"):
                st.warning(state.selection_error)
            if has_import(store):
                st.info("Your previous private upload remains private. A supervisor must "
                        "publish the original file to continue its reviews here.")
            _picker(store)
            sign_out(store)
    st.stop()
