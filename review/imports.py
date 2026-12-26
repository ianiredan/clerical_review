"""Encrypted source files and compatibility with legacy per-account uploads."""
from dataclasses import replace
import json
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .database import WorkError
from .ingest import ImportProblem, load_queue


def seal_upload(key: bytes, identity: str, name: str, raw: bytes, identifiers: tuple[str, ...],
                labels: dict[str, str] | None = None) -> bytes:
    """Bind the original bytes and parsing choices to their account or queue digest."""
    metadata = json.dumps([name, identifiers, labels] if labels else [name, identifiers]).encode()
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, metadata + b"\n" + raw, identity.encode())


def unpack_upload(key: bytes, identity: str, payload: bytes):
    """Authenticate the complete upload before inspecting its filename or source rows."""
    plaintext = AESGCM(key).decrypt(payload[:12], payload[12:], identity.encode())
    metadata, raw = plaintext.split(b"\n", 1)
    # Legacy shared queues and private uploads only stored the first two entries.
    name, identifiers, *extra = json.loads(metadata)
    return name, raw, tuple(identifiers), extra[0] if extra else {}


def read_upload(key: bytes, identity: str, payload: bytes):
    """Apply the saved ID selection and display labels to the original file."""
    name, raw, identifiers, labels = unpack_upload(key, identity, payload)
    return replace(load_queue(name, raw, identifiers), id_labels=labels)


def remember(store, name: str, raw: bytes, identifiers: tuple[str, ...]):
    """Keep the original bytes so the file digest and CSV/Parquet representations survive."""
    if not store.import_key:
        raise WorkError("Sign in to remember an import.")
    payload = seal_upload(store.import_key, store.actor, name, raw, identifiers)
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("""INSERT INTO last_imports(actor, payload) VALUES (?, ?)
                      ON CONFLICT(actor) DO UPDATE SET payload=excluded.payload""",
                   (store.actor, payload))


def recall(store):
    """Read a legacy upload for its owner without publishing it."""
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT payload FROM last_imports WHERE actor=?", (store.actor,)).fetchone()
    if not row:
        return None
    try:
        return read_upload(store.import_key, store.actor, row["payload"])
    except (InvalidTag, ValueError, TypeError, ImportProblem) as error:
        raise ImportProblem("Could not restore your last dataset. Use Import to reopen the "
                            "original file. Your saved reviews are still in the database.") from error


def has_import(store):
    """Check for an older private copy without decrypting source rows."""
    with store.access("reviewer", "supervisor") as db:
        return bool(db.execute("SELECT 1 FROM last_imports WHERE actor=?", (store.actor,)).fetchone())


def forget(store):
    """Remove only this user’s private upload, preserving all review history."""
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("DELETE FROM last_imports WHERE actor=?", (store.actor,))
