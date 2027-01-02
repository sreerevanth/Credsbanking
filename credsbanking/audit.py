"""Tamper-evident history for status changes.

Every row in ``events`` carries two SHA-256 links:

* ``prev_hash``: the ``hash`` of the row before it in the whole table (global chain), and
* ``ref_prev_hash``: the ``hash`` of the row before it for the same application (per-file chain).

``hash`` covers the row's own id and content plus both links, so an edited, deleted or reordered
event breaks the chain at that point. Anyone with the database can recompute every hash, so the
chain proves nothing on its own against someone who rewrites all of it: keep the current head
(``credsbanking audit head``) somewhere else, such as a ticket, an email to compliance or a
signed log, and check later exports against it with ``--anchor``.

The algorithm is deliberately small so an auditor can re-implement it from ``export()`` output.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Optional

ALGORITHM = "credsbanking-audit-v1"
GENESIS = "0" * 64
FIELDS = ("id", "ref", "at", "status", "note", "actor")

SPEC = (
    "hash = sha256(utf8(json.dumps([algorithm, id, ref, at, status, note, actor, prev_hash, ref_prev_hash], "
    "ensure_ascii=False, separators=(',', ':')))). Rows are in id order. prev_hash is the hash of the previous "
    "row (or 64 zeros for the first); ref_prev_hash is the hash of the previous row with the same ref (or 64 zeros)."
)


BRANCH_SPEC = (
    "Per-application chains only. prev_hash is the original global predecessor and may refer to "
    "an omitted event. Check each ref_prev_hash and recompute every event hash with its stored links. "
    "The last included hash is not a global anchor."
)


def event_hash(row: dict, prev_hash: str, ref_prev_hash: str) -> str:
    payload = [ALGORITHM, int(row["id"]), row["ref"], row["at"], row["status"], row["note"] or "",
               row["actor"] or "", prev_hash, ref_prev_hash]
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def migrate(con: sqlite3.Connection) -> None:
    """Add the hash columns to an older database and seal rows written before they existed."""
    cols = {r[1] for r in con.execute("PRAGMA table_info(events)")}
    added = False
    for col in ("prev_hash", "ref_prev_hash", "hash"):
        if col not in cols:
            con.execute(f"ALTER TABLE events ADD COLUMN {col} TEXT")
            added = True
    if added or con.execute("SELECT 1 FROM events WHERE hash IS NULL LIMIT 1").fetchone():
        _seal_unsealed(con)


def _seal_unsealed(con: sqlite3.Connection) -> None:
    # Rows from before the audit log existed are sealed in id order, once, when first migrated.
    last, last_by_ref = GENESIS, {}
    for r in con.execute("SELECT * FROM events ORDER BY id").fetchall():
        r = dict(r)
        if r.get("hash"):
            last, last_by_ref[r["ref"]] = r["hash"], r["hash"]
            continue
        ref_prev = last_by_ref.get(r["ref"], GENESIS)
        h = event_hash(r, last, ref_prev)
        con.execute("UPDATE events SET prev_hash=?, ref_prev_hash=?, hash=? WHERE id=?", (last, ref_prev, h, r["id"]))
        last, last_by_ref[r["ref"]] = h, h


def append(con: sqlite3.Connection, ref: str, at: str, status: str, note: str = "", actor: str = "") -> str:
    """Insert one event linked to the chain heads. Call inside the caller's write transaction."""
    if not con.in_transaction:
        con.execute("BEGIN IMMEDIATE")  # hold the write lock while reading the heads
    row = con.execute("SELECT hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
    prev = row[0] if row else GENESIS
    row = con.execute("SELECT hash FROM events WHERE ref=? ORDER BY id DESC LIMIT 1", (ref,)).fetchone()
    ref_prev = row[0] if row else GENESIS
    cur = con.execute("INSERT INTO events (ref, at, status, note, actor, prev_hash, ref_prev_hash) VALUES (?,?,?,?,?,?,?)",
                      (ref, at, status, note, actor, prev, ref_prev))
    ev = {"id": cur.lastrowid, "ref": ref, "at": at, "status": status, "note": note, "actor": actor}
    h = event_hash(ev, prev, ref_prev)
    con.execute("UPDATE events SET hash=? WHERE id=?", (h, cur.lastrowid))
    return h


@dataclass
class Report:
    ok: bool
    events: int
    head: str
    problems: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {"ok": self.ok, "events": self.events, "head": self.head, "problems": self.problems}


def verify_rows(rows: Iterable[dict], anchor: Optional[str] = None, ref: Optional[str] = None,
                *, per_file: bool = False) -> Report:
    """Check a sequence of event rows (id order). With ``ref``, only that file's chain is required."""
    rows = sorted(rows, key=lambda r: int(r["id"]))
    problems: list[str] = []
    last, last_by_ref = GENESIS, {}
    last_id = 0
    seen_anchor = anchor is None or anchor == GENESIS   # the head of an empty history anchors nothing
    for r in rows:
        rid = int(r["id"])
        if rid <= last_id:
            problems.append(f"event {rid}: id out of order")
        last_id = rid
        expect_ref_prev = last_by_ref.get(r["ref"], GENESIS)
        if not per_file and ref is None and r.get("prev_hash") != last:
            problems.append(f"event {rid} ({r['ref']}): previous-event link is broken (an event before it was "
                            "edited, removed or moved)")
        if r.get("ref_prev_hash") != expect_ref_prev:
            problems.append(f"event {rid} ({r['ref']}): link to this file's previous event is broken")
        if event_hash(r, r.get("prev_hash") or "", r.get("ref_prev_hash") or "") != r.get("hash"):
            problems.append(f"event {rid} ({r['ref']}): content does not match its hash (edited)")
        last, last_by_ref[r["ref"]] = r.get("hash") or "", r.get("hash") or ""
        if anchor and r.get("hash") == anchor:
            seen_anchor = True
    if not seen_anchor:
        problems.append("the anchor hash is not in this history: events up to it were changed or removed")
    head = last_by_ref.get(ref, GENESIS) if ref else last
    return Report(ok=not problems, events=len(rows), head=head, problems=problems)


def _rows(con: sqlite3.Connection, ref: Optional[str] = None) -> list[dict]:
    sql = "SELECT id, ref, at, status, note, actor, prev_hash, ref_prev_hash, hash FROM events"
    args: tuple = ()
    if ref:
        sql, args = sql + " WHERE ref=?", (ref,)
    return [dict(r) for r in con.execute(sql + " ORDER BY id", args)]


def verify(con: sqlite3.Connection, anchor: Optional[str] = None) -> Report:
    return verify_rows(_rows(con), anchor=anchor)


def verify_ref(con: sqlite3.Connection, ref: str) -> Report:
    """Check one file's chain. Every stored application has at least its ``received`` event,
    so an empty history means its events were removed."""
    report = verify_rows(_rows(con, ref), ref=ref)
    exists = con.execute("SELECT 1 FROM applications WHERE ref=?", (ref,)).fetchone()
    if exists and report.events == 0:
        report.ok = False
        report.problems.append(f"{ref}: no events recorded, but every file starts with a 'received' event")
    return report


def head(con: sqlite3.Connection) -> str:
    row = con.execute("SELECT hash FROM events ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row and row[0] else GENESIS


def export(con: sqlite3.Connection) -> str:
    """JSON Lines: one header line with the algorithm, then one line per event."""
    rows = _rows(con)
    header = {"algorithm": ALGORITHM, "spec": SPEC, "events": len(rows), "head": rows[-1]["hash"] if rows else GENESIS}
    lines = [json.dumps(header, ensure_ascii=False)] + [json.dumps(r, ensure_ascii=False) for r in rows]
    return "\n".join(lines) + "\n"


def read_export(text: str) -> tuple[dict, list[dict]]:
    lines = [json.loads(line) for line in text.splitlines() if line.strip()]
    if not lines or lines[0].get("algorithm") != ALGORITHM:
        raise ValueError(f"not a {ALGORITHM} export")
    return lines[0], lines[1:]
