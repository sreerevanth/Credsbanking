"""The status history is a hash chain: editing, removing or reordering an event must be detected."""

import json
import sqlite3
from io import StringIO

import pytest

from credsbanking import audit, demo_seed, store
from credsbanking.cli import main


def _file(path, name="Sunita Tailors"):
    return store.submit(business_name=name, owner_name="Sunita", trade="tailor", district="Bhilwara",
                        state="Rajasthan", amount=300000, score=72, band="good", plan=[], file_json="{}",
                        draft_md="", documents=[], path=path)


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "audit.db"
    a, b = _file(path), _file(path, "Ravi Dairy")
    store.update_status(a, "under_review", "Picked up.", path=path)
    store.update_status(b, "documents_requested", "Udyam certificate, please.", path=path)
    store.update_status(a, "sanctioned", "Approved at branch.", path=path)
    return path, a, b


def _verify(path, **kw):
    with store.connect(path) as con:
        return audit.verify(con, **kw)


def _raw(path, sql, args=()):
    con = sqlite3.connect(path)
    con.execute(sql, args)
    con.commit()
    con.close()


def test_untouched_history_verifies(db):
    path, a, b = db
    report = _verify(path)
    assert report.ok and report.events == 5 and not report.problems
    with store.connect(path) as con:
        assert report.head == audit.head(con)
        assert audit.verify_ref(con, a).ok and audit.verify_ref(con, a).events == 3
        assert audit.verify_ref(con, b).events == 2


def test_edited_event_is_detected(db):
    path, a, b = db
    _raw(path, "UPDATE events SET note='Rejected.' WHERE ref=? AND status='sanctioned'", (a,))
    report = _verify(path)
    assert not report.ok and any("edited" in p for p in report.problems)
    with store.connect(path) as con:
        assert not audit.verify_ref(con, a).ok
        assert audit.verify_ref(con, b).ok          # the other file's history is untouched


def test_changed_status_or_actor_is_detected(db):
    path, a, _ = db
    _raw(path, "UPDATE events SET actor='someone-else' WHERE ref=? AND status='under_review'", (a,))
    assert not _verify(path).ok


def test_deleted_event_is_detected(db):
    path, a, _ = db
    _raw(path, "DELETE FROM events WHERE ref=? AND status='under_review'", (a,))
    report = _verify(path)
    assert not report.ok and any("link" in p for p in report.problems)


def test_reordered_events_are_detected(db):
    path, a, b = db
    con = sqlite3.connect(path)
    rows = con.execute("SELECT id, ref, at, status, note, actor, prev_hash, ref_prev_hash, hash FROM events "
                       "ORDER BY id").fetchall()
    first, second = rows[2], rows[3]                 # swap two whole rows between their ids
    for target, src in ((first[0], second), (second[0], first)):
        con.execute("UPDATE events SET ref=?, at=?, status=?, note=?, actor=?, prev_hash=?, ref_prev_hash=?, hash=? "
                    "WHERE id=?", (*src[1:], target))
    con.commit()
    con.close()
    assert not _verify(path).ok


def test_removing_the_newest_event_needs_an_anchor(db):
    path, a, _ = db
    with store.connect(path) as con:
        anchor = audit.head(con)
    _raw(path, "DELETE FROM events WHERE id=(SELECT MAX(id) FROM events)")
    assert _verify(path).ok                          # nothing left to compare against inside the database
    report = _verify(path, anchor=anchor)
    assert not report.ok and any("anchor" in p for p in report.problems)


def test_an_older_anchor_still_verifies_after_new_events(db):
    path, a, _ = db
    with store.connect(path) as con:
        anchor = audit.head(con)
    store.update_status(a, "under_review", "Reopened.", path=path)
    assert _verify(path, anchor=anchor).ok


