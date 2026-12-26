"""Synthetic multi-session regression tests. All writes use temporary SQLite files."""
import csv
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier

import pytest

from review.database import WorkError, create_account
from review.demo import demo_csv
from review.ingest import load_queue
from review.store import Decision, LEASE_SECONDS, SQLiteStore
from review.workflow import Review

KEY = "synthetic"
MATCH = Decision("match", False, "Agreed")
REFERRED = Decision("needs_review", True, "Inspect")
FINAL = Decision("non_match", False, "Separate records")
PASSWORD = "unit test only"


@pytest.fixture
def team(tmp_path, monkeypatch):
    # Exercise real authentication separately without slowing every race test.
    monkeypatch.setattr("review.database._digest", lambda password, salt: password.encode() + salt)
    path = tmp_path / "team.db"
    now = [1000]
    stores = []
    for name, role in [("lead", "supervisor"), ("alex", "reviewer"), ("blair", "reviewer")]:
        create_account(path, name, role, PASSWORD)
        store = SQLiteStore(path, clock=lambda: now[0])
        store.login(name, PASSWORD)
        stores.append(store)
    return *stores, now


def another_tab(store):
    tab = SQLiteStore(store.path, clock=store.clock)
    tab.login(store.actor, PASSWORD)
    return tab


def test_activation_and_credentials(tmp_path):
    path = tmp_path / "users.db"
    legacy = SQLiteStore(path)
    legacy.save(KEY, 0, MATCH)
    with pytest.raises(WorkError):
        create_account(path, "alex", "reviewer", PASSWORD)
    create_account(path, "lead", "supervisor", PASSWORD)
    with pytest.raises(WorkError):
        legacy.save(KEY, 0, REFERRED)
    guest = SQLiteStore(path)
    with pytest.raises(WorkError):
        guest.results(KEY)
    with pytest.raises(WorkError):
        guest.login("lead", "incorrect")
    guest.login("lead", PASSWORD)
    assert guest.current(KEY, 0) == MATCH and guest.role == "supervisor"
    with guest.connection() as db:
        row = db.execute("SELECT * FROM accounts").fetchone()
        assert PASSWORD.encode() not in row["digest"]
    with pytest.raises(WorkError):
        create_account(path, "lead", "reviewer", PASSWORD)


def test_migrate_legacy_database_once(tmp_path):
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as db:
        db.executescript("""
            CREATE TABLE revisions (id INTEGER PRIMARY KEY, dataset TEXT, position INTEGER,
                determination TEXT, cleanup INTEGER, comment TEXT, reviewed_at TEXT, undone_at TEXT);
            INSERT INTO revisions VALUES(1,'synthetic',0,'match',0,'Agreed','2025',NULL);
            INSERT INTO revisions VALUES(2,'synthetic',0,'non_match',0,'Changed','2025','2025');
        """)
    for _ in range(2):
        store = SQLiteStore(path)
        assert store.current(KEY, 0) == MATCH
        assert store.results(KEY)[0]["reviewer"] == "local"
    assert store.undo(KEY) == 0
    assert store.current(KEY, 0) is None


def test_shared_queue_roles_and_workload(team):
    lead, alex, blair, _ = team
    for operation in [lambda: alex.workload(KEY),
                      lambda: lead.claim_next(KEY, -1, 2),
                      lambda: lead.save(KEY, 0, MATCH),
                      lambda: blair.save(KEY, 0, MATCH),
                      lambda: alex.adjudicate(KEY, 0, FINAL, 0),
                      lambda: blair.reopen(KEY, 0, "why", 0),
                      lambda: lead.undo(KEY)]:
        with pytest.raises(WorkError):
            operation()
    assert alex.pending(KEY, 2) == blair.pending(KEY, 2) == {0, 1}
    assert alex.open_pair(KEY, 0).mine
    assert blair.pending(KEY, 2) == {1}
    assert blair.pending("other dataset", 2) == {0, 1}
    assert blair.open_pair(KEY, 1).mine
    blair.save(KEY, 1, MATCH)
    assert lead.workload(KEY) == [
        {"reviewer": "alex", "reviewed": 0, "active_locks": 1},
        {"reviewer": "blair", "reviewed": 1, "active_locks": 0},
    ]
    alex.release()
    assert blair.pending(KEY, 2) == {0}


