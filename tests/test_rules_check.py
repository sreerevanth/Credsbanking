"""The bundled scheme rules must always validate, and the validator must catch bad edits."""

import copy
from datetime import date

import pytest

from credsbanking.rules_check import validate_rules
from credsbanking.schemes import load_rules


@pytest.fixture
def rules():
    return copy.deepcopy(load_rules())


def test_bundled_rules_have_no_errors(rules):
    report = validate_rules(rules, today=date.fromisoformat(rules["checked_on"]))
    assert report.ok, report.errors
    # The only expected notice: PMEGP's approval ended on 31 March 2026 and its continuation is pending.
    assert report.warnings == ["schemes[pmegp]: valid_until 2026-03-31 has passed; it is no longer shown as "
                               "eligible; check whether it was extended"]


@pytest.mark.parametrize("mutate, expected", [
    (lambda r: r["schemes"][0].pop("sources"), "at least one official source"),
    (lambda r: r["schemes"][0]["sources"][0].update(url="http://example.com"), "https://"),
    (lambda r: r["schemes"][0]["criteria"][0]["check"].update(field="caste"), "unknown field 'caste'"),
    (lambda r: r["schemes"][0]["criteria"][0]["check"].update(op="contains"), "unknown operator"),
    (lambda r: r["schemes"][0]["criteria"][0].update(source=9), "doesn't point at"),
    (lambda r: r["schemes"][1].update(id=r["schemes"][0]["id"]), "duplicate id"),
    (lambda r: r["schemes"][0].update(kind="grant"), "kind must be"),
    (lambda r: r["schemes"][0].update(max_amount=-5), "positive number"),
    (lambda r: r["schemes"][0]["criteria"].append({"id": "x", "text": "x",
                                                     "check": {"field": "age", "op": "between", "value": [60, 18]}}),
     "is above high"),
    (lambda r: r.update(checked_on="20/11/2026"), "YYYY-MM-DD"),
    (lambda r: r.update(checked_on=123), "'checked_on' must be YYYY-MM-DD"),
])
def test_catches_bad_edits(rules, mutate, expected):
    mutate(rules)
    report = validate_rules(rules, today=date(2026, 11, 30))
    assert not report.ok
    assert any(expected in e for e in report.errors), report.errors


def test_missing_translation_is_a_warning_not_an_error(rules):
    rules["schemes"][0].pop("name_hi")
    report = validate_rules(rules, today=date(2026, 11, 30))
    assert report.ok
    assert any("name_hi" in w for w in report.warnings)


def test_stale_rules_warn(rules):
    report = validate_rules(rules, today=date(2028, 1, 1))
    assert any("re-verify" in w for w in report.warnings)


def test_garbage_does_not_raise():
    assert not validate_rules([]).ok
    assert not validate_rules({"schemes": [42]}).ok
    assert not validate_rules({"schemes": [{"id": "a", "criteria": [{"check": {"any": []}}]}]}).ok