def test_old_databases_are_migrated_and_sealed(tmp_path):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""
        CREATE TABLE applications (ref TEXT PRIMARY KEY, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
            business_name TEXT, owner_name TEXT, trade TEXT, district TEXT, state TEXT, amount INTEGER,
            score INTEGER, band TEXT, plan_json TEXT, file_json TEXT, draft_md TEXT, documents_json TEXT,
            status TEXT NOT NULL DEFAULT 'received', officer_note TEXT DEFAULT '', source TEXT DEFAULT 'owner');
        CREATE TABLE events (id INTEGER PRIMARY KEY AUTOINCREMENT, ref TEXT NOT NULL, at TEXT NOT NULL,
            status TEXT NOT NULL, note TEXT DEFAULT '', actor TEXT DEFAULT '');
        INSERT INTO events (ref, at, status, note, actor) VALUES ('CB-2611-00001', '2026-11-01T10:00:00', 'received', '', 'system');
        INSERT INTO events (ref, at, status, note, actor) VALUES ('CB-2611-00001', '2026-11-02T10:00:00', 'under_review', 'Picked up.', 'officer');
    """)
    con.commit()
    con.close()
    store.update_status("CB-2611-00001", "sanctioned", "Done.", path=path)   # first connect migrates
    report = _verify(path)
    assert report.ok and report.events == 3


def test_demo_seed_writes_a_verifiable_history(tmp_path):
    path = tmp_path / "demo.db"
    assert demo_seed.seed(path) > 0
    assert _verify(path).ok

    applications = store.list_all(path)
    assert applications

    app = store.get(applications[0]["ref"], path)
    assert app is not None
    assert app["file"]["statement_is_sample"] is True
    assert "DEMO ONLY" in app["draft_md"]


def test_export_can_be_checked_without_the_database(db):
    path, *_ = db
    with store.connect(path) as con:
        text = audit.export(con)
    header, rows = audit.read_export(text)
    assert header["algorithm"] == audit.ALGORITHM and header["events"] == 5 and "sha256" in header["spec"]
    assert audit.verify_rows(rows).ok
    rows[1]["note"] = "changed"
    assert not audit.verify_rows(rows).ok


def _cli(*argv):
    out = StringIO()
    return main(list(argv), out=out), out.getvalue()


def test_cli_verify_head_and_export(db, tmp_path):
    path, a, _ = db
    code, text = _cli("audit", "verify", "--db", str(path))
    assert code == 0 and "History verified: 5 events" in text
    code, head = _cli("audit", "head", "--db", str(path))
    assert code == 0 and len(head.strip()) == 64
    export = tmp_path / "history.jsonl"
    assert _cli("audit", "export", "--db", str(path), "--out", str(export))[0] == 0
    code, text = _cli("audit", "verify", "--file", str(export), "--anchor", head.strip(), "--json")
    assert code == 0 and json.loads(text)["ok"] is True

    lines = export.read_text(encoding="utf-8").splitlines()
    event = json.loads(lines[2])
    event["status"] = "sanctioned"
    lines[2] = json.dumps(event)
    export.write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, text = _cli("audit", "verify", "--file", str(export))
    assert code == 1 and "FAILED" in text

    _raw(path, "UPDATE events SET note='x' WHERE ref=?", (a,))
    assert _cli("audit", "verify", "--db", str(path))[0] == 1


def test_a_file_with_all_its_events_removed_is_not_verified(db):
    path, a, b = db
    _raw(path, "DELETE FROM events WHERE ref=?", (a,))
    with store.connect(path) as con:
        report = audit.verify_ref(con, a)
        assert not report.ok and any("no events recorded" in p for p in report.problems)
        assert audit.verify_ref(con, b).ok


def test_the_empty_history_head_works_as_an_anchor(tmp_path):
    path = tmp_path / "empty.db"
    with store.connect(path) as con:
        anchor = audit.head(con)
        assert anchor == audit.GENESIS and audit.verify(con, anchor=anchor).ok
    _file(path)
    assert _verify(path, anchor=anchor).ok