def test_prior_assignments_are_historical_only(team):
    lead, alex, blair, _ = team
    with lead.connection(write=True) as db:
        db.execute("INSERT INTO assignments VALUES (?,?,?)", (KEY, 0, "alex"))
        lead.log(db, KEY, 0, "assigned", assignee="alex")
    assert blair.claim_next(KEY, -1, 1)[1].mine
    assert not alex.open_pair(KEY, 0).mine
    blair.save(KEY, 0, MATCH)
    row, = lead.results(KEY)
    assert row["reviewer"] == "blair" and row["assignee"] == "alex"
    assert lead.history(KEY, 0)[-1]["action"] == "assigned"


def test_simultaneous_reviewers_claim_different_pairs(team):
    lead, alex, blair, _ = team
    barrier = Barrier(2)

    def claim(store):
        barrier.wait(timeout=5)
        return store.claim_next(KEY, -1, 2)

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(claim, [alex, blair]))
    assert {pos for pos, pair in results if pair.mine} == {0, 1}
    extra = another_tab(alex)
    assert not extra.claim_next(KEY, -1, 2)[1].mine
    assert not extra.pending(KEY, 2)
    alex.release()
    free, pair = extra.claim_next(KEY, -1, 2)
    assert pair.mine and free == results[0][0]


def test_concurrent_tabs_and_expiry(team):
    lead, alex, _, now = team
    tabs = [alex, another_tab(alex)]
    barrier = Barrier(2)

    def race(tab):
        barrier.wait(timeout=5)
        return tab.open_pair(KEY, 0).mine

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(race, tabs))
    assert sorted(results) == [False, True]
    winner, loser = tabs[results.index(True)], tabs[results.index(False)]
    assert not loser.inspect(KEY, 0).mine
    with pytest.raises(WorkError):
        loser.save(KEY, 0, MATCH)
    now[0] += LEASE_SECONDS
    with pytest.raises(WorkError):
        winner.save(KEY, 0, MATCH)
    assert loser.open_pair(KEY, 0).mine
    winner.release()
    with pytest.raises(WorkError):
        winner.save(KEY, 0, MATCH)
    loser.save(KEY, 0, REFERRED)
    assert not loser.inspect(KEY, 0).owner
    assert [e["action"] for e in reversed(lead.history(KEY, 0))] == [
        "lock_acquired", "lock_expired", "lock_acquired",
        "review_saved", "lock_released",
    ]


def test_shared_navigation_and_scoped_undo(team):
    lead, alex, blair, _ = team
    queue = load_queue("synthetic.csv", demo_csv(5))
    key = queue.key
    first, second = Review(queue, alex), Review(queue, blair)
    assert first.position == 0 and second.position == 1
    first.act("skip")
    assert first.position == 2 and not lead.inspect(key, 0).owner
    first.act("needs_review")
    assert first.position == 3
    second.act("match")
    assert second.position == 4
    first.act("undo")
    assert first.position == 2 and not first.decision and first.editable
    assert blair.current(key, 1).determination == "match"
    first.act("go_to", pair_number=2)
    assert not first.editable
    first.act("edit")
    assert not first.editable
    with pytest.raises(WorkError):
        first.act("non_match")
    assert not lead.inspect(key, 2).owner
    first.act("skip")
    assert first.position == 2
    first.act("release")
    assert not first.editable
    first.act("edit")
    assert first.editable
    Review(load_queue("other.csv", demo_csv(2)), alex)
    assert not lead.inspect(key, 2).owner


def test_undo_respects_locks_and_reclaims_shared_work(team):
    lead, alex, blair, _ = team
    alex.open_pair(KEY, 0)
    alex.save(KEY, 0, MATCH)
    other = another_tab(alex)
    other.open_pair(KEY, 0, edit=True)
    with pytest.raises(WorkError):
        alex.undo(KEY)
    other.release()
    assert not blair.open_pair(KEY, 0, edit=True).mine
    assert blair.undo(KEY) is None
    assert alex.open_pair(KEY, 0, edit=True).mine
    alex.save(KEY, 0, REFERRED)
    alex.open_pair(KEY, 1)
    assert alex.undo(KEY) == 0
    assert lead.current(KEY, 0) == MATCH and not lead.inspect(KEY, 1).owner
    assert alex.undo(KEY) == 0
    assert alex.inspect(KEY, 0).mine and not blair.pending(KEY, 1)
    alex.release()
    assert blair.open_pair(KEY, 0).mine


