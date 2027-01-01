"""Encryption at rest: loan files are unreadable in the database without the key."""

import json
import sqlite3
from io import StringIO

import pytest

from credsbanking import crypto, store
from credsbanking.cli import main

SECRET = "Monthly surplus of Sunita's tailoring unit: 41,250"


@pytest.fixture
def key(monkeypatch):
    k = crypto.generate_key()
    monkeypatch.setenv("CREDSBANKING_KEY", k)
    monkeypatch.delenv("CREDSBANKING_OLD_KEYS", raising=False)
    crypto.set_provider(None)
    return k


def _file(path, name="Sunita Tailors"):
    return store.submit(business_name=name, owner_name="Sunita", trade="tailor", district="Bhilwara",
                        state="Rajasthan", amount=300000, score=72, band="good", plan=[],
                        file_json=json.dumps({"note": SECRET}), draft_md=f"# Draft\n{SECRET}",
                        documents=[{"key": "pan", "label": "PAN", "status": "missing"}],
                        officer_metrics={"existing_emis": [{"description": SECRET}]}, path=path)


def _raw_row(path, ref):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    row = dict(con.execute("SELECT * FROM applications WHERE ref=?", (ref,)).fetchone())
    con.close()
    return row


def test_round_trip_and_nothing_readable_in_the_database(tmp_path, key):
    path = tmp_path / "enc.db"
    ref = _file(path)
    raw = _raw_row(path, ref)
    assert SECRET.encode() not in path.read_bytes()
    assert all(raw[c].startswith(crypto.FIELD_PREFIX) for c in crypto.ENCRYPTED_COLUMNS)
    assert raw["dek"].startswith("v1:") and raw["business_name"] == "Sunita Tailors"   # listing fields stay plain
    app = store.get(ref, path)
    assert SECRET in app["draft_md"] and app["file"]["note"] == SECRET and "dek" not in app
    listed = store.list_all(path)
    assert listed[0]["missing_docs"] == 1 and "dek" not in listed[0]


