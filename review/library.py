"""Team queues share one encrypted source and one identifier selection per file."""
from dataclasses import dataclass, replace
from hashlib import sha256
import os
import secrets

from cryptography.exceptions import InvalidTag

from .database import WorkError, check_publication, publication_version
from .imports import read_upload, seal_upload, unpack_upload
from .ingest import ImportProblem, PredictionSchema, Queue, inspect_file, load_queue

_KEY_ERROR = "Shared queue key unavailable. Ask the server operator to restore the workspace key."


def _key(store, db, *, publishing=False) -> bytes:
    """Create the workspace key on first publication, never to replace a missing key."""
    path = store.path.with_name(store.path.name + ".queues.key")
    known = db.execute("SELECT key_digest FROM shared_queues LIMIT 1").fetchone()
    try:
        if publishing and not known and not path.exists():
            # The publication write transaction serializes first use across app sessions.
            with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
                f.write(secrets.token_bytes(32))
        key = path.read_bytes()
    except OSError as error:
        raise WorkError(_KEY_ERROR) from error
    if len(key) != 32 or (known and sha256(key).digest() != known[0]):
        raise WorkError(_KEY_ERROR)
    return key


def catalog(store) -> list[dict]:
    """List published queues and current team progress without fetching any uploads."""
    with store.access("reviewer", "supervisor") as db:
        return [dict(row) for row in db.execute("""
            SELECT q.dataset, q.title, q.publisher, q.published_at, q.pair_count,
                   coalesce((SELECT max(id) FROM audit_events
                             WHERE dataset=q.dataset AND position=-1), 0) AS version,
                   (SELECT count(*) FROM leases WHERE dataset=q.dataset AND expires>?) AS locks,
                   (SELECT count(DISTINCT position) FROM revisions
                    WHERE dataset=q.dataset AND undone_at IS NULL) AS reviewed
            FROM shared_queues q ORDER BY q.published_at DESC, q.title_key
        """, (store.clock(),))]


def _choose(db, actor, dataset):
    """Remember only the selected file digest, leaving other users' choices intact."""
    db.execute("""INSERT INTO queue_choices(actor, dataset) VALUES (?, ?)
                  ON CONFLICT(actor) DO UPDATE SET dataset=excluded.dataset""", (actor, dataset))


def _title(title):
    """Apply the same name rules to new and existing publications."""
    title = " ".join(title.split())
    if not 1 <= len(title) <= 100:
        raise WorkError("Enter a queue name of 1 to 100 characters.")
    return title


def _check_name(db, title, dataset):
    """Keep queue names unique, allowing a change in capitalization."""
    if db.execute("SELECT 1 FROM shared_queues WHERE title_key=? AND dataset<>?",
                  (title.casefold(), dataset)).fetchone():
        raise WorkError("That queue name is taken. Use a distinct name for this version.")


def publish(store, title: str, name: str, raw: bytes, identifiers: tuple[str, ...]) -> Queue:
    """Validate a supervisor's upload once and publish without replacing existing queues."""
    with store.access("supervisor"):
        title = _title(title)
    # Parse outside the write transaction so reviewers can keep saving during import.
    queue = load_queue(name, raw, identifiers)
    with store.access("supervisor", write=True) as db:
        existing = db.execute("SELECT title FROM shared_queues WHERE dataset=?",
                              (queue.key,)).fetchone()
        if existing:
            raise WorkError(f"This file is already published as {existing[0]}. Open that queue.")
        _check_name(db, title, queue.key)
        key = _key(store, db, publishing=True)
        payload = seal_upload(key, queue.key, name, raw, identifiers)
        db.execute("""INSERT INTO shared_queues
                      (dataset,title,title_key,publisher,pair_count,key_digest,payload)
                      VALUES (?,?,?,?,?,?,?)""",
                   (queue.key, title, title.casefold(), store.actor, len(queue),
                    sha256(key).digest(), payload))
        _choose(db, store.actor, queue.key)
        # Position -1 is a queue event and cannot change an individual pair's version.
        store.log(db, queue.key, -1, "queue_published", title=title, pairs=len(queue))
        version = publication_version(db, queue.key)
    store.publications[queue.key] = version
    return replace(queue, name=title, publication=version)


def open_shared(store, dataset: str, *, remember=True) -> Queue:
    """Restore the published bytes and keys, remembering a choice only after validation."""
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT * FROM shared_queues WHERE dataset=?", (dataset,)).fetchone()
        if not row:
            raise WorkError("Queue unavailable. Refresh the list and choose another queue.")
        version = publication_version(db, dataset)
        key = _key(store, db)
    try:
        queue = read_upload(key, dataset, row["payload"])
        if queue.key != dataset or len(queue) != row["pair_count"]:
            raise ValueError("Queue changed")
    except (InvalidTag, ValueError, TypeError) as error:
        raise ImportProblem("Cannot read this shared queue. Ask the supervisor to check the "
                            "workspace backup. Saved reviews are unchanged.") from error
    # Auto-resume must never undo a newer selection made in another tab.
    if remember:
        with store.access("reviewer", "supervisor", write=True) as db:
            check_publication(db, dataset, version)
            _choose(db, store.actor, dataset)
    store.publications[dataset] = version
    return replace(queue, name=row["title"], publication=version)


