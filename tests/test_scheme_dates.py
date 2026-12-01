"""A scheme past its ``valid_until`` date is never shown as eligible and never put in a plan."""

import copy
from datetime import date

import pytest

from credsbanking.models import Applicant
from credsbanking.rules_check import validate_rules
from credsbanking.schemes import load_rules, match_schemes, suggest_plan

BEFORE, AFTER = date(2026, 3, 1), date(2026, 4, 1)      # PMEGP's approval ended on 31 March 2026


def _new_unit(**kw):
    base = dict(trade="tailor", sector="manufacturing", is_new_unit=True, loan_amount=800000, age=30,
                has_default=False, prior_scheme_loan=False, udyam_registered=True, vishwakarma_trained=False)
    return Applicant(**{**base, **kw})


def _pmegp(applicant, today, lang="en", rules=None):
    return next(r for r in match_schemes(applicant, rules=rules, lang=lang, today=today) if r.scheme_id == "pmegp")


def test_eligible_before_the_end_date_needs_info_after():
    before, after = _pmegp(_new_unit(), BEFORE), _pmegp(_new_unit(), AFTER)
    assert before.status == "eligible" and not before.expired
    assert after.status == "needs_info" and after.expired
    note = after.criteria[-1]
    assert note.status == "unknown" and "31 March 2026" in note.text and note.fix and note.source_url.startswith("https://")


@pytest.mark.parametrize("lang, month", [("hi", "मार्च"), ("ta", "மார்ச்"), ("ur", "مارچ")])
def test_the_explanation_is_translated(lang, month):
    note = _pmegp(_new_unit(), AFTER, lang=lang).criteria[-1]
    assert f"31 {month} 2026" in note.text and "Officially" not in note.text


def test_a_scheme_that_did_not_fit_still_does_not_fit():
    assert _pmegp(_new_unit(is_new_unit=False), AFTER).status == "not_fit"


def test_expired_schemes_are_left_out_of_plans():
    rules = copy.deepcopy(load_rules())
    pmegp = next(s for s in rules["schemes"] if s["id"] == "pmegp")
    pmegp["indicative_rate"] = 1.0                       # make it the cheapest loan so a plan would pick it
    applicant = _new_unit()

    def plan(today):
        return [p["scheme_id"] for p in suggest_plan(applicant, match_schemes(applicant, rules=rules, today=today))]

    assert "pmegp" in plan(BEFORE)
    assert "pmegp" not in plan(AFTER) and plan(AFTER)


def test_schemes_without_dates_are_unaffected():
    rules = load_rules()
    dated = {s["id"] for s in rules["schemes"] if "valid_until" in s}
    far_future = date(2099, 1, 1)
    for r in match_schemes(_new_unit(), today=far_future):
        assert r.expired == (r.scheme_id in dated)


def _validate(mutate, today=date(2026, 12, 1)):
    rules = copy.deepcopy(load_rules())
    mutate(rules)
    return validate_rules(rules, today=today)


def test_validator_checks_the_dates():
    bad = _validate(lambda r: r["schemes"][0].update(valid_until="31/03/2026"))
    assert any("valid_until' must be YYYY-MM-DD" in e for e in bad.errors)
    recheck = _validate(lambda r: r["schemes"][0].update(verify_after="2026-06-30"))
    assert any("verify_after 2026-06-30 has passed" in w for w in recheck.warnings)
    future = _validate(lambda r: r["schemes"][0].update(verify_after="2027-06-30"))
    assert not any("verify_after" in w for w in future.warnings)


def test_validator_needs_the_explanation_text():
    report = _validate(lambda r: r.pop("c_expired"))
    assert any("c_expired" in e for e in report.errors)
    report = _validate(lambda r: r.pop("c_expired_ta"))
    assert "no 'c_expired_ta' translation" in report.warnings
