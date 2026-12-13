"""One encrypted original import per authenticated account, independent of decisions."""
import json
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .database import WorkError
from .ingest import ImportProblem, load_queue


def remember(store, name: str, raw: bytes, identifiers: tuple[str, ...]):
    """Keep the original bytes so the file digest and CSV/Parquet representations survive."""
    if not store.import_key:
        raise WorkError("Sign in to remember an import.")
    metadata = json.dumps([name, identifiers]).encode()
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(store.import_key).encrypt(
        nonce, metadata + b"\n" + raw, store.actor.encode()
    )
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("""INSERT INTO last_imports(actor, payload) VALUES (?, ?)
                      ON CONFLICT(actor) DO UPDATE SET payload=excluded.payload""",
                   (store.actor, nonce + encrypted))


def recall(store):
    with store.access("reviewer", "supervisor") as db:
        row = db.execute("SELECT payload FROM last_imports WHERE actor=?", (store.actor,)).fetchone()
    if not row:
        return None
    payload = row["payload"]
    try:
        plaintext = AESGCM(store.import_key).decrypt(
            payload[:12], payload[12:], store.actor.encode()
        )
        metadata, raw = plaintext.split(b"\n", 1)
        name, identifiers = json.loads(metadata)
        return load_queue(name, raw, tuple(identifiers))
    except (InvalidTag, ValueError, TypeError, ImportProblem) as error:
        raise ImportProblem("Could not restore your last dataset. Use Import to reopen the "
                            "original file. Your saved reviews are still in the database.") from error


def has_import(store):
    with store.access("reviewer", "supervisor") as db:
        return bool(db.execute("SELECT 1 FROM last_imports WHERE actor=?", (store.actor,)).fetchone())


def forget(store):
    with store.access("reviewer", "supervisor", write=True) as db:
        db.execute("DELETE FROM last_imports WHERE actor=?", (store.actor,))
