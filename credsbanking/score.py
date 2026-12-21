"""Explainable loan-readiness score (0–100), in every language with a locale file.

Fairness by construction: ``readiness_score`` only accepts cash-flow metrics,
registration status and a declared-default flag. It has no way to see gender,
caste category, religion or region. ``tests/test_fairness.py`` checks this.

The weights are judgement-based and NOT yet calibrated on repayment outcomes;
the result says so (``calibrated=False``).
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Optional

from . import i18n
from .models import CashFlowProfile, ReadinessScore, ScoreFactor


def _texts(lang: str) -> dict:
    return i18n.section(lang, "score")


def emi(principal: int | Decimal, annual_rate_pct: int | Decimal, months: int) -> int:
    """Calculate monthly EMI and return the amount in whole paise.

    Inputs are in rupees and percentage. Output is integer paise.
    Rounding is done once, using ROUND_HALF_UP.
    """
    principal_rupees = Decimal(str(principal))
    annual_rate = Decimal(str(annual_rate_pct))

    if principal_rupees <= 0 or months <= 0:
        return 0

    principal_paise = principal_rupees * 100
    monthly_rate = annual_rate / Decimal(1200)

    if monthly_rate == 0:
        exact_emi = principal_paise / Decimal(months)
    else:
        growth = (Decimal(1) + monthly_rate) ** months
        exact_emi = principal_paise * monthly_rate * growth / (growth - 1)

    return int(exact_emi.quantize(Decimal("1"), rounding=ROUND_HALF_UP))

def _inr(x: float) -> str:
    """Indian digit grouping: 1234567 -> ₹12,34,567."""
    n = int(round(x))
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        s = ",".join(groups) + "," + tail
    return f"{sign}₹{s}"


def readiness_score(profile: CashFlowProfile, *, udyam_registered: Optional[bool],
                    has_default: Optional[bool], monthly_emi: int, lang: str = "en") -> ReadinessScore:
    t = _texts(lang)

    def months(names):
        return i18n.months(lang, names)

    factors: list[ScoreFactor] = []

    # 1. Income stability (25)
    cv = profile.inflow_cv
    pts = 25 if cv <= 0.20 else 18 if cv <= 0.35 else 10 if cv <= 0.50 else 4
    factors.append(ScoreFactor(t["stability"], pts, 25,
                               t["stability_m"].format(cv=round(cv * 100), peak=months(profile.peak_months),
                                                       low=months(profile.low_months)),
                               "" if pts == 25 else t["stability_i"]))

    # 2. Track record (15)
    m = profile.months
    pts = 15 if m >= 12 else 8 if m >= 6 else 3
    factors.append(ScoreFactor(t["track"], pts, 15, t["track_m"].format(m=m), "" if pts == 15 else t["track_i"]))

    # 3. Repayment capacity (25)
    surplus = profile.avg_monthly_surplus
    ratio = (
    Decimal(monthly_emi) / Decimal(100) / Decimal(str(surplus))
    if surplus > 0
    else None
)
    if ratio is None:
        pts, measured = 0, t["repay_none"]
    else:
        pts = 25 if ratio <= 0.35 else 15 if ratio <= 0.50 else 8 if ratio <= 0.70 else 2
        measured = t["repay_m"].format(emi=_inr(Decimal(monthly_emi) / Decimal(100)), pct=round(ratio * 100),surplus=_inr(surplus),)
    factors.append(ScoreFactor(t["repay"], pts, 25, measured, "" if pts == 25 else t["repay_i"]))

    # 4. Customer base (10)
    payers = profile.avg_payers_per_month
    pts = 10 if payers >= 25 else 6 if payers >= 10 else 2
    factors.append(ScoreFactor(t["customers"], pts, 10, t["customers_m"].format(n=round(payers)),
                               "" if pts == 10 else t["customers_i"]))

    # 5. Digital footprint (10)
    share = profile.digital_share
    pts = 10 if share >= 0.60 else 5 if share >= 0.30 else 1
    factors.append(ScoreFactor(t["digital"], pts, 10, t["digital_m"].format(pct=round(share * 100)),
                               "" if pts == 10 else t["digital_i"]))

    # 6. Formal registration (10)
    if udyam_registered:
        factors.append(ScoreFactor(t["reg"], 10, 10, t["reg_yes"], ""))
    else:
        factors.append(ScoreFactor(t["reg"], 0, 10,
                                   t["reg_no"] if udyam_registered is False else t["reg_unknown"], t["reg_i"]))

    # 7. Clean record (5, can go negative for bounces)
    pts = 5 if has_default is False else 0
    pts = max(pts - 3 * profile.bounced_count, -10)
    status = t["clean_ok"] if has_default is False else t["clean_bad"] if has_default else t["clean_unknown"]
    factors.append(ScoreFactor(t["clean"], pts, 5, f"{status} {t['clean_bounce'].format(n=profile.bounced_count)}",
                               "" if pts == 5 else t["clean_i"]))

    total = int(max(0, min(100, round(sum(f.points for f in factors)))))
    band = t["band_hi"] if total >= 75 else t["band_mid"] if total >= 55 else t["band_lo"]
    return ReadinessScore(total=total, band=band, factors=factors, emi=monthly_emi,
                          emi_to_surplus=round(ratio, 3) if ratio is not None else None, calibrated=False)


def plan_emi(plan: list[dict]) -> int:
    return sum(
        emi(
            p["amount"],
            p["rate"] or 10,
            p["tenure_months"] or 36,
        )
        for p in plan
    )
