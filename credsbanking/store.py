"""Application store (SQLite) shared by owners and the bank-officer dashboard.

Owners submit only files they have approved. Officers move a file through statuses
and leave notes the owner can see. Every change is kept as an event, so the owner
gets a timeline.

The database path comes from ``CREDSBANKING_DB`` (default ``.data/credsbanking.db``).
On Streamlit Community Cloud the disk is temporary, which is fine for a demo; a
real deployment would point this at Postgres.
"""

from __future__ import annotations

import json
import os
import random
import sqlite3
import string
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Optional

from . import audit, crypto, i18n, lenders

STATUSES = ["received", "under_review", "documents_requested", "sanctioned", "not_sanctioned"]


class _StatusLabels(dict):
    """``STATUS_LABELS[lang]`` reads ``status`` from that language's locale file (English if missing)."""

    def __missing__(self, lang: str) -> dict:
        return i18n.section(lang, "status")

    def get(self, lang, default=None):  # type: ignore[override]
        return self[lang]


STATUS_LABELS = _StatusLabels()

SCHEMA = """
CREATE TABLE IF NOT EXISTS lenders (
    id TEXT PRIMARY KEY,
    bank TEXT NOT NULL,
    branch TEXT NOT NULL,
    district TEXT NOT NULL,
    schemes_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS applications (
    ref TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    business_name TEXT, owner_name TEXT, trade TEXT, district TEXT, state TEXT,
    amount INTEGER, score INTEGER, band TEXT,
    plan_json TEXT, file_json TEXT, draft_md TEXT, documents_json TEXT,
    status TEXT NOT NULL DEFAULT 'received',
    officer_note TEXT DEFAULT '',
    source TEXT DEFAULT 'owner',
    dek TEXT,
    review_json TEXT,
    lender_id TEXT NOT NULL DEFAULT 'demo-bhilwara'
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ref TEXT NOT NULL,
    at TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT DEFAULT '',
    actor TEXT DEFAULT '',
    prev_hash TEXT,
    ref_prev_hash TEXT,
    hash TEXT
);
"""


def db_path() -> Path:
    return Path(os.environ.get("CREDSBANKING_DB", ".data/credsbanking.db"))


