"""Tab restoration, account isolation and encrypted imports using only invented files."""
from io import BytesIO

import pandas as pd
import pytest

from review.database import QueueChanged, WorkError, create_account
from review.imports import forget, has_import, recall, remember
from review.ingest import ImportProblem, load_queue
from review.library import (catalog, delete_queue, edit_queue, forget_choice, last_shared,
                            open_shared, publish, queue_settings)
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


def test_publication_is_restricted_and_never_shares_old_uploads(accounts):
    """A supervisor must explicitly publish, even when the reviewer knows the digest."""
    reviewer = accounts()
    remember(reviewer, FILE, RAW, IDS)
    lead = accounts("lead")
    assert not catalog(lead) and last_shared(reviewer) is None
    with pytest.raises(WorkError, match="role"):
        publish(reviewer, "Trial", FILE, RAW, IDS)
    with pytest.raises(WorkError, match="unavailable"):
        open_shared(lead, load_queue(FILE, RAW).key)
    with pytest.raises(WorkError):
        catalog(SQLiteStore(lead.path))
    assert not catalog(reviewer)
    assert recall(reviewer).identifiers == IDS


def test_published_file_shares_identity_history_locks_and_identifiers(accounts):
    """Reopen pre-upgrade work and share locks between independent reviewer sessions."""
    lead, alex, blair = accounts("lead"), accounts(), accounts("blair")
    original = Review(load_queue(FILE, RAW), alex)
    original.act("needs_review")
    alex.release()
    queue = publish(lead, "Winter trial", FILE, RAW, IDS)
    assert queue.key == original.queue.key
    assert Review(queue, lead).pending == {0}
    entry, = catalog(blair)
    assert entry["reviewed"] == 1 and entry["pair_count"] == 3 and entry["publisher"] == "lead"
    a = Review(open_shared(alex, queue.key), alex)
    b = Review(open_shared(blair, queue.key), blair)
    assert (a.position, b.position) == (1, 2) and a.editable and b.editable
    assert a.queue.identifiers == b.queue.identifiers == IDS
    assert a.queue.name == b.queue.name == "Winter trial"
    assert a.queue.row(0)["id_l"] == "001"
    assert lead.history(queue.key, -1)[0]["action"] == "queue_published"
    with lead.connection() as db:
        payload, = db.execute("SELECT payload FROM shared_queues").fetchone()
        assert b"Amber" not in payload and FILE.encode() not in payload
        assert db.execute("SELECT count(*) FROM last_imports").fetchone()[0] == 0


def test_duplicate_file_or_title_cannot_replace_queue(accounts):
    """Renaming identical bytes or changing bytes under an existing name must fail."""
    lead = accounts("lead")
    original = publish(lead, "Trial A", FILE, RAW, IDS)
    with pytest.raises(WorkError, match="already published"):
        publish(lead, "Trial B", "other.csv", RAW, ())
    with pytest.raises(WorkError, match="name is taken"):
        publish(lead, " trial   A ", FILE, RAW + b"\n", ())
    with pytest.raises(ImportProblem):
        publish(lead, "Trial C", FILE, RAW, ("bad_l",))
    assert len(catalog(lead)) == 1
    restored = last_shared(accounts("lead"))
    assert restored.key == original.key and restored.identifiers == IDS


def test_queue_choices_survive_login_and_switching_releases_old_lock(accounts):
    """Check that the new selection belongs to one account and carries its file format."""
    lead, alex, blair = accounts("lead"), accounts(), accounts("blair")
    first = publish(lead, "First", FILE, RAW, IDS)
    membership = pd.DataFrame({"cluster_id": ["A", "A", "A"], "id": ["01", "02", "03"]})
    second = publish(lead, "Second", "group.parquet", membership.to_parquet(index=False),
                     ("id_l", "id_r"))
    assert last_shared(alex) is None
    Review(open_shared(alex, first.key), alex)
    open_shared(blair, first.key)
    assert blair.inspect(first.key, 0).owner == "alex"
    Review(open_shared(alex, second.key), alex)
    assert blair.inspect(first.key, 0).owner is None
    restored = last_shared(accounts())
    assert restored.member_file and restored.row(1)["id_r"] == "03"
    assert restored.identifiers == ("id_l", "id_r")
    forget_choice(alex)
    assert last_shared(accounts()) is None
    assert last_shared(accounts("blair")).key == first.key
    assert len(catalog(alex)) == 2


