"""Officer-only review flags: explainable, neutral, and never part of the score or eligibility."""

import ast
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from credsbanking import case, review_flags, store
from credsbanking.models import Applicant, Transaction
from credsbanking.review_flags import review_flags as flags_for
from credsbanking.statement import read_statement

ROOT = Path(__file__).resolve().parent.parent
SUNITA = ROOT / "data" / "sample_statement_sunita.csv"
D0 = date(2026, 6, 1)


def tx(day, amount, direction, who="", mode="UPI", desc=None):
    return Transaction(D0 + timedelta(days=day), desc or f"UPI/{who}", amount, direction, mode, who)


def steady(months=6, per_month=4, amount=9_000):
    """Several customers paying every month: nothing should stand out."""
    return [tx(m * 30 + k * 6, amount + 100 * k, "CR", f"Customer {k}") for m in range(months) for k in range(per_month)]


def codes(txns):
    return [f.code for f in flags_for(txns)]


def test_an_ordinary_statement_raises_nothing():
    assert codes(steady()) == []
    assert codes(read_statement(SUNITA)) == []


def test_same_day_in_and_out_with_the_same_counterparty():
    txns = steady() + [tx(40, 50_000, "CR", "Ramesh Traders"), tx(40, 50_000, "DR", "Ramesh Traders")]
    flags = flags_for(txns)
    assert [f.code for f in flags] == ["round_trip"]
    assert {t["amount"] for t in flags[0].transactions} == {50_000}


def test_one_coincidental_pair_with_different_people_is_ignored():
    # a customer pays ₹15,005 and the owner withdraws ₹15,000 for wages that day
    txns = steady() + [tx(40, 15_005, "CR", "Rahul Das"), tx(40, 15_000, "DR", "ATM", mode="ATM")]
    assert codes(txns) == []


def test_repeated_unrelated_pairs_are_flagged_but_small_ones_are_not():
    pairs = [tx(d, 20_000, "CR", "A Kumar") for d in (35, 65)] + [tx(d, 20_000, "DR", "B Singh") for d in (35, 65)]
    assert codes(steady() + pairs) == ["round_trip"]
    small = [tx(d, 2_000, "CR", "A Kumar") for d in (35, 65)] + [tx(d, 2_000, "DR", "B Singh") for d in (35, 65)]
    assert codes(steady() + small) == []


def test_one_payer_bringing_in_most_money():
    txns = steady(per_month=2) + [tx(m * 30 + 3, 40_000, "CR", "Amul Co-op") for m in range(6)]
    flags = flags_for(txns)
    assert [f.code for f in flags] == ["payer_concentration"]
    assert "Amul Co-op" in flags[0].detail and "Amul Co-op" in flags[0].ask


def test_the_owners_own_cash_deposits_are_not_a_payer():
    txns = steady(per_month=2) + [tx(m * 30 + 3, 40_000, "CR", "Cash Deposit By Self", mode="CASH") for m in range(6)]
    assert codes(txns) == []


def test_a_jump_in_the_latest_month():
    txns = steady() + [tx(5 * 30 + 10, 90_000, "CR", "Big Order Ltd")]
    flags = flags_for(txns)
    assert "late_spike" in [f.code for f in flags]
    spike = next(f for f in flags if f.code == "late_spike")
    assert spike.transactions[0]["amount"] == 90_000


def test_a_short_statement_has_no_spike_flag():
    txns = steady(months=3) + [tx(2 * 30 + 10, 90_000, "CR", "Big Order Ltd")]
    assert "late_spike" not in codes(txns)


@pytest.mark.parametrize("word", ["fraud", "suspicious", "illegal", "money laundering", "fake", "reject"])
def test_wording_stays_neutral(word):
    txns = (steady(per_month=2) + [tx(m * 30 + 3, 80_000, "CR", "Amul Co-op") for m in range(6)]
            + [tx(40, 50_000, "CR", "Ramesh Traders"), tx(40, 50_000, "DR", "Ramesh Traders")]
            + [tx(5 * 30 + 10, 200_000, "CR", "Big Order Ltd")])
    flags = flags_for(txns)
    assert len(flags) == 3
    text = " ".join(f.title + " " + f.detail + " " + f.ask for f in flags).lower()
    assert word not in text


def _imports(module_file):
    tree = ast.parse(Path(module_file).read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    return names


@pytest.mark.parametrize("module", ["score.py", "schemes.py", "profile.py", "explain.py", "application.py"])
def test_score_and_eligibility_code_never_imports_the_flags(module):
    assert not any("review_flags" in n for n in _imports(ROOT / "credsbanking" / module))


def test_analysis_never_calls_the_flags(monkeypatch):
    def boom(_):
        raise AssertionError("review flags reached the analysis")
    monkeypatch.setattr(review_flags, "review_flags", boom)
    monkeypatch.setattr(case, "review_flags", boom)
    applicant = Applicant(trade="tailor", sector="manufacturing", loan_amount=300000, is_new_unit=False, age=34)
    case.analyze(applicant, read_statement(SUNITA))     # would raise if the flags were consulted


def test_flags_are_stored_for_officers_only(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "flags.db"))
    txns = read_statement(SUNITA) + [tx(40, 50_000, "CR", "Ramesh Traders"), tx(40, 50_000, "DR", "Ramesh Traders")]
    applicant = Applicant(business_name="Sunita Tailors", owner_name="Sunita", trade="tailor", sector="manufacturing",
                          loan_amount=300000, is_new_unit=False, age=34, has_default=False)
    pkg = case.build_package(applicant, txns, {"aadhaar"})
    assert [f["code"] for f in pkg.review] == ["round_trip"]
    assert "round_trip" not in pkg.file_json and "Ramesh" not in pkg.draft_md    # not in what the owner downloads
    ref = store.submit(**case.submission_kwargs(pkg))
    app = store.get(ref)
    assert [f["code"] for f in app["review_flags"]] == ["round_trip"]
    assert store.list_all()[0]["n_flags"] == 1

    from fastapi.testclient import TestClient

    from credsbanking.api import create_app
    client = TestClient(create_app())
    public = client.get(f"/v1/applications/{ref}").json()
    assert "review" not in json.dumps(public) and "Ramesh" not in json.dumps(public)
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKEN", "t")
    officer = client.get(f"/v1/officer/applications/{ref}", headers={"Authorization": "Bearer t"}).json()
    assert officer["review_flags"][0]["code"] == "round_trip"