@contextmanager
def connect(path: Optional[Path] = None):
    p = Path(path or db_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA secure_delete=ON")  # overwrite freed pages, so replaced plaintext doesn't linger
    con.executescript(SCHEMA)
    cols = {r[1] for r in con.execute("PRAGMA table_info(applications)")}
    for col in ("dek", "review_json"):  # databases from before encryption / officer review flags
        if col not in cols:
            con.execute(f"ALTER TABLE applications ADD COLUMN {col} TEXT")
    con.executemany(
        "INSERT OR IGNORE INTO lenders (id, bank, branch, district, schemes_json) VALUES (?,?,?,?,?)",
        [(id_, bank, branch, district, json.dumps(schemes))
         for id_, bank, branch, district, schemes in lenders.DEFAULT_LENDERS],
    )
    if "lender_id" not in cols:
        # The single previous queue was the fictional Bhilwara branch.
        con.execute("ALTER TABLE applications ADD COLUMN lender_id TEXT NOT NULL DEFAULT 'demo-bhilwara'")
    con.execute("CREATE INDEX IF NOT EXISTS applications_lender ON applications(lender_id, created_at)")
    audit.migrate(con)
    con.commit()
    try:
        yield con
        con.commit()
    finally:
        con.close()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_ref(rng: Optional[random.Random] = None) -> str:
    rng = rng or random.Random()
    return "CB-" + datetime.now().strftime("%y%m") + "-" + "".join(rng.choices(string.digits, k=5))


def _lender(row: sqlite3.Row) -> dict:
    result = dict(row)
    result["schemes"] = json.loads(result.pop("schemes_json"))
    return result


def list_lenders(path: Optional[Path] = None) -> list[dict]:
    with connect(path) as con:
        return [_lender(row) for row in con.execute("SELECT * FROM lenders ORDER BY id")]


def eligible_lenders(plan: list, path: Optional[Path] = None) -> list[dict]:
    return [lender for lender in list_lenders(path) if lenders.accepts(lender, plan)]


def submit(*, business_name: str, owner_name: str, trade: str, district: str, state: str, amount: int,
           score: int, band: str, plan: list, file_json: str, draft_md: str, documents: list,
           source: str = "owner", created_at: Optional[str] = None, path: Optional[Path] = None,
           ref: Optional[str] = None, review: Optional[list] = None,
           lender_id: str = lenders.DEMO_LENDER) -> str:
    ref = ref or new_ref()
    at = created_at or _now()
    with connect(path) as con:
        row = con.execute("SELECT * FROM lenders WHERE id=?", (lender_id,)).fetchone()
        if not row or not lenders.accepts(_lender(row), plan):
            raise ValueError("Selected lender does not accept every planned scheme.")
        lender = _lender(row)
        destination = {key: lender[key] for key in ("id", "bank", "branch", "district")}
        file = json.loads(file_json)
        file["lender"] = destination
        draft_md = f"{draft_md}\n\n**Approved destination:** {lenders.label(lender)}\n"
        secret = {"file_json": json.dumps(file, ensure_ascii=False), "draft_md": draft_md,
                  "documents_json": json.dumps(documents, ensure_ascii=False),
                  "review_json": json.dumps(review or [], ensure_ascii=False), "dek": None}
        if crypto.enabled():
            crypto.seal_row(secret, ref)
        con.execute(
            "INSERT INTO applications (ref, created_at, updated_at, business_name, owner_name, trade, district, state,"
            " amount, score, band, plan_json, file_json, draft_md, documents_json, status, source, dek, review_json, lender_id)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (ref, at, at, business_name, owner_name, trade, district, state, amount, score, band,
             json.dumps(plan, ensure_ascii=False), secret["file_json"], secret["draft_md"], secret["documents_json"],
             "received", source, secret["dek"], secret["review_json"], lender_id))
        audit.append(con, ref, at, "received", f"Owner-approved file received for {lenders.label(lender)}.", "system")
    return ref


def update_status(ref: str, status: str, note: str = "", actor: str = "officer", path: Optional[Path] = None,
                  at: Optional[str] = None, *, lender_id: Optional[str] = None) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status}")
    at = at or _now()
    with connect(path) as con:
        query = "UPDATE applications SET status=?, officer_note=?, updated_at=? WHERE ref=?"
        args = (status, note, at, ref.strip().upper())
        if lender_id is not None:
            query += " AND lender_id=?"
            args += (lender_id,)
        if con.execute(query, args).rowcount != 1:
            raise LookupError("No application with that reference.")
        audit.append(con, ref.strip().upper(), at, status, note, actor)


def get(ref: str, path: Optional[Path] = None, *, lender_id: Optional[str] = None) -> Optional[dict]:
    with connect(path) as con:
        query = "SELECT * FROM applications WHERE ref=?"
        args = (ref.strip().upper(),)
        if lender_id is not None:
            query += " AND lender_id=?"
            args += (lender_id,)
        row = con.execute(query, args).fetchone()
        if not row:
            return None
        app = crypto.open_row(dict(row))
        app.pop("dek", None)
        lender = con.execute("SELECT * FROM lenders WHERE id=?", (app["lender_id"],)).fetchone()
        app["lender"] = _lender(lender) if lender else None
        app["events"] = [dict(e) for e in con.execute(
            "SELECT * FROM events WHERE ref=? ORDER BY at, id", (app["ref"],))]
    app["plan"] = json.loads(app["plan_json"] or "[]")
    app["documents"] = json.loads(app["documents_json"] or "[]")
    app["file"] = json.loads(app["file_json"] or "{}")
    app["review_flags"] = json.loads(app.pop("review_json", None) or "[]")  # officer-only
    return app