def test_without_a_key_files_stay_plain(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDSBANKING_KEY", raising=False)
    crypto.set_provider(None)
    path = tmp_path / "plain.db"
    ref = _file(path)
    assert _raw_row(path, ref)["dek"] is None and SECRET in store.get(ref, path)["draft_md"]


def test_wrong_or_missing_key_fails_clearly(tmp_path, key, monkeypatch):
    path = tmp_path / "enc.db"
    ref = _file(path)
    monkeypatch.setenv("CREDSBANKING_KEY", crypto.generate_key())
    with pytest.raises(crypto.KeyError_, match="not in CREDSBANKING_KEY"):
        store.get(ref, path)
    monkeypatch.delenv("CREDSBANKING_KEY")
    with pytest.raises(crypto.KeyError_):
        store.list_all(path)


def test_a_malformed_key_is_rejected(monkeypatch):
    monkeypatch.setenv("CREDSBANKING_KEY", "too-short")
    with pytest.raises(crypto.KeyError_, match="32 random bytes"):
        crypto.provider()


def test_ciphertext_moved_to_another_row_does_not_decrypt(tmp_path, key):
    path = tmp_path / "enc.db"
    a, b = _file(path), _file(path, "Ravi Dairy")
    con = sqlite3.connect(path)
    draft_a = con.execute("SELECT draft_md FROM applications WHERE ref=?", (a,)).fetchone()[0]
    con.execute("UPDATE applications SET draft_md=? WHERE ref=?", (draft_a, b))
    con.commit()
    con.close()
    assert SECRET in store.get(a, path)["draft_md"]
    with pytest.raises(crypto.KeyError_, match="moved from another row"):
        store.get(b, path)


def test_rotation_rewraps_keys_and_retires_the_old_one(tmp_path, key, monkeypatch):
    path = tmp_path / "enc.db"
    refs = [_file(path), _file(path, "Ravi Dairy")]
    before = {r: _raw_row(path, r) for r in refs}
    new = crypto.generate_key()
    monkeypatch.setenv("CREDSBANKING_KEY", new)
    monkeypatch.setenv("CREDSBANKING_OLD_KEYS", key)
    assert store.rotate_key(path) == 2
    assert store.rotate_key(path) == 0                       # already on the new key
    for r in refs:
        after = _raw_row(path, r)
        assert after["dek"] != before[r]["dek"] and after["draft_md"] == before[r]["draft_md"]
    monkeypatch.delenv("CREDSBANKING_OLD_KEYS")              # the old key is no longer needed
    assert all(SECRET in store.get(r, path)["draft_md"] for r in refs)
    monkeypatch.setenv("CREDSBANKING_KEY", key)              # ...and no longer works
    with pytest.raises(crypto.KeyError_):
        store.get(refs[0], path)


def test_rotation_without_the_old_key_stops_without_changes(tmp_path, key, monkeypatch):
    path = tmp_path / "enc.db"
    ref = _file(path)
    before = _raw_row(path, ref)["dek"]
    monkeypatch.setenv("CREDSBANKING_KEY", crypto.generate_key())
    with pytest.raises(crypto.KeyError_):
        store.rotate_key(path)
    assert _raw_row(path, ref)["dek"] == before


def test_existing_plain_files_can_be_encrypted(tmp_path, monkeypatch):
    path = tmp_path / "mixed.db"
    monkeypatch.delenv("CREDSBANKING_KEY", raising=False)
    plain = _file(path)
    with pytest.raises(crypto.KeyError_):
        store.encrypt_existing(path)
    monkeypatch.setenv("CREDSBANKING_KEY", crypto.generate_key())
    new = _file(path, "Ravi Dairy")
    assert store.encryption_status(path)["plain"] == 1
    assert store.encrypt_existing(path) == 1 and store.encrypt_existing(path) == 0
    assert SECRET.encode() not in path.read_bytes()
    assert SECRET in store.get(plain, path)["draft_md"] and SECRET in store.get(new, path)["draft_md"]
    assert store.encryption_status(path)["plain"] == 0


def test_old_databases_get_the_key_column(tmp_path, key):
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.executescript("""CREATE TABLE applications (ref TEXT PRIMARY KEY, created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL, business_name TEXT, owner_name TEXT, trade TEXT, district TEXT, state TEXT,
        amount INTEGER, score INTEGER, band TEXT, plan_json TEXT, file_json TEXT, draft_md TEXT,
        documents_json TEXT, status TEXT NOT NULL DEFAULT 'received', officer_note TEXT DEFAULT '',
        source TEXT DEFAULT 'owner');""")
    con.commit()
    con.close()
    ref = _file(path)
    assert SECRET in store.get(ref, path)["draft_md"]


def _cli(*argv):
    out = StringIO()
    return main(list(argv), out=out), out.getvalue()


def test_keys_cli(tmp_path, key, monkeypatch):
    path = tmp_path / "cli.db"
    code, text = _cli("keys", "generate")
    assert code == 0 and len(crypto._decode_key(text.strip())) == 32
    _file(path)
    code, text = _cli("keys", "status", "--db", str(path))
    assert code == 0 and "(current)" in text and "Plain applications: 0" in text
    monkeypatch.setenv("CREDSBANKING_OLD_KEYS", key)
    monkeypatch.setenv("CREDSBANKING_KEY", crypto.generate_key())
    assert _cli("keys", "rotate", "--db", str(path)) == (0, f"Re-wrapped 1 data keys under {crypto.provider().current_id()}.\n")
    monkeypatch.delenv("CREDSBANKING_KEY")
    code, text = _cli("keys", "rotate", "--db", str(path))
    assert code == 2 and "error:" in text


class _FakeKms:
    """A KMS adapter only needs wrap/unwrap; this one keeps keys in memory."""
    def __init__(self):
        self.vault = {}

    def current_id(self):
        return "kms-test"

    def wrap(self, dek, ref):
        self.vault[ref] = dek
        return f"v1:kms-test:{ref}"

    def unwrap(self, wrapped, ref):
        return self.vault[wrapped.split(":", 2)[2]]


def test_a_kms_adapter_can_replace_the_env_key(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDSBANKING_KEY", raising=False)
    kms = _FakeKms()
    crypto.set_provider(kms)
    try:
        path = tmp_path / "kms.db"
        ref = _file(path)
        assert _raw_row(path, ref)["dek"] == f"v1:kms-test:{ref}" and ref in kms.vault
        assert SECRET in store.get(ref, path)["draft_md"]
    finally:
        crypto.set_provider(None)