def last_shared(store) -> Queue | None:
    """Restore the account's selected team queue without consulting private uploads."""
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT dataset FROM queue_choices WHERE actor=?", (store.actor,)).fetchone()
    return open_shared(store, row[0], remember=False) if row else None


def forget_choice(store):
    """Return to the queue picker at the next sign-in without changing a shared file."""
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("DELETE FROM queue_choices WHERE actor=?", (store.actor,))


@dataclass(frozen=True)
class QueueSettings:
    """Keep only the schema and current settings in the supervisor's editor."""
    dataset: str
    version: int
    title: str
    schema: PredictionSchema
    identifiers: tuple[str, ...]
    labels: dict[str, str]


def _source(store, dataset, version):
    """Read an authenticated snapshot without holding the database during parsing."""
    with store.access("supervisor") as db:
        check_publication(db, dataset, version)
        row = db.execute("SELECT * FROM shared_queues WHERE dataset=?", (dataset,)).fetchone()
        key = _key(store, db)
    try:
        name, raw, identifiers, labels = unpack_upload(key, dataset, row["payload"])
        if sha256(raw).hexdigest() != dataset:
            raise ValueError("Unexpected file digest")
    except (InvalidTag, ValueError, TypeError) as error:
        raise ImportProblem("Cannot read this shared queue. Check the workspace backup.") from error
    return row, key, name, raw, identifiers, labels


def queue_settings(store, dataset: str, version: int) -> QueueSettings:
    """Include previously unselected columns, even if omitted from the review table."""
    row, _, name, raw, ids, labels = _source(store, dataset, version)
    return QueueSettings(dataset, version, row["title"], inspect_file(name, raw), ids, labels)


def edit_queue(store, dataset: str, version: int, title: str, identifiers: tuple[str, ...],
               labels: dict[str, str]):
    """Replace only the identifier settings and title, preserving file identity and reviews."""
    row, key, name, raw, old_ids, old_labels = _source(store, dataset, version)
    title = _title(title)
    queue = load_queue(name, raw, identifiers)
    if len(queue) != row["pair_count"]:
        raise WorkError("The number of pairs changed. Check the source file before editing.")
    stems = {col[:-2] for col in identifiers}
    if len(set(identifiers)) != len(identifiers) or (
        queue.member_file and len(identifiers) != len(stems) * 2
    ):
        raise WorkError("Choose each identifier once. Cluster members need the same keys on both sides.")
    labels = {stem: label.strip() for stem, label in labels.items() if label.strip()}
    if labels.keys() - stems or any(len(label) > 80 for label in labels.values()):
        raise WorkError("Use labels of up to 80 characters for selected identifiers only.")
    if (title, identifiers, labels) == (row["title"], old_ids, old_labels):
        raise WorkError("No changes to save.")
    payload = seal_upload(key, dataset, name, raw, identifiers, labels)
    with store.access("supervisor", write=True) as db:
        check_publication(db, dataset, version)
        _check_name(db, title, dataset)
        db.execute("UPDATE shared_queues SET title=?,title_key=?,payload=? WHERE dataset=?",
                   (title, title.casefold(), payload, dataset))
        store.log(db, dataset, -1, "queue_edited", previous_title=row["title"], title=title,
                  identifiers_changed=old_ids != identifiers, labels_changed=old_labels != labels)


def delete_queue(store, dataset: str, version: int, confirmation: str):
    """Withdraw a publication atomically. Saved decisions and audit events remain intact."""
    with store.access("supervisor", write=True) as db:
        check_publication(db, dataset, version)
        title = db.execute("SELECT title FROM shared_queues WHERE dataset=?", (dataset,)).fetchone()[0]
        if confirmation != title:
            raise WorkError("Type the exact queue name to confirm deletion.")
        locks = db.execute("SELECT position,owner FROM leases WHERE dataset=?", (dataset,)).fetchall()
        for lock in locks:
            store.log(db, dataset, lock["position"], "lock_released", owner=lock["owner"],
                      reason="queue_deleted")
        db.execute("DELETE FROM leases WHERE dataset=?", (dataset,))
        # Foreign keys also remove every account's remembered selection for this file.
        db.execute("DELETE FROM shared_queues WHERE dataset=?", (dataset,))
        store.log(db, dataset, -1, "queue_deleted", title=title, released=len(locks))
