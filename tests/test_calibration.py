"""Tests for the fairness-safe readiness score calibration harness."""

from __future__ import annotations

import inspect
from pathlib import Path

import pytest

from credsbanking.calibration import (
    FACTOR_KEYS,
    PROTECTED_COLUMNS,
    calibration_curve,
    load_dataset,
    roc_auc,
    run_calibration,
)
from credsbanking.models import CashFlowProfile
from credsbanking.score import DEFAULT_WEIGHTS, load_weights, readiness_score

SYNTHETIC_CSV = Path(__file__).resolve().parent.parent / "data" / "synthetic_calibration.csv"


def _sample_profile() -> CashFlowProfile:
    return CashFlowProfile(
        months=12,
        start="2026-01",
        end="2026-12",
        avg_monthly_inflow=85000.0,
        avg_monthly_outflow=55000.0,
        avg_monthly_surplus=30000.0,
        inflow_cv=0.18,
        avg_payers_per_month=28.0,
        digital_share=0.65,
        bounced_count=0,
        peak_months=["Oct"],
        low_months=["Jul"],
    )


@pytest.mark.parametrize("col", sorted(PROTECTED_COLUMNS) + ["Gender", "CASTE", "Region "])
def test_load_dataset_rejects_protected_columns(tmp_path: Path, col: str):
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text(
        f"inflow_cv,months,emi_to_surplus,avg_payers_per_month,digital_share,udyam_registered,has_default,bounced_count,{col},repaid\n"
        "0.2,12,0.3,20,0.6,true,false,0,value,1\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="protected attribute"):
        load_dataset(bad_csv)


def test_readiness_score_signature_has_no_protected_attributes():
    params = set(inspect.signature(readiness_score).parameters)
    assert params.isdisjoint(PROTECTED_COLUMNS), params & PROTECTED_COLUMNS


def test_roc_auc_edge_cases():
    assert roc_auc([0, 0, 1, 1], [0.1, 0.2, 0.8, 0.9]) == 1.0
    assert roc_auc([0, 0, 1, 1], [0.9, 0.8, 0.2, 0.1]) == 0.0
    assert roc_auc([0, 1, 0, 1], [0.5, 0.5, 0.5, 0.5]) == 0.5
    assert roc_auc([1, 1, 1], [0.2, 0.5, 0.9]) is None


def test_calibration_curve_returns_bounded_bins():
    bins = calibration_curve([0, 0, 1, 1, 1], [0.05, 0.15, 0.65, 0.85, 1.0], bins=5)
    assert sum(b["count"] for b in bins) == 5
    for b in bins:
        assert 0.0 <= float(b["mean_predicted"]) <= 1.0
        assert 0.0 <= float(b["observed_rate"]) <= 1.0


def test_run_calibration_round_trip_with_readiness_score(tmp_path: Path):
    out = tmp_path / "calibrated_weights.json"
    result = run_calibration(SYNTHETIC_CSV, output_path=out, bins=5)

    assert result.sample_count == 48
    assert 0.0 < result.positive_rate < 1.0
    assert result.fitted_auc is not None and result.fitted_auc > 0.85
    assert result.current_auc is not None and result.current_auc > 0.85
    assert set(result.fitted_weights) == set(FACTOR_KEYS)
    assert all(w >= 0 for w in result.fitted_weights.values())
    assert pytest.approx(sum(result.fitted_weights.values()), abs=0.05) == 100.0
    assert set(result.weight_comparison) == set(FACTOR_KEYS)
    for k in FACTOR_KEYS:
        entry = result.weight_comparison[k]
        assert entry["current"] == DEFAULT_WEIGHTS[k]
        assert pytest.approx(entry["fitted"] - entry["current"], abs=0.01) == entry["delta"]

    loaded = load_weights(out)
    assert loaded["calibrated"] is True

    profile = _sample_profile()
    default_score = readiness_score(profile, udyam_registered=True, has_default=False, monthly_emi=800000)
    calibrated_score = readiness_score(
        profile, udyam_registered=True, has_default=False, monthly_emi=800000, weights=loaded
    )
    assert default_score.calibrated is False
    assert calibrated_score.calibrated is True
    assert 0 <= calibrated_score.total <= 100


def test_load_weights_rejects_protected_keys(tmp_path: Path):
    bad = tmp_path / "bad_weights.json"
    bad.write_text('{"factor_weights": {"gender": 10, "stability": 25}}', encoding="utf-8")
    with pytest.raises(ValueError, match="protected attributes"):
        load_weights(bad)
