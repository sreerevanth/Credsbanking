"""Debt-service ratios and statement EMI matches for bank officers only."""

from __future__ import annotations

import math
import os
import re

from .models import CashFlowProfile, Transaction
from .score import plan_emi

_EMI_PATTERN = re.compile(r"\b(?:EMI|NACH|ECS)\b", re.I)
_RETURN_PATTERN = re.compile(r"\b(?:RETURN|BOUNCE|INSUFF|REVERSAL|DISHONOU?R|RTN)\b", re.I)
_DEFAULT_DSCR_MIN = 1.25
_DEFAULT_FOIR_MAX = 0.50


def configured_thresholds() -> tuple[float, float]:
    """Read and validate officer-only thresholds from the bank's environment config."""
    dscr_min = _threshold("CREDSBANKING_DSCR_MIN", _DEFAULT_DSCR_MIN, minimum=0)
    foir_max = _threshold("CREDSBANKING_FOIR_MAX", _DEFAULT_FOIR_MAX, minimum=0, maximum=1)
    return dscr_min, foir_max


def _threshold(name: str, default: float, *, minimum: float, maximum: float | None = None) -> float:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be a number.") from exc
    if not math.isfinite(value) or value < minimum or (maximum is not None and value > maximum):
        bounds = f"between {minimum} and {maximum}" if maximum is not None else f"at least {minimum}"
        raise ValueError(f"{name} must be {bounds}.")
    return value


def calculate_officer_ratios(
    profile: CashFlowProfile,
    plan: list[dict],
    txns: list[Transaction],
    *,
    dscr_min: float = _DEFAULT_DSCR_MIN,
    foir_max: float = _DEFAULT_FOIR_MAX,
) -> dict:
    """Calculate DSCR and FOIR without feeding either value into the owner's score."""
    matches = [
        t for t in txns
        if t.direction == "DR" and _EMI_PATTERN.search(t.description) and not _RETURN_PATTERN.search(t.description)
    ]
    proposed_emi = plan_emi(plan)
    existing_monthly = sum(t.amount for t in matches) / profile.months if profile.months else 0.0
    income = profile.avg_monthly_inflow
    surplus = profile.avg_monthly_surplus
    dscr = surplus / proposed_emi if proposed_emi > 0 else None
    foir = (existing_monthly + proposed_emi) / income if income > 0 else None

    return {
        "dscr": round(dscr, 3) if dscr is not None else None,
        "foir": round(foir, 3) if foir is not None else None,
        "dscr_meets_threshold": dscr >= dscr_min if dscr is not None else None,
        "foir_meets_threshold": foir <= foir_max if foir is not None else None,
        "dscr_min": dscr_min,
        "foir_max": foir_max,
        "average_monthly_income": income,
        "average_monthly_surplus": surplus,
        "average_monthly_existing_emi": round(existing_monthly, 2),
        "proposed_monthly_emi": round(proposed_emi, 2),
        "months": profile.months,
        "start": profile.start,
        "end": profile.end,
        "existing_emis": [
            {"date": t.date.isoformat(), "description": t.description, "amount": t.amount}
            for t in sorted(matches, key=lambda item: item.date)
        ],
    }