def list_all(path: Optional[Path] = None, *, lender_id: Optional[str] = None) -> list[dict]:
    with connect(path) as con:
        query = "SELECT * FROM applications"
        args = ()
        if lender_id is not None:
            query += " WHERE lender_id=?"
            args = (lender_id,)
        rows = [crypto.open_row(dict(r)) for r in con.execute(query + " ORDER BY created_at DESC", args)]
    for r in rows:
        r.pop("dek", None)
        r["n_flags"] = len(json.loads(r.pop("review_json", None) or "[]"))
        docs = json.loads(r.get("documents_json") or "[]")
        r["missing_docs"] = sum(1 for d in docs if d.get("status") == "missing")
    return rows


def count(path: Optional[Path] = None) -> int:
    with connect(path) as con:
        return con.execute("SELECT COUNT(*) FROM applications").fetchone()[0]


def reset(path: Optional[Path] = None) -> None:
    with connect(path) as con:
        con.execute("DELETE FROM applications")
        con.execute("DELETE FROM events")


def reset_demo(path: Optional[Path] = None) -> None:
    """Reset only a wholly synthetic single-branch store, preserving the global audit chain."""
    with connect(path) as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute("SELECT 1 FROM applications WHERE COALESCE(source, '') != 'demo' OR lender_id != ? LIMIT 1",
                       (lenders.DEMO_LENDER,)).fetchone():
            raise ValueError("Demo reset is unavailable when the store contains non-demo files.")
        con.execute("DELETE FROM applications")
        con.execute("DELETE FROM events")


def encryption_status(path: Optional[Path] = None) -> dict:
    """How many applications are plain, and how many are wrapped under each key id."""
    out: dict = {"plain": 0, "by_key": {}}
    with connect(path) as con:
        for dek, fj in con.execute("SELECT dek, file_json FROM applications"):
            if dek and crypto.is_encrypted(fj):
                kid = dek.split(":")[1]
                out["by_key"][kid] = out["by_key"].get(kid, 0) + 1
            else:
                out["plain"] += 1
    return out


def encrypt_existing(path: Optional[Path] = None) -> int:
    """Encrypt every plain application with the current key. Returns how many were changed."""
    if not crypto.enabled():
        raise crypto.KeyError_("Set CREDSBANKING_KEY before encrypting existing applications.")
    changed = 0
    with connect(path) as con:
        cols = ", ".join(crypto.ENCRYPTED_COLUMNS)
        rows = [dict(r) for r in con.execute(f"SELECT ref, {cols}, dek FROM applications")]
        for row in rows:
            if row["dek"] and any(crypto.is_encrypted(row[c]) for c in crypto.ENCRYPTED_COLUMNS):
                continue
            crypto.seal_row(row, row["ref"])
            sets = ", ".join(f"{c}=?" for c in crypto.ENCRYPTED_COLUMNS)
            con.execute(f"UPDATE applications SET {sets}, dek=? WHERE ref=?",
                        (*(row[c] for c in crypto.ENCRYPTED_COLUMNS), row["dek"], row["ref"]))
            changed += 1
    if changed:
        _vacuum(path)  # rebuild the file so no page still holds the old plaintext
    return changed


def _vacuum(path: Optional[Path] = None) -> None:
    con = sqlite3.connect(Path(path or db_path()))
    try:
        con.execute("VACUUM")
    finally:
        con.close()


def rotate_key(path: Optional[Path] = None) -> int:
    """Re-wrap every data key under the current CREDSBANKING_KEY. Old keys must be readable through
    CREDSBANKING_OLD_KEYS while this runs. The encrypted columns themselves are not rewritten."""
    prov = crypto.provider()
    if not prov.current_id():
        raise crypto.KeyError_("Set CREDSBANKING_KEY to the new key before rotating.")
    changed = 0
    with connect(path) as con:
        for ref, dek in con.execute("SELECT ref, dek FROM applications WHERE dek IS NOT NULL").fetchall():
            if dek.split(":")[1] == prov.current_id():
                continue
            con.execute("UPDATE applications SET dek=? WHERE ref=?", (prov.wrap(prov.unwrap(dek, ref), ref), ref))
            changed += 1
    return changed
