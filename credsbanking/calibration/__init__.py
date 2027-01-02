"""Fairness-safe readiness score calibration harness (pure Python stdlib)."""

from .harness import (
    FACTOR_KEYS,
    FEATURE_COLUMNS,
    OUTCOME_COLUMN,
    PROTECTED_COLUMNS,
    CalibrationRecord,
    CalibrationResult,
    calibration_curve,
    compare_weights,
    fit_monotonic_weights,
    load_dataset,
    roc_auc,
    run_calibration,
    write_weights,
)

__all__ = [
    "FACTOR_KEYS",
    "FEATURE_COLUMNS",
    "OUTCOME_COLUMN",
    "PROTECTED_COLUMNS",
    "CalibrationRecord",
    "CalibrationResult",
    "calibration_curve",
    "compare_weights",
    "fit_monotonic_weights",
    "load_dataset",
    "roc_auc",
    "run_calibration",
    "write_weights",
]
