"""Team queues share one encrypted source and one identifier selection per file."""
from dataclasses import replace
from hashlib import sha256
import os
import secrets

from cryptography.exceptions import InvalidTag

from .database import WorkError
from .imports import read_upload, seal_upload
from .ingest import ImportProblem, Queue, load_queue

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
                   (SELECT count(DISTINCT position) FROM revisions
                    WHERE dataset=q.dataset AND undone_at IS NULL) AS reviewed
            FROM shared_queues q ORDER BY q.published_at DESC, q.title_key
        """)]


def _choose(db, actor, dataset):
    """Remember only the selected file digest, leaving other users' choices intact."""
    db.execute("""INSERT INTO queue_choices(actor, dataset) VALUES (?, ?)
                  ON CONFLICT(actor) DO UPDATE SET dataset=excluded.dataset""", (actor, dataset))


def publish(store, title: str, name: str, raw: bytes, identifiers: tuple[str, ...]) -> Queue:
    """Validate a supervisor's upload once and publish without replacing existing queues."""
    with store.access("supervisor"):
        title = " ".join(title.split())
        if not 1 <= len(title) <= 100:
            raise WorkError("Enter a queue name of 1 to 100 characters.")
    # Parse outside the write transaction so reviewers can keep saving during import.
    queue = load_queue(name, raw, identifiers)
    with store.access("supervisor", write=True) as db:
        existing = db.execute("SELECT title FROM shared_queues WHERE dataset=?",
                              (queue.key,)).fetchone()
        if existing:
            raise WorkError(f"This file is already published as {existing[0]}. Open that queue.")
        if db.execute("SELECT 1 FROM shared_queues WHERE title_key=?", (title.casefold(),)).fetchone():
            raise WorkError("That queue name is taken. Use a distinct name for this version.")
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
    return replace(queue, name=title)


def open_shared(store, dataset: str, *, remember=True) -> Queue:
    """Restore the published bytes and keys, remembering a choice only after validation."""
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT * FROM shared_queues WHERE dataset=?", (dataset,)).fetchone()
        if not row:
            raise WorkError("Queue unavailable. Refresh the list and choose another queue.")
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
            _choose(db, store.actor, dataset)
    return replace(queue, name=row["title"])


def last_shared(store) -> Queue | None:
    """Restore the account's selected team queue without consulting private uploads."""
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT dataset FROM queue_choices WHERE actor=?", (store.actor,)).fetchone()
    return open_shared(store, row[0], remember=False) if row else None


def forget_choice(store):
    """Return to the queue picker at the next sign-in without changing a shared file."""
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("DELETE FROM queue_choices WHERE actor=?", (store.actor,))
