"""Officer-only debt-service ratios and statement EMI detection."""

import json
from datetime import date

import pytest

from credsbanking import case, store
from credsbanking.models import Applicant, CashFlowProfile, Transaction
from credsbanking.officer_metrics import calculate_officer_ratios, configured_thresholds
from credsbanking.score import plan_emi


def profile(*, income=10_000, surplus=1_800, months=2):
    return CashFlowProfile(
        months=months, start="2026-01", end="2026-02", avg_monthly_inflow=income,
        avg_monthly_outflow=income - surplus, avg_monthly_surplus=surplus, inflow_cv=0,
        avg_payers_per_month=0, digital_share=0, bounced_count=0, peak_months=[], low_months=[],
    )


def plan(amount=12_000):
    return [
        {"amount": amount, "rate": 10, "tenure_months": 12},
        {"amount": amount / 2, "rate": 10, "tenure_months": 12},
    ]


def transaction(desc, amount=1_200, direction="DR", *, day=1):
    return Transaction(date(2026, day, 1), desc, amount, direction, "OTHER")


def test_ratios_sum_all_proposed_emis_and_average_existing_monthly_debits():
    txns = [transaction("NACH DR LOAN EMI", day=1), transaction("ECS DEBIT", 600, day=2)]
    metrics = calculate_officer_ratios(profile(), plan(), txns)
    proposed_emi = plan_emi(plan())

    assert metrics["proposed_monthly_emi"] == pytest.approx(round(proposed_emi, 2))
    assert metrics["dscr"] == pytest.approx(round(1_800 / proposed_emi, 3))
    assert metrics["foir"] == pytest.approx(round((900 + proposed_emi) / 10_000, 3))
    assert metrics["average_monthly_existing_emi"] == 900
    assert metrics["dscr_meets_threshold"] is False
    assert metrics["foir_meets_threshold"] is True
    assert len(metrics["existing_emis"]) == 2


def test_zero_income_makes_foir_unavailable_and_no_existing_emi_is_zero():
    metrics = calculate_officer_ratios(profile(income=0), plan(), [])

    assert metrics["foir"] is None
    assert metrics["foir_meets_threshold"] is None
    assert metrics["average_monthly_existing_emi"] == 0
    assert metrics["existing_emis"] == []


def test_negative_surplus_keeps_negative_dscr_and_fails_threshold():
    metrics = calculate_officer_ratios(profile(surplus=-500), plan(), [])

    assert metrics["dscr"] == pytest.approx(round(-500 / plan_emi(plan()), 3))
    assert metrics["dscr_meets_threshold"] is False


def test_zero_proposed_emi_makes_dscr_unavailable():
    metrics = calculate_officer_ratios(profile(), plan(amount=0), [])

    assert metrics["dscr"] is None
    assert metrics["foir"] == 0


def test_only_debit_emi_nach_ecs_entries_are_listed():
    txns = [
        transaction("NACH DR LOAN EMI"),
        transaction("ECS RETURN INSUFFICIENT FUNDS", 500),
        transaction("NACH CREDIT DISBURSEMENT", direction="CR"),
        transaction("PREMIUM PAYMENT", direction="DR"),
    ]
    metrics = calculate_officer_ratios(profile(), plan(), txns)

    assert [item["description"] for item in metrics["existing_emis"]] == ["NACH DR LOAN EMI"]


def test_thresholds_are_configurable_and_validated(monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DSCR_MIN", "1.4")
    monkeypatch.setenv("CREDSBANKING_FOIR_MAX", "0.45")
    assert configured_thresholds() == (1.4, 0.45)
    monkeypatch.setenv("CREDSBANKING_FOIR_MAX", "101")
    with pytest.raises(ValueError, match="CREDSBANKING_FOIR_MAX"):
        configured_thresholds()


def test_metrics_are_saved_for_officers_not_in_the_owner_file(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "officer.db"))
    txns = [
        Transaction(date(2026, month, 10), f"UPI/CR/customer {month}", 10_000, "CR", "UPI")
        for month in (1, 2)
    ] + [transaction("NACH DR LOAN EMI")]
    applicant = Applicant(trade="tailor", loan_amount=300_000, is_new_unit=False, age=34)
    expected_score = case.analyze(applicant, txns).score
    pkg = case.build_package(applicant, txns)
    assert pkg.analysis.score == expected_score
    assert "existing_emis" not in pkg.file_json and "NACH DR" not in pkg.draft_md

    ref = store.submit(**case.submission_kwargs(pkg))
    saved = store.get(ref)
    assert saved["officer_metrics"]["existing_emis"][0]["description"] == "NACH DR LOAN EMI"
    assert json.loads(saved["file_json"])["readiness_score"]["total"] == pkg.analysis.score.total

    from fastapi.testclient import TestClient

    from credsbanking.api import create_app

    client = TestClient(create_app())
    public = client.get(f"/v1/applications/{ref}").json()
    assert "officer_metrics" not in json.dumps(public)
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKEN", "officer-test")
    officer = client.get(
        f"/v1/officer/applications/{ref}", headers={"Authorization": "Bearer officer-test"}
    ).json()
    assert officer["officer_metrics"]["existing_emis"][0]["description"] == "NACH DR LOAN EMI"


def test_synthetic_demo_files_have_readable_ratio_values(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "demo.db"))
    from credsbanking import demo_seed

    demo_seed.seed()
    apps = store.list_all()
    assert len(apps) == 6
    metrics = [store.get(app["ref"])["officer_metrics"] for app in apps]
    assert all(item["dscr"] is not None and item["foir"] is not None for item in metrics)
    anand = next(store.get(app["ref"]) for app in apps if app["business_name"] == "Anand Mobile Repairs")
    assert anand["officer_metrics"]["average_monthly_existing_emi"] == pytest.approx(3_200)


def test_officer_summary_shows_ratios_explanation_and_period(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "officer-ui.db"))
    from credsbanking import demo_seed

    demo_seed.seed()
    ref = next(app["ref"] for app in store.list_all() if app["business_name"] == "Anand Mobile Repairs")

    def render_file(selected_ref):
        import streamlit as st

        st.session_state.lang = "en"
        st.session_state.officer_sel = selected_ref
        from ui.officer import render

        render()

    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(render_file, args=(ref,), default_timeout=60).run()
    assert not at.exception, at.exception
    content = " ".join(str(item.value) for item in [*at.markdown, *at.caption])
    assert "DSCR" in content and "FOIR" in content
    assert "Surplus covers the EMI" in content
    assert "Statement period used" in content