def test_missing_workspace_key_and_damaged_upload_fail_safely(accounts):
    """A key loss must not generate a new key or replace a good selection."""
    lead, alex = accounts("lead"), accounts()
    first = publish(lead, "First", FILE, RAW, IDS)
    second = publish(lead, "Second", FILE, RAW + b"\n", ())
    open_shared(alex, first.key)
    with lead.connection(write=True) as db:
        db.execute("UPDATE shared_queues SET payload=x'00' WHERE dataset=?", (second.key,))
    with pytest.raises(ImportProblem, match="Cannot read"):
        open_shared(alex, second.key)
    assert last_shared(alex).key == first.key
    key_path = lead.path.with_name(lead.path.name + ".queues.key")
    key_path.rename(key_path.with_suffix(".bak"))
    with pytest.raises(WorkError, match="workspace key"):
        last_shared(alex)
    with pytest.raises(WorkError, match="workspace key"):
        publish(lead, "Third", FILE, RAW + b"\n\n", ())
    assert not key_path.exists()
    assert len(catalog(lead)) == 2


def test_reload_on_queue_picker_without_a_pair(accounts):
    """Refresh a signed-in picker without requiring a dummy queue or a lease."""
    registry = TabSessions()
    store = accounts()
    token = registry.save(None, None, {}, False, store=store)
    successor = SQLiteStore(store.path)
    tab = registry.take(token, successor)
    assert tab.review is None and successor.actor == "alex"
    assert store.role is None and last_shared(successor) is None


def test_racing_publications_share_one_audited_queue(accounts):
    """Two tabs uploading the same file must never create competing publications."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    leads = [accounts("lead"), accounts("lead")]
    barrier = Barrier(2)

    def attempt(index):
        barrier.wait(timeout=5)
        try:
            return publish(leads[index], f"Version {index}", FILE, RAW, IDS).key
        except WorkError as error:
            assert "already published" in str(error)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, (0, 1)))
    entry, = catalog(leads[0])
    assert results.count(None) == results.count(entry["dataset"]) == 1
    assert len(leads[0].history(entry["dataset"], -1)) == 1


def test_edit_ids_rebuilds_membership_and_keeps_decisions_and_locks(accounts):
    """Re-read unpaired keys from the original bytes without moving any reviews."""
    from review.ui import view

    lead, alex = accounts("lead"), accounts()
    raw = (b"cluster_id,registry_l,roll_r,name_l,name_r,gamma_name,gamma_name_label\n"
           b"A,001,002,Lee,Li,1,Similar\nA,001,003,Lee,Lia,1,Similar\n")
    q = publish(lead, "Original", FILE, raw, ())
    review = Review(open_shared(alex, q.key), alex)
    review.set_filters({"name": ("Similar",)})
    review.act("match", "Retain this", True)
    assert len(review.membership.cluster("A").members) == 4
    settings = queue_settings(lead, q.key, q.publication)
    assert "registry_l" in settings.schema.options("l")
    assert not settings.identifiers
    ids = ("registry_l", "roll_r")
    labels = {"registry": "Registry ID", "roll": "Roll ID"}
    edit_queue(lead, q.key, settings.version, " New  name ", ids, labels)
    with pytest.raises(QueueChanged):
        review.act("non_match")
    with pytest.raises(QueueChanged):
        review.export_csv()
    review.update_settings(last_shared(alex))
    assert review.position == 1 and review.editable and review.reviewed == {0}
    assert review.filters == {"name": ("Similar",)}
    assert review.queue.name == "New name" and review.queue.identifiers == ids
    cluster = review.membership.cluster("A")
    assert len(cluster.members) == 3 and cluster.fields[0].label == "Registry ID / Roll ID"
    field = view(review, {})["fields"][0]
    assert field["label"] == cluster.fields[0].label and field["status"] == "identifier"
    exported = pd.read_csv(BytesIO(review.export_csv()), dtype=str).iloc[0]
    assert exported["registry_l"] == "001" and exported["roll_r"] == "002"
    assert exported["comment"] == "Retain this" and exported["dataset_sha256"] == q.key
    assert lead.history(q.key, -1)[0]["action"] == "queue_edited"
    new = queue_settings(lead, q.key, catalog(lead)[0]["version"])
    assert new.labels == labels and new.identifiers == ids
    edit_queue(lead, q.key, new.version, new.title, (), {})
    assert not last_shared(lead).id_labels and not last_shared(lead).identifiers


def test_maintenance_requires_supervisor_and_rejects_stale_updates(accounts):
    """A stale edit or confirmation cannot affect another supervisor's version."""
    lead, other, reviewer = accounts("lead"), accounts("lead"), accounts()
    q = publish(lead, "Original", FILE, RAW, IDS)
    publish(lead, "Taken", FILE, RAW + b"\n", ())
    args = (q.key, q.publication)
    for command, payload in ((queue_settings, ()), (edit_queue, ("Test", (), {})),
                             (delete_queue, ("Original",))):
        with pytest.raises(WorkError, match="role"):
            command(reviewer, *args, *payload)
    for title, keys, labels in (("  ", IDS, {}), ("taken", IDS, {}), ("Original", IDS, {}),
                                ("Valid", IDS, {"name": "Wrong"}), ("Valid", IDS, {"id": "X"*81})):
        with pytest.raises(WorkError):
            edit_queue(lead, *args, title, keys, labels)
    with pytest.raises(ImportProblem):
        edit_queue(lead, *args, "Valid", ("missing_l",), {})
    with pytest.raises(WorkError, match="exact"):
        delete_queue(lead, *args, "original")
    assert len(lead.history(q.key, -1)) == 1
    edit_queue(other, *args, "Original", IDS, {"id": "Member ID"})
    with pytest.raises(QueueChanged):
        edit_queue(lead, *args, "Overwrite", IDS, {})
    with pytest.raises(QueueChanged):
        delete_queue(lead, *args, "Original")
    assert open_shared(lead, q.key).id_labels == {"id": "Member ID"}


