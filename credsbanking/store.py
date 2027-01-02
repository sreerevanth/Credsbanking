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

from . import audit, auth, crypto, i18n

STATUSES = ["received", "under_review", "documents_requested", "sanctioned", "not_sanctioned"]


class _StatusLabels(dict):
    """``STATUS_LABELS[lang]`` reads ``status`` from that language's locale file (English if missing)."""

    def __missing__(self, lang: str) -> dict:
        return i18n.section(lang, "status")

    def get(self, lang, default=None):  # type: ignore[override]
        return self[lang]


STATUS_LABELS = _StatusLabels()

SCHEMA = """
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
    branch_id TEXT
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
    try:
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA secure_delete=ON")  # overwrite freed pages, so replaced plaintext doesn't linger
        con.executescript(SCHEMA)
        required = ("dek", "review_json", "branch_id")
        cols = {r[1] for r in con.execute("PRAGMA table_info(applications)")}
        if not cols.issuperset(required):
            # Recheck under the write lock in case another connection migrated first.
            con.execute("BEGIN IMMEDIATE")
            cols = {r[1] for r in con.execute("PRAGMA table_info(applications)")}
            for col in required:
                if col not in cols:
                    con.execute(f"ALTER TABLE applications ADD COLUMN {col} TEXT")
        con.execute("CREATE INDEX IF NOT EXISTS idx_applications_branch_id ON applications(branch_id)")
        audit.migrate(con)
        con.commit()
        yield con
        con.commit()
    finally:
        con.close()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def new_ref(rng: Optional[random.Random] = None) -> str:
    rng = rng or random.Random()
    return "CB-" + datetime.now().strftime("%y%m") + "-" + "".join(rng.choices(string.digits, k=5))


MAX_REF_RETRIES = 5


class BranchRoutingError(ValueError):
    """The deployment has no valid receiving branch."""


def receiving_branch(branch_id: Optional[str]) -> Optional[str]:
    try:
        if branch_id is None:
            if auth.resolve_auth_mode("ui") != "oidc":
                return None
            branch_id = os.environ.get("CREDSBANKING_OIDC_DEFAULT_BRANCH")
        return auth.validate_branch_id(branch_id)
    except (auth.AuthorizationError, auth.AuthConfigError) as exc:
        raise BranchRoutingError("A valid receiving branch is required.") from exc


def submit(*, business_name: str, owner_name: str, trade: str, district: str, state: str, amount: int,
           score: int, band: str, plan: list, file_json: str, draft_md: str, documents: list,
           source: str = "owner", created_at: Optional[str] = None, path: Optional[Path] = None,
           ref: Optional[str] = None, review: Optional[list] = None,
           branch_id: Optional[str] = None,
           rng: Optional[random.Random] = None) -> str:
    branch_id = receiving_branch(branch_id)
    at = created_at or _now()
    docs_json = json.dumps(documents, ensure_ascii=False)
    review_json = json.dumps(review or [], ensure_ascii=False)
    plan_json = json.dumps(plan, ensure_ascii=False)
    auto_ref = ref is None
    max_attempts = (MAX_REF_RETRIES + 1) if auto_ref else 1

    with connect(path) as con:
        for attempt in range(max_attempts):
            candidate = new_ref(rng) if auto_ref else ref
            secret = {
                "file_json": file_json,
                "draft_md": draft_md,
                "documents_json": docs_json,
                "review_json": review_json,
                "dek": None,
            }
            if crypto.enabled():
                crypto.seal_row(secret, candidate)
            try:
                con.execute(
                    "INSERT INTO applications (ref, created_at, updated_at, business_name, owner_name, trade,"
                    " district, state, amount, score, band, plan_json, file_json, draft_md, documents_json,"
                    " status, source, dek, review_json, branch_id)"
                    " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (candidate, at, at, business_name, owner_name, trade, district, state, amount, score, band,
                     plan_json, secret["file_json"], secret["draft_md"], secret["documents_json"],
                     "received", source, secret["dek"], secret["review_json"], branch_id),
                )
                audit.append(con, candidate, at, "received",
                             "Owner-approved file received via Credsbanking.", "system")
                return candidate
            except sqlite3.IntegrityError:
                if not auto_ref:
                    raise
                if attempt == max_attempts - 1:
                    raise RuntimeError(
                        f"Could not generate a unique application reference after {MAX_REF_RETRIES} retries."
                    ) from None
    raise RuntimeError("Unreachable")


def update_status(ref: str, status: str, note: str = "", actor: str = "officer", path: Optional[Path] = None,
                  at: Optional[str] = None, *, branch_id: Optional[str] = None) -> None:
    if status not in STATUSES:
        raise ValueError(f"Unknown status {status}")
    normalized = ref.strip().upper()
    at = at or _now()
    with connect(path) as con:
        query = "UPDATE applications SET status=?, officer_note=?, updated_at=? WHERE ref=?"
        args: tuple = (status, note, at, normalized)
        if branch_id is not None:
            query += " AND branch_id=?"
            args += (branch_id,)
        updated = con.execute(query, args).rowcount
        if branch_id is not None and updated != 1:
            raise LookupError("No application with that reference.")
        audit.append(con, normalized, at, status, note, actor)


def get(ref: str, path: Optional[Path] = None, *, branch_id: Optional[str] = None) -> Optional[dict]:
    with connect(path) as con:
        query = "SELECT * FROM applications WHERE ref=?"
        args: tuple = (ref.strip().upper(),)
        if branch_id is not None:
            query += " AND branch_id=?"
            args += (branch_id,)
        row = con.execute(query, args).fetchone()
        if not row:
            return None
        app = crypto.open_row(dict(row))
        app.pop("dek", None)
        app["events"] = [dict(e) for e in con.execute(
            "SELECT * FROM events WHERE ref=? ORDER BY at, id", (app["ref"],))]
    app["plan"] = json.loads(app["plan_json"] or "[]")
    app["documents"] = json.loads(app["documents_json"] or "[]")
    app["file"] = json.loads(app["file_json"] or "{}")
    app["review_flags"] = json.loads(app.pop("review_json", None) or "[]")  # officer-only
    return app


def list_all(path: Optional[Path] = None, *, branch_id: Optional[str] = None) -> list[dict]:
    with connect(path) as con:
        query = "SELECT * FROM applications"
        args: tuple = ()
        if branch_id is not None:
            query += " WHERE branch_id=?"
            args = (branch_id,)
        rows = [crypto.open_row(dict(r)) for r in con.execute(query + " ORDER BY created_at DESC", args)]
    for r in rows:
        r.pop("dek", None)
        r["n_flags"] = len(json.loads(r.pop("review_json", None) or "[]"))
        docs = json.loads(r.get("documents_json") or "[]")
        r["missing_docs"] = sum(1 for d in docs if d.get("status") == "missing")
    return rows


def verify_branch_audit(branch_id: str, path: Optional[Path] = None) -> dict:
    """Verify the per-application audit hash chains for every file in ``branch_id``."""
    with connect(path) as con:
        refs = [r[0] for r in con.execute("SELECT ref FROM applications WHERE branch_id=? ORDER BY ref", (branch_id,))]
        problems: list[str] = []
        total_events = 0
        for ref in refs:
            rep = audit.verify_ref(con, ref)
            total_events += rep.events
            if not rep.ok:
                problems.extend(rep.problems)
    return {
        "ok": not problems,
        "branch_id": branch_id,
        "applications_checked": len(refs),
        "events": total_events,
        "problems": problems,
    }


def export_branch_audit(branch_id: str, path: Optional[Path] = None) -> str:
    """Export audit events for ``branch_id`` as JSON Lines without leaking other branches."""
    with connect(path) as con:
        rows = [
            dict(r)
            for r in con.execute(
                "SELECT e.id, e.ref, e.at, e.status, e.note, e.actor, e.prev_hash, e.ref_prev_hash, e.hash"
                " FROM events e"
                " INNER JOIN applications a ON a.ref = e.ref"
                " WHERE a.branch_id = ?"
                " ORDER BY e.id",
                (branch_id,),
            )
        ]
    header = {
        "algorithm": audit.ALGORITHM,
        "spec": audit.BRANCH_SPEC,
        "scope": "branch",
        "branch_id": branch_id,
        "events": len(rows),
        "head": rows[-1]["hash"] if rows else audit.GENESIS,
    }
    lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(r, ensure_ascii=False) for r in rows]
    return "\n".join(lines) + "\n"


def count(path: Optional[Path] = None) -> int:
    with connect(path) as con:
        return con.execute("SELECT COUNT(*) FROM applications").fetchone()[0]


def reset(path: Optional[Path] = None) -> None:
    with connect(path) as con:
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
