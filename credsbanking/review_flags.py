"""Patterns in a statement that an officer may want to ask about. For the officer view only.

These flags are questions, not judgements. Each one names the transactions behind it, so the
officer can see exactly what triggered it. A wholesaler with one big buyer, or a shop that took
a large festival order, will trip them for ordinary reasons.

**They never feed the readiness score or scheme eligibility.** ``score.py``, ``schemes.py`` and
``profile.py`` don't import this module, ``case.analyze`` never calls it (tests check both), and the
flags aren't shown to the owner or written into the draft or the loan file the owner downloads.

False-positive risks are written up in ``research/07-review-flags.md``.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, dataclass, field
from statistics import median

ROUND_TRIP_MIN = 5_000          # rupees; smaller same-day pairs are everyday cash management
ROUND_TRIP_TOLERANCE = 0.002    # amounts within 0.2% (or ₹10) count as "the same"
ROUND_TRIP_MIN_PAIRS = 2        # unrelated pairs need to repeat; a pair with the same counterparty counts alone
CONCENTRATION_SHARE = 0.5       # one payer bringing in more than half of all money in
CONCENTRATION_MIN_CREDITS = 6
SPIKE_RATIO = 2.0               # last month's money in, against the median of the months before
SPIKE_MIN_MONTHS = 4
MAX_LISTED = 8                  # transactions listed under each flag


@dataclass
class ReviewFlag:
    code: str                   # round_trip | payer_concentration | late_spike
    title: str
    detail: str
    ask: str                    # a neutral question the officer can put to the owner
    transactions: list = field(default_factory=list)

    def as_dict(self) -> dict:
        return asdict(self)


def _row(t) -> dict:
    return {"date": t.date.isoformat(), "description": t.description, "amount": round(t.amount, 2),
            "direction": t.direction, "counterparty": t.counterparty}


def _inr(x: float) -> str:
    n = int(round(x))
    s = str(n)
    if len(s) <= 3:
        return "₹" + s
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + groups + [tail])


def _who(t) -> str:
    return (t.counterparty or "").strip().lower()


def _is_own_money(t) -> bool:
    """Cash the owner deposits, or transfers from their own accounts, aren't a 'payer'."""
    who = _who(t)
    return t.mode in ("CASH", "ATM") or "self" in who.split() or who.startswith(("cash ", "by cash"))


def _round_trips(txns: list) -> ReviewFlag | None:
    by_day = defaultdict(lambda: {"CR": [], "DR": []})
    for t in txns:
        if t.amount >= ROUND_TRIP_MIN:
            by_day[t.date][t.direction].append(t)
    pairs = []
    for day in sorted(by_day):
        outs = list(by_day[day]["DR"])
        for cr in by_day[day]["CR"]:
            close = [dr for dr in outs if abs(dr.amount - cr.amount) <= max(10, ROUND_TRIP_TOLERANCE * cr.amount)]
            same = [dr for dr in close if cr.counterparty and _who(dr) == _who(cr)]
            match = (same or close or [None])[0]
            if match:
                outs.remove(match)
                pairs.append((cr, match))
    linked = [p for p in pairs if p[0].counterparty and _who(p[0]) == _who(p[1])]
    if not linked and len(pairs) < ROUND_TRIP_MIN_PAIRS:
        return None
    total = sum(cr.amount for cr, _ in pairs)
    listed = [_row(t) for pair in pairs[:MAX_LISTED // 2] for t in pair]
    return ReviewFlag(
        "round_trip", "Same-day money in and out",
        f"{len(pairs)} time(s), money came in and about the same amount went out on the same day "
        f"({_inr(total)} in total). This can be ordinary, for example collecting for a supplier, but "
        "it adds to money in without adding to the business's own income.",
        "What were these transfers for, and who were they passed on to?", listed)


def _concentration(txns: list) -> ReviewFlag | None:
    credits = [t for t in txns if t.direction == "CR"]
    total = sum(t.amount for t in credits)
    if len(credits) < CONCENTRATION_MIN_CREDITS or total <= 0:
        return None
    by_payer = defaultdict(list)
    for t in credits:
        if t.counterparty and not _is_own_money(t):
            by_payer[_who(t)].append(t)
    if not by_payer:
        return None
    payer, rows = max(by_payer.items(), key=lambda kv: sum(t.amount for t in kv[1]))
    share = sum(t.amount for t in rows) / total
    if share <= CONCENTRATION_SHARE:
        return None
    name = rows[0].counterparty.strip()
    biggest = sorted(rows, key=lambda t: t.amount, reverse=True)[:MAX_LISTED]
    return ReviewFlag(
        "payer_concentration", "One payer brings in most of the money",
        f"{name} accounts for {round(share * 100)}% of money in ({len(rows)} of {len(credits)} credits). "
        "Steady work from one buyer is common, but repayment then depends on that relationship.",
        f"Is there an agreement or regular order with {name}, and how long has it run?",
        [_row(t) for t in biggest])


def _late_spike(txns: list) -> ReviewFlag | None:
    inflow = defaultdict(float)
    for t in txns:
        key = f"{t.date.year:04d}-{t.date.month:02d}"
        inflow.setdefault(key, 0.0)
        if t.direction == "CR":
            inflow[key] += t.amount
    months = sorted(inflow)
    if len(months) < SPIKE_MIN_MONTHS:
        return None
    last, before = months[-1], [inflow[m] for m in months[:-1]]
    base = median(before)
    if base <= 0 or inflow[last] < SPIKE_RATIO * base:
        return None
    rows = sorted((t for t in txns if t.direction == "CR" and f"{t.date.year:04d}-{t.date.month:02d}" == last),
                  key=lambda t: t.amount, reverse=True)[:MAX_LISTED]
    return ReviewFlag(
        "late_spike", "Money in jumped in the latest month",
        f"Money in for {last} was {_inr(inflow[last])}, {inflow[last] / base:.1f} times the usual "
        f"{_inr(base)} a month. A seasonal peak or a large order can explain this; the score already "
        "averages across all months.",
        "What brought in the extra money this month, and is it likely to repeat?", [_row(t) for t in rows])


def review_flags(txns: list) -> list[ReviewFlag]:
    """Every flag that applies, in a fixed order. An empty list is the usual result."""
    return [f for f in (_round_trips(txns), _concentration(txns), _late_spike(txns)) if f]
