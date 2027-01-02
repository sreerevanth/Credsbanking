"""Tests for application store reference collision retries."""

import random
import sqlite3

import pytest

from credsbanking import audit, crypto, store


class _RepeatingRandom(random.Random):
    """Random subclass that replays a fixed digit sequence `repeat` times before varying."""

    def __init__(self, repeat: int, seed: int = 42):
        super().__init__(seed)
        self._repeat = repeat
        self._calls = 0

    def choices(self, population, weights=None, *, cum_weights=None, k=1):
        self._calls += 1
        if self._calls <= self._repeat:
            return ["0"] * k
        return super().choices(population, weights=weights, cum_weights=cum_weights, k=k)


def _submit(path, *, name="Sunita Tailors", ref=None, rng=None):
    return store.submit(
        business_name=name,
        owner_name="Sunita",
        trade="tailor",
        district="Bhilwara",
        state="Rajasthan",
        amount=300000,
        score=72,
        band="good",
        plan=[],
        file_json='{"business_name": "Sunita Tailors"}',
        draft_md="Draft",
        documents=[],
        path=path,
        ref=ref,
        rng=rng,
    )


def test_submit_retries_on_ref_collision(tmp_path):
    db = tmp_path / "store.db"
    first_ref = _submit(db, rng=_RepeatingRandom(repeat=1))
    second_ref = _submit(db, name="Ravi Dairy", rng=_RepeatingRandom(repeat=3))

    assert first_ref != second_ref
    assert store.count(db) == 2

    with store.connect(db) as con:
        report = audit.verify(con)
    assert report.ok
    assert report.events == 2


def test_submit_retries_with_encryption_enabled(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_KEY", crypto.generate_key())
    db = tmp_path / "enc_store.db"

    first_ref = _submit(db, rng=_RepeatingRandom(repeat=1))
    second_ref = _submit(db, name="Ravi Dairy", rng=_RepeatingRandom(repeat=2))

    assert first_ref != second_ref
    loaded = store.get(second_ref, path=db)
    assert loaded is not None
    assert loaded["business_name"] == "Ravi Dairy"
    assert loaded["file"] == {"business_name": "Sunita Tailors"}


def test_submit_raises_after_max_retries(tmp_path):
    db = tmp_path / "exhaust.db"
    first_ref = _submit(db, rng=_RepeatingRandom(repeat=1))
    assert first_ref.endswith("-00000")

    with pytest.raises(RuntimeError, match="unique application reference"):
        _submit(db, name="Blocked", rng=_RepeatingRandom(repeat=10))

    assert store.count(db) == 1
    with store.connect(db) as con:
        events = con.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    assert events == 1


def test_submit_explicit_ref_collision_does_not_retry(tmp_path):
    db = tmp_path / "explicit.db"
    _submit(db, ref="CB-2701-12345")

    with pytest.raises(sqlite3.IntegrityError):
        _submit(db, name="Duplicate", ref="CB-2701-12345")

    assert store.count(db) == 1
