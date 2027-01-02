import sqlite3
from pathlib import Path

import pytest

from credsbanking import audit, demo_seed, lenders, store
from credsbanking.case import build_package, submission_kwargs
from credsbanking.statement import read_statement


def test_branch_eligibility_and_storage(tmp_path):
    db = tmp_path / "routing.db"
    plan = [{"scheme_id": "pmmy_kishore"}, {"scheme_id": "pm_vishwakarma_t1"}]
    assert {l["id"] for l in store.eligible_lenders(plan, db)} == {"demo-ajmer", lenders.DEMO_LENDER}
    assert len(store.eligible_lenders(plan[:1], db)) == 3
    assert [l["id"] for l in store.eligible_lenders([], db)] == [lenders.DEMO_LENDER]
    package = build_package(demo_seed.DEMO_CASES[0][0], read_statement(demo_seed.SUNITA_CSV))
    kwargs = submission_kwargs(package)
    with pytest.raises(ValueError):
        store.submit(**kwargs, path=db, lender_id="demo-jaipur")
    ref = store.submit(**kwargs, path=db, lender_id="demo-ajmer")
    assert store.get(ref, db, lender_id=lenders.DEMO_LENDER) is None
    with pytest.raises(LookupError):
        store.update_status(ref, "sanctioned", path=db, lender_id=lenders.DEMO_LENDER)
    assert store.get(ref, db, lender_id="demo-ajmer")["status"] == "received"
    with pytest.raises(ValueError):
        store.reset_demo(db)
    assert store.count(db) == 1


def test_migration_preserves_original_history(tmp_path):
    db = tmp_path / "legacy.db"
    # Create original single-queue schema, then insert historical record and audit event.
    legacy_schema = store.SCHEMA.replace(
        ",\n    lender_id TEXT NOT NULL DEFAULT 'demo-bhilwara'", ""
    )
    with sqlite3.connect(db) as con:
        con.row_factory = sqlite3.Row
        con.executescript(legacy_schema)
        con.execute("INSERT INTO applications(ref,created_at,updated_at,file_json) VALUES (?,?,?,?)",
                    ("CB-0000-12345", "2025-01-01T00:00:00", "2025-01-01T00:00:00", "{}"))
        audit.append(con, "CB-0000-12345", "2025-01-01T00:00:00", "received", "Legacy approval", "system")
        old = dict(con.execute("SELECT * FROM events").fetchone())
    ref = "CB-0000-12345"
    app = store.get(ref, db, lender_id=lenders.DEMO_LENDER)
    assert app["file"] == {} and app["events"] == [old]
    assert app["lender"]["id"] == lenders.DEMO_LENDER
    assert store.get(ref, db, lender_id="demo-ajmer") is None
    with store.connect(db) as con:
        assert audit.verify_ref(con, ref).ok
    assert len(store.list_lenders(Path(db))) == 3
