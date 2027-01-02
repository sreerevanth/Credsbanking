"""Load non-protected calibration CSVs, fit monotonic factor weights, and report metrics.

Fairness guardrail: datasets containing any protected attribute column
(``gender``, ``social_category``, ``area``, ``district``, ``state``,
``religion``, ``caste``, ``region``) are rejected immediately with ``ValueError``.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from ..score import DEFAULT_WEIGHTS

PROTECTED_COLUMNS = frozenset(
    {
        "gender",
        "social_category",
        "area",
        "district",
        "state",
        "religion",
        "caste",
        "region",
    }
)

FACTOR_KEYS: tuple[str, ...] = (
    "stability",
    "track",
    "repay",
    "customers",
    "digital",
    "reg",
    "clean",
)

FEATURE_COLUMNS: tuple[str, ...] = (
    "inflow_cv",
    "months",
    "emi_to_surplus",
    "avg_payers_per_month",
    "digital_share",
    "udyam_registered",
    "has_default",
    "bounced_count",
)

OUTCOME_COLUMN = "repaid"


@dataclass(frozen=True)
class CalibrationRecord:
    """One anonymized observation mapped onto the 7 normalized factor signals."""

    factors: dict[str, float]
    repaid: int


@dataclass(frozen=True)
class CalibrationResult:
    sample_count: int
    positive_rate: float
    current_auc: Optional[float]
    fitted_auc: Optional[float]
    calibration_bins: list[dict[str, float | int]]
    weight_comparison: dict[str, dict[str, float]]
    fitted_weights: dict[str, float]
    intercept: float


def _normalize_column(name: str) -> str:
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def _parse_bool(value: str, column: str, row_num: int) -> bool:
    norm = value.strip().lower()
    if norm in {"1", "true", "yes", "y"}:
        return True
    if norm in {"0", "false", "no", "n"}:
        return False
    raise ValueError(f"Row {row_num}: invalid boolean value {value!r} for column '{column}'.")


def _parse_optional_bool(value: str, column: str, row_num: int) -> Optional[bool]:
    if value.strip() == "":
        return None
    return _parse_bool(value, column, row_num)


def _factor_signals(
    *,
    inflow_cv: float,
    months: int,
    emi_to_surplus: Optional[float],
    avg_payers_per_month: float,
    digital_share: float,
    udyam_registered: Optional[bool],
    has_default: Optional[bool],
    bounced_count: int,
) -> dict[str, float]:
    """Map raw cash-flow metrics onto the exact normalized factor ratios in ``score.py``."""
    stability = (25 if inflow_cv <= 0.20 else 18 if inflow_cv <= 0.35 else 10 if inflow_cv <= 0.50 else 4) / 25.0
    track = (15 if months >= 12 else 8 if months >= 6 else 3) / 15.0
    if emi_to_surplus is None or emi_to_surplus < 0:
        repay = 0.0
    else:
        repay = (
            25 if emi_to_surplus <= 0.35 else 15 if emi_to_surplus <= 0.50 else 8 if emi_to_surplus <= 0.70 else 2
        ) / 25.0
    customers = (10 if avg_payers_per_month >= 25 else 6 if avg_payers_per_month >= 10 else 2) / 10.0
    digital = (10 if digital_share >= 0.60 else 5 if digital_share >= 0.30 else 1) / 10.0
    reg = 1.0 if udyam_registered else 0.0
    clean_raw = 5 if has_default is False else 0
    clean = max(clean_raw - 3 * bounced_count, -10) / 5.0
    return {
        "stability": stability,
        "track": track,
        "repay": repay,
        "customers": customers,
        "digital": digital,
        "reg": reg,
        "clean": clean,
    }


def load_dataset(csv_path: str | Path) -> list[CalibrationRecord]:
    """Load a calibration CSV and refuse any file containing protected attribute columns."""
    path = Path(csv_path)
    with path.open("r", encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if not reader.fieldnames:
            raise ValueError("Calibration CSV has no header row.")

        normalized_headers = {_normalize_column(h) for h in reader.fieldnames if h is not None}
        forbidden = sorted(normalized_headers & PROTECTED_COLUMNS)
        if forbidden:
            raise ValueError(
                f"Refusing calibration dataset with protected attribute column(s): {', '.join(forbidden)}"
            )

        required = set(FEATURE_COLUMNS) | {OUTCOME_COLUMN}
        missing = sorted(required - normalized_headers)
        if missing:
            raise ValueError(f"Calibration CSV is missing required column(s): {', '.join(missing)}")

        records: list[CalibrationRecord] = []
        for row_num, raw_row in enumerate(reader, start=2):
            row = {_normalize_column(k): (v or "") for k, v in raw_row.items() if k is not None}
            outcome_text = row[OUTCOME_COLUMN].strip()
            if outcome_text not in {"0", "1"}:
                raise ValueError(f"Row {row_num}: '{OUTCOME_COLUMN}' must be 0 or 1, got {outcome_text!r}.")
            emi_text = row["emi_to_surplus"].strip()
            emi_ratio = None if emi_text == "" else float(emi_text)
            factors = _factor_signals(
                inflow_cv=float(row["inflow_cv"]),
                months=int(row["months"]),
                emi_to_surplus=emi_ratio,
                avg_payers_per_month=float(row["avg_payers_per_month"]),
                digital_share=float(row["digital_share"]),
                udyam_registered=_parse_optional_bool(row["udyam_registered"], "udyam_registered", row_num),
                has_default=_parse_optional_bool(row["has_default"], "has_default", row_num),
                bounced_count=int(row["bounced_count"]),
            )
            records.append(CalibrationRecord(factors=factors, repaid=int(outcome_text)))

    if not records:
        raise ValueError("Calibration CSV contains no data rows.")
    return records


def _sigmoid(z: float) -> float:
    if z >= 0:
        exp_neg = math.exp(-z)
        return 1.0 / (1.0 + exp_neg)
    exp_pos = math.exp(z)
    return exp_pos / (1.0 + exp_pos)


def _linear_score(factors: dict[str, float], weights: dict[str, float]) -> float:
    return sum(factors[k] * weights[k] for k in FACTOR_KEYS)


def fit_monotonic_weights(
    records: Sequence[CalibrationRecord],
    *,
    lr: float = 0.4,
    epochs: int = 600,
    l2: float = 0.05,
    total_scale: float = 100.0,
) -> tuple[dict[str, float], float]:
    """Fit non-negative monotonic factor weights via projected logistic regression."""
    if not records:
        raise ValueError("Cannot fit weights on an empty dataset.")
    if lr <= 0 or epochs <= 0 or total_scale <= 0 or l2 < 0:
        raise ValueError("Invalid optimization hyperparameters.")

    n = float(len(records))
    coeffs = {k: DEFAULT_WEIGHTS[k] / 25.0 for k in FACTOR_KEYS}
    bias = -0.5

    for _ in range(epochs):
        grad = {k: l2 * coeffs[k] for k in FACTOR_KEYS}
        grad_b = 0.0
        for rec in records:
            logit = bias + sum(coeffs[k] * rec.factors[k] for k in FACTOR_KEYS)
            err = _sigmoid(logit) - rec.repaid
            grad_b += err / n
            for k in FACTOR_KEYS:
                grad[k] += (err * rec.factors[k]) / n
        bias -= lr * grad_b
        for k in FACTOR_KEYS:
            # Projected gradient step enforces non-negative (monotonic) weights.
            coeffs[k] = max(0.0, coeffs[k] - lr * grad[k])

    coeff_sum = sum(coeffs.values())
    if coeff_sum <= 1e-12:
        scaled = dict(DEFAULT_WEIGHTS)
    else:
        scaled = {k: round(coeffs[k] / coeff_sum * total_scale, 2) for k in FACTOR_KEYS}
        # Adjust rounding residual on the largest weight so total equals total_scale.
        residual = round(total_scale - sum(scaled.values()), 2)
        largest = max(FACTOR_KEYS, key=lambda k: scaled[k])
        scaled[largest] = round(scaled[largest] + residual, 2)
    return scaled, round(bias, 4)


def roc_auc(y_true: Sequence[int], y_score: Sequence[float]) -> Optional[float]:
    """Compute ROC-AUC via rank-based Mann-Whitney U statistic with tie averaging."""
    if len(y_true) != len(y_score):
        raise ValueError("y_true and y_score must have the same length.")
    positives = sum(1 for y in y_true if y == 1)
    negatives = len(y_true) - positives
    if positives == 0 or negatives == 0:
        return None

    paired = sorted(zip(y_score, y_true), key=lambda pair: pair[0])
    rank_sum_pos = 0.0
    i = 0
    while i < len(paired):
        j = i + 1
        while j < len(paired) and paired[j][0] == paired[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        for k in range(i, j):
            if paired[k][1] == 1:
                rank_sum_pos += avg_rank
        i = j

    u_stat = rank_sum_pos - (positives * (positives + 1)) / 2.0
    return round(u_stat / (positives * negatives), 4)


def calibration_curve(
    y_true: Sequence[int], y_prob: Sequence[float], *, bins: int = 5
) -> list[dict[str, float | int]]:
    """Group predicted probabilities into equal-width reliability curve bins."""
    if len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must have the same length.")
    if bins <= 0:
        raise ValueError("bins must be a positive integer.")

    buckets: list[dict[str, float | int]] = []
    width = 1.0 / bins
    for b in range(bins):
        low = round(b * width, 4)
        high = round((b + 1) * width, 4)
        indices = [
            idx
            for idx, p in enumerate(y_prob)
            if (low <= p < high) or (b == bins - 1 and low <= p <= high)
        ]
        if not indices:
            continue
        mean_pred = sum(y_prob[idx] for idx in indices) / len(indices)
        obs_rate = sum(y_true[idx] for idx in indices) / len(indices)
        buckets.append(
            {
                "bin_low": low,
                "bin_high": high,
                "count": len(indices),
                "mean_predicted": round(mean_pred, 4),
                "observed_rate": round(obs_rate, 4),
            }
        )
    return buckets


def compare_weights(
    current: dict[str, float], fitted: dict[str, float]
) -> dict[str, dict[str, float]]:
    """Return per-factor delta between current and newly fitted weights."""
    return {
        k: {
            "current": round(float(current[k]), 2),
            "fitted": round(float(fitted[k]), 2),
            "delta": round(float(fitted[k]) - float(current[k]), 2),
        }
        for k in FACTOR_KEYS
    }


def write_weights(
    path: str | Path, factor_weights: dict[str, float], *, intercept: float = 0.0, metrics: Optional[dict[str, Any]] = None
) -> Path:
    """Persist calibrated factor weights in the format consumed by ``score.load_weights()``."""
    target = Path(path)
    payload: dict[str, Any] = {
        "version": "1",
        "calibrated": True,
        "factor_weights": {k: round(float(factor_weights[k]), 2) for k in FACTOR_KEYS},
        "intercept": round(float(intercept), 4),
    }
    if metrics is not None:
        payload["metrics"] = metrics
    target.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return target


def run_calibration(
    csv_path: str | Path,
    output_path: Optional[str | Path] = None,
    *,
    bins: int = 5,
    lr: float = 0.4,
    epochs: int = 600,
    l2: float = 0.05,
) -> CalibrationResult:
    """Load CSV, fit monotonic weights, evaluate AUC & calibration curve, and optionally save JSON."""
    records = load_dataset(csv_path)
    fitted_weights, intercept = fit_monotonic_weights(records, lr=lr, epochs=epochs, l2=l2)

    y_true = [r.repaid for r in records]
    current_scores = [_linear_score(r.factors, DEFAULT_WEIGHTS) for r in records]
    fitted_scores = [_linear_score(r.factors, fitted_weights) for r in records]

    # Map 0..100 score linearly around neutral midpoint for reliability curve diagnostics.
    fitted_probs = [_sigmoid((s - 50.0) / 15.0) for s in fitted_scores]

    current_auc = roc_auc(y_true, current_scores)
    fitted_auc = roc_auc(y_true, fitted_scores)
    curve = calibration_curve(y_true, fitted_probs, bins=bins)
    comparison = compare_weights(DEFAULT_WEIGHTS, fitted_weights)

    if output_path is not None:
        write_weights(
            output_path,
            fitted_weights,
            intercept=intercept,
            metrics={
                "sample_count": len(records),
                "current_auc": current_auc,
                "fitted_auc": fitted_auc,
            },
        )

    return CalibrationResult(
        sample_count=len(records),
        positive_rate=round(sum(y_true) / len(y_true), 4),
        current_auc=current_auc,
        fitted_auc=fitted_auc,
        calibration_bins=curve,
        weight_comparison=comparison,
        fitted_weights=fitted_weights,
        intercept=intercept,
    )