def test_edit_member_parquet_identifiers_and_clear_label(accounts):
    """One heading applies to both sides of a cluster membership file."""
    from review.fields import FieldProfile
    lead = accounts("lead")
    frame = pd.DataFrame({"cluster_id": ["G", "G", "G"], "key": ["01", "02", "03"]})
    q = publish(lead, "Members", "members.parquet", frame.to_parquet(index=False), ())
    ids = ("key_l", "key_r")
    with pytest.raises(WorkError):
        edit_queue(lead, q.key, q.publication, q.name, ids[:1], {})
    edit_queue(lead, q.key, q.publication, q.name, ids, {"key": " Registry number "})
    review = Review(last_shared(lead), lead)
    profile = FieldProfile(labels={"key": "Default ID"})
    assert review.membership.cluster("G", profile).fields[0].label == "Registry number"
    assert review.queue.row(1)["key_r"] == "03"
    edit_queue(lead, q.key, review.queue.publication, q.name, ids, {"key": " "})
    review.update_settings(last_shared(lead))
    assert review.membership.cluster("G", profile).fields[0].label == "Default ID"


def test_delete_with_active_tabs_preserves_final_and_undo_history(accounts):
    """Delete one uploaded file and block stale claims, exports and batched actions."""
    from review.store import Decision

    lead, alex, blair = accounts("lead"), accounts(), accounts("blair")
    q = publish(lead, "First", FILE, RAW, IDS)
    review = Review(open_shared(alex, q.key), alex)
    review.act("needs_review", "Check")
    lead.adjudicate(q.key, 0, Decision("match", False, "Confirmed"), lead.inspect(q.key, 0).version)
    registry = TabSessions()
    token = registry.save(None, review, {1: (None, "draft", False)}, True)
    other = publish(lead, "Second", FILE, RAW + b"\n", IDS)
    Review(open_shared(blair, other.key), blair)
    assert all(item["locks"] == 1 for item in catalog(lead))
    delete_queue(lead, q.key, q.publication, q.name)
    assert [item["dataset"] for item in catalog(lead)] == [other.key]
    assert last_shared(alex) is None and last_shared(lead).key == other.key
    assert lead.inspect(other.key, 0).owner == "blair"
    assert lead.inspect(q.key, 1).owner is None
    assert lead.history(q.key, -1)[0]["action"] == "queue_deleted"
    with pytest.raises(QueueChanged):
        review.act("skip")
    with pytest.raises(QueueChanged):
        review.act("undo")
    with pytest.raises(QueueChanged):
        review.export_csv()
    with pytest.raises(WorkError):
        open_shared(lead, q.key)
    tab = registry.take(token, SQLiteStore(alex.path))
    assert tab.store.actor == "alex" and tab.review is None and not tab.drafts
    new = publish(lead, q.name, FILE, RAW, IDS)
    assert new.publication != q.publication and new.key == q.key
    assert lead.inspect(q.key, 0).final.comment == "Confirmed"
    with pytest.raises(QueueChanged):
        tab.store.claim_next(q.key, -1, 3)
    with pytest.raises(QueueChanged):
        delete_queue(lead, q.key, q.publication, q.name)
    assert Review(open_shared(tab.store, q.key), tab.store).position == 1


def test_republication_does_not_resurrect_old_drafts(accounts):
    """An identical re-upload still starts a new queue selection for old browser tabs."""
    lead, alex = accounts("lead"), accounts()
    queue = publish(lead, "Trial", FILE, RAW, IDS)
    review = Review(open_shared(alex, queue.key), alex)
    registry = TabSessions()
    token = registry.save(None, review, {0: (None, "Discard this", True)}, True)
    delete_queue(lead, queue.key, queue.publication, queue.name)
    publish(lead, queue.name, FILE, RAW, IDS)
    tab = registry.take(token, SQLiteStore(alex.path))
    assert tab.review is None and tab.drafts == {}
    assert last_shared(tab.store) is None