def test_supervisor_final_reopen_and_export(team):
    lead, alex, _, _ = team
    queue = load_queue("synthetic.csv", demo_csv(3))
    key = queue.key
    with pytest.raises(WorkError):
        lead.adjudicate(key, 1, FINAL, lead.inspect(key, 1).version)
    alex.open_pair(key, 1)
    alex.save(key, 1, REFERRED)
    supervisor = Review(queue, lead)
    assert supervisor.position == 1 and supervisor.pending == {1}
    before = supervisor.pair.version
    alex.open_pair(key, 1, edit=True)
    with pytest.raises(WorkError):
        lead.adjudicate(key, 1, FINAL, lead.inspect(key, 1).version)
    alex.release()
    with pytest.raises(WorkError, match="changed"):
        lead.adjudicate(key, 1, FINAL, before)
    version = lead.inspect(key, 1).version
    for bad in [REFERRED, Decision("match", True, " ")]:
        with pytest.raises(WorkError):
            lead.adjudicate(key, 1, bad, version)
    lead.adjudicate(key, 1, FINAL, version)
    assert not lead.pending(key, len(queue))
    pair = alex.open_pair(key, 1, edit=True)
    assert not pair.mine and pair.original == REFERRED and pair.effective == FINAL
    with pytest.raises(WorkError):
        alex.undo(key)
    with pytest.raises(WorkError):
        alex.save(key, 1, MATCH)
    with pytest.raises(WorkError):
        lead.adjudicate(key, 1, MATCH, version)
    row, = csv.DictReader(StringIO(supervisor.export_csv().decode("utf-8-sig")))
    assert row["determination"] == row["supervisor_determination"] == "non_match"
    assert row["reviewer_determination"] == "needs_review"
    assert row["cleanup"] == row["supervisor_cleanup"] == "0"
    assert row["reviewer_cleanup"] == "1" and row["comment"] == "Inspect"
    assert row["reviewer"] == "alex" and not row["assignee"] and row["supervisor"] == "lead"
    assert row["supervisor_reason"] == FINAL.comment and row["supervisor_at"]
    with pytest.raises(WorkError):
        lead.reopen(key, 1, "", pair.version)
    lead.reopen(key, 1, "Correction", pair.version)
    assert lead.current(key, 1) == REFERRED and lead.pending(key, len(queue)) == {1}
    assert [e["action"] for e in lead.history(key, 1)[:2]] == ["reopened", "supervisor_decision"]


