"""Tab restoration, account isolation and encrypted imports using only invented files."""
from io import BytesIO

import pandas as pd
import pytest

from review.database import WorkError, create_account
from review.imports import forget, has_import, recall, remember
from review.ingest import ImportProblem, load_queue
from review.resume import TabSessions
from review.store import SQLiteStore
from review.workflow import Review

PASSWORD = "test password for synthetic trials"
RAW = (b"id_l,id_r,postal_l,postal_r,name_l,name_r\n"
       b"001,002,A,B,Amber,Amy\n003,004,C,D,Alex,Alix\n005,006,E,F,Lee,Li\n")
IDS = ("id_l", "postal_l", "postal_r")
FILE = "synthetic-pairs.csv"


@pytest.fixture
def accounts(tmp_path, monkeypatch):
    import hashlib

    def fast(password, salt):
        return hashlib.sha256(password.encode() + salt).digest()

    monkeypatch.setattr("review.database._digest", fast)
    path = tmp_path / "sessions.db"
    for actor, role in (("lead", "supervisor"), ("alex", "reviewer"), ("blair", "reviewer")):
        create_account(path, actor, role, PASSWORD)

    def login(actor="alex"):
        store = SQLiteStore(path)
        store.login(actor, PASSWORD)
        return store

    return login


def test_restore_encrypted_upload_across_logins(accounts):
    store = accounts()
    assert recall(store) is None
    remember(store, FILE, RAW, IDS)
    original = load_queue(FILE, RAW, IDS)
    review = Review(original, store)
    review.act("match")
    store.release()
    with store.connection() as db:
        payload = db.execute("SELECT payload FROM last_imports").fetchone()[0]
        assert b"Amber" not in payload and FILE.encode() not in payload
    other = accounts("blair")
    assert recall(other) is None
    assert recall(accounts("lead")) is None
    login = accounts()
    restored = recall(login)
    assert restored.key == original.key and restored.name == original.name
    assert restored.identifiers == IDS and restored.row(0)["id_l"] == "001"
    assert Review(restored, login).position == 1
    forget(login)
    assert not has_import(store)
    assert store.reviewed(original.key) == {0}


def test_replace_and_restore_cluster_parquet(accounts):
    store = accounts("lead")
    remember(store, FILE, RAW, ())
    frame = pd.DataFrame({"cluster_id": ["A", "A", "A"], "name": ["Al", "Alice", "Alix"],
                          "unique_id": ["001", "002", "003"]})
    output = BytesIO()
    frame.to_parquet(output, index=False)
    ids = ("unique_id_l", "unique_id_r")
    remember(store, "group.parquet", output.getvalue(), ids)
    restored = recall(accounts("lead"))
    assert restored.member_file and restored.identifiers == ids and len(restored) == 2
    assert restored.row(1)["unique_id_r"] == "003"
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM last_imports").fetchone()[0] == 1


def test_invalid_or_swapped_payload_fails_closed(accounts):
    store = accounts()
    remember(store, FILE, RAW, ())
    with store.connection(write=True) as db:
        db.execute("INSERT INTO last_imports SELECT 'blair',payload FROM last_imports")
        db.execute("UPDATE last_imports SET payload=x'00' WHERE actor='alex'")
    for account in ("alex", "blair"):
        with pytest.raises(ImportProblem, match="Could not restore"):
            recall(accounts(account))
    with pytest.raises(WorkError):
        recall(SQLiteStore(store.path))


def test_reload_transfers_lease_and_invalidates_old_connection(accounts):
    store = accounts()
    registry = TabSessions()
    review = Review(load_queue(FILE, RAW, IDS), store)
    review.act("go_to", pair_number=3)
    drafts = {0: (None, "draft", True)}
    token = registry.save(None, review, drafts, True)
    assert registry.take("invalid", SQLiteStore(store.path)) is None
    resumed = registry.take(token, SQLiteStore(store.path))
    assert resumed.review.position == 2 and resumed.review.editable
    assert resumed.only_changes and resumed.drafts == drafts
    assert resumed.review.store.actor == "alex"
    assert resumed.review.store.session == store.session
    assert registry.take(token, SQLiteStore(store.path)) is None
    with pytest.raises(WorkError):
        review.act("match")
    resumed.review.act("non_match")
    assert resumed.review.reviewed == {2}


def test_revocation_expiry_and_workspace_boundary(accounts, tmp_path):
    now = [0]
    registry = TabSessions(ttl=15, clock=lambda: now[0])
    store = accounts()
    review = Review(load_queue(FILE, RAW, IDS), store)

    def checkpoint():
        return registry.save(None, review, {}, False)

    token = checkpoint()
    registry.discard(token)
    assert registry.take(token, SQLiteStore(store.path)) is None
    token = checkpoint()
    now[0] += 15
    assert registry.take(token, SQLiteStore(store.path)) is None
    assert registry.take(checkpoint(), SQLiteStore(tmp_path / "different.db")) is None
    token = checkpoint()
    with store.connection(write=True) as db:
        db.execute("UPDATE accounts SET digest=x'0102' WHERE name='alex'")
    assert registry.take(token, SQLiteStore(store.path)) is None
    with pytest.raises(WorkError):
        store.reviewed(review.queue.key)


def test_solo_refresh_does_not_persist_an_import_or_bypass_team_activation(tmp_path):
    path = tmp_path / "solo.db"
    store = SQLiteStore(path)
    registry = TabSessions()
    review = Review(load_queue(FILE, RAW, IDS), store)
    review.act("skip")
    token = registry.save(None, review, {}, False)
    restored = registry.take(token, SQLiteStore(path))
    assert restored.review.position == 1 and restored.review.queue.identifiers == IDS
    with pytest.raises(WorkError):
        remember(restored.review.store, FILE, RAW, IDS)
    token = registry.save(None, restored.review, {}, False)
    create_account(path, "lead", "supervisor", PASSWORD)
    assert registry.take(token, SQLiteStore(path)) is None


def test_real_login_encrypts_and_restores_after_new_connection(tmp_path):
    path = tmp_path / "team.db"
    create_account(path, "lead", "supervisor", PASSWORD)
    first = SQLiteStore(path)
    first.login("lead", PASSWORD)
    with first.connection() as db:
        verifier = db.execute("SELECT digest FROM accounts").fetchone()[0]
    assert first.import_key != verifier
    remember(first, FILE, RAW, IDS)
    first.invalidate()
    with pytest.raises(WorkError):
        recall(first)
    second = SQLiteStore(path)
    second.login("lead", PASSWORD)
    assert recall(second).identifiers == IDS


def test_refresh_does_not_retake_a_lock_after_expiry(accounts):
    from review.store import LEASE_SECONDS

    registry = TabSessions()
    clock = [100]
    store = accounts()
    store.clock = lambda: clock[0]
    review = Review(load_queue(FILE, RAW, IDS), store)
    token = registry.save(None, review, {}, False)
    clock[0] += LEASE_SECONDS + 1
    other = accounts("blair")
    other.clock = store.clock
    assert other.open_pair(review.queue.key, 0).mine
    resumed = registry.take(token, SQLiteStore(store.path, clock=store.clock))
    assert resumed.review.pair.owner == "blair" and not resumed.review.editable
    with pytest.raises(WorkError):
        resumed.review.act("match")
