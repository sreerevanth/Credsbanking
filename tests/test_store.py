"""Application store reference-collision handling."""

import random
import sqlite3

import pytest

from credsbanking import audit, store


def _submit(path, **kw):
    return store.submit(
        business_name="Sunita Tailors", owner_name="Sunita", trade="tailor", district="Bhilwara",
        state="Rajasthan", amount=300000, score=72, band="good", plan=[], file_json="{}",
        draft_md="", documents=[], path=path, **kw,
    )


class _RepeatingRandom(random.Random):
    """Returns a fixed sequence of digits so new_ref() collides on demand."""

    def __init__(self, first_seed: int, second_seed: int, repeat_first: int):
        super().__init__(first_seed)
        self._first = random.Random(first_seed).choices("0123456789", k=5)
        self._second = random.Random(second_seed).choices("0123456789", k=5)
        self._remaining = repeat_first

    def choices(self, population, weights=None, *, cum_weights=None, k=1):
        if self._remaining > 0:
            self._remaining -= 1
            return list(self._first)
        return list(self._second)


def test_submit_retries_on_ref_collision(tmp_path):
    path = tmp_path / "store.db"
    first_ref = _submit(path, rng=random.Random(42))
    second_ref = _submit(path, rng=_RepeatingRandom(first_seed=42, second_seed=99, repeat_first=1))
    assert second_ref != first_ref
    assert store.count(path) == 2
    with store.connect(path) as con:
        report = audit.verify(con)
        assert report.ok and report.events == 2


def test_submit_raises_after_exhausting_ref_retries(tmp_path):
    path = tmp_path / "store.db"
    _submit(path, rng=random.Random(42))
    with pytest.raises(RuntimeError, match="5 retries"):
        _submit(path, rng=_RepeatingRandom(first_seed=42, second_seed=99, repeat_first=10))
    assert store.count(path) == 1
    with store.connect(path) as con:
        assert audit.verify(con).events == 1


def test_submit_does_not_retry_explicit_ref(tmp_path):
    path = tmp_path / "store.db"
    _submit(path, ref="CB-2612-00001")
    with pytest.raises(sqlite3.IntegrityError):
        _submit(path, ref="CB-2612-00001")
    assert store.count(path) == 1