def test_audit_immutability_and_atomicity(team):
    lead, alex, _, _ = team
    alex.open_pair(KEY, 0)
    with alex.connection() as db:
        db.execute("""CREATE TRIGGER reject_save BEFORE INSERT ON audit_events
                      WHEN NEW.action='review_saved' BEGIN SELECT RAISE(ABORT, 'fail'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        alex.save(KEY, 0, MATCH)
    assert alex.inspect(KEY, 0).mine and not lead.current(KEY, 0)
    with alex.connection() as db:
        db.execute("DROP TRIGGER reject_save")
    alex.save(KEY, 0, MATCH)
    alex.undo(KEY)
    history = lead.history(KEY, 0)
    assert history[0]["action"] == "lock_acquired"
    assert history[1]["action"] == "review_undone"
    assert history[3]["actor"] == "alex" and history[3]["details"]["comment"] == MATCH.comment
    with sqlite3.connect(lead.path) as db:
        for command in ["UPDATE audit_events SET actor='x'", "DELETE FROM audit_events",
                        "INSERT OR REPLACE INTO audit_events SELECT * FROM audit_events"]:
            with pytest.raises(sqlite3.IntegrityError, match="Immutable"):
                db.execute(command)
    assert lead.history(KEY, 0) == history


def test_stale_solo_tab_cannot_overwrite(tmp_path):
    path = tmp_path / "solo.db"
    queue = load_queue("synthetic.csv", demo_csv(2))
    first, stale = [Review(queue, SQLiteStore(path)) for _ in range(2)]
    first.act("match")
    with pytest.raises(WorkError, match="changed"):
        stale.act("non_match")
    assert stale.position == 0 and stale.store.current(queue.key, 0).determination == "match"


def test_stale_undo_cannot_reverse_another_tabs_save(team):
    lead, alex, _, _ = team
    queue = load_queue("pairs.csv", demo_csv(4))
    first = Review(queue, alex)
    first.act("match")
    second = Review(queue, another_tab(alex))
    second.act("non_match")
    with pytest.raises(WorkError, match="another tab"):
        first.act("undo")
    assert lead.reviewed(queue.key) == {0, 2}
    second.act("undo")
    assert lead.reviewed(queue.key) == {0}


def test_cluster_lock_conflict_rollback_then_skip_locked_pair(team):
    from review.demo import cluster_demo

    lead, alex, blair, _ = team
    queue = cluster_demo()
    review = Review(queue, alex)
    cluster = review.membership.cluster("C-001")
    plan = review.preview_cluster(cluster)
    assert blair.open_pair(queue.key, 2).mine
    with pytest.raises(WorkError, match="Nothing saved"):
        review.decide_cluster(plan, [0], False, {})
    assert not lead.reviewed(queue.key) and alex.inspect(queue.key, 0).mine
    plan = review.preview_cluster(cluster)
    assert set(plan.eligible) == {0, 1}
    review.decide_cluster(plan, [0], False, {})
    assert lead.reviewed(queue.key) == {0, 1}
    assert review.position == 3 and review.editable and blair.inspect(queue.key, 2).mine
    lead.adjudicate(queue.key, 0, FINAL, lead.inspect(queue.key, 0).version)
    with pytest.raises(WorkError):
        review.act("undo")
    assert lead.reviewed(queue.key) == {0, 1}
    assert lead.current(queue.key, 0) == FINAL
    lead.reopen(queue.key, 0, "Correction", lead.inspect(queue.key, 0).version)
    review.act("undo")
    assert not lead.reviewed(queue.key) and alex.inspect(queue.key, 0).mine


def test_cluster_expiry_and_supervisor_permissions(team):
    from review.demo import cluster_demo

    lead, alex, _, now = team
    queue = cluster_demo()
    for store in (lead, alex):
        review = Review(queue, store)
        plan = review.preview_cluster(review.membership.cluster("C-001"))
        now[0] += LEASE_SECONDS
        with pytest.raises(WorkError):
            review.decide_cluster(plan, [0], False, {})
        assert not lead.reviewed(queue.key)


def test_comparison_filters_limit_claims_and_referrals_per_tab(team):
    """A team filter scopes available work without changing other reviewers' queues."""
    lead, alex, blair, _ = team
    queue = load_queue("predictions.csv", (
        b"id_l,id_r,gamma_name_label\n1,2,Near\n3,4,Exact\n5,6,Near\n7,8,Exact\n"
    ))
    a = Review(queue, alex)
    a.set_filters({"name": ("Exact",)})
    assert a.position == 1 and a.pair.mine and a.pending == {1, 3}
    b = Review(queue, blair)
    assert b.position == 0 and b.pair.mine and b.pending == {0, 2, 3}
    b.set_filters({"name": ("Exact",)})
    assert b.position == 3 and b.pair.mine and b.pending == {3}
    a.act("needs_review")
    assert a.position == 1 and not a.editable and not a.pending
    assert alex.pending(queue.key, 4) == {0, 2}
    b.act("clear_filters")
    b.act("go_to", pair_number=1)
    b.act("needs_review")
    supervisor = Review(queue, lead)
    assert supervisor.pending == {0, 1}
    supervisor.set_filters({"name": ("Exact",)})
    assert supervisor.pending == {1} and supervisor.position == 1
    supervisor.act("skip")
    assert supervisor.position == 1
    assert a.filters == {"name": ("Exact",)} and b.filters == {}
