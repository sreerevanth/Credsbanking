"""Deterministic scheme-eligibility engine with a citation on every criterion.

Rules live in ``data/schemes.json``. Each criterion is checked against the
applicant's facts and returns pass / fail / unknown. A scheme is:

- ``not_fit``    if any applicable criterion fails
- ``needs_info`` if none fail but at least one depends on a fact we don't have
- ``eligible``   if every applicable criterion passes

A scheme past its ``valid_until`` date is never ``eligible``: it becomes ``needs_info`` with a
criterion saying until when it was approved, and it is left out of suggested plans.

A criterion with ``"otherwise": "needs_info"`` is one where the official source doesn't settle the other
case: if its check fails, the answer is "needs info" and never "not a fit".

States run their own schemes. They live in packs (``data/packs/<state>.json``) with their own ``checked_on``
and sources, and :func:`rules_for` adds the pack of the applicant's state to the national rules.

The LLM never decides eligibility; it can only rephrase these results.
"""

from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path
from typing import Optional

from . import i18n
from .models import Applicant, CriterionResult, SchemeResult
from .states import STATES, state_key

DEFAULT_RULES = Path(__file__).resolve().parent.parent / "data" / "schemes.json"

UNKNOWN = "unknown"


def rules_path() -> Path:
    """The rules file in use: ``CREDSBANKING_RULES`` if set, else the bundled ``data/schemes.json``."""
    return Path(os.environ.get("CREDSBANKING_RULES") or DEFAULT_RULES)


def load_rules(path: Optional[Path] = None) -> dict:
    with open(path or rules_path(), encoding="utf-8") as f:
        return json.load(f)


def pack_paths() -> dict[str, Path]:
    """Every state pack by its file name. They are in ``packs/`` next to the rules file in use."""
    return {p.stem: p for p in sorted((rules_path().parent / "packs").glob("*.json"))}


def load_pack(state: str) -> Optional[dict]:
    """The pack of a state as an owner may write it ("Gujarat", "gj", "ગુજરાત"), or None."""
    key = state_key(state)
    if not key:
        return None
    paths = pack_paths()
    if key in STATES:
        return load_rules(paths[key]) if key in paths else None
    for path in paths.values():
        pack = load_rules(path)
        if key in map(state_key, pack.get("also_written", [])):
            return pack
    return None


def _with_pack(rules: dict, pack: dict) -> dict:
    """The rules with a pack's schemes added. Each of those remembers the pack that it came from."""
    origin = {k: v for k, v in pack.items() if k != "schemes"}
    return {**rules, "schemes": rules["schemes"] + [{**s, "pack": origin} for s in pack["schemes"]]}


def rules_for(state: str) -> dict:
    """The national rules, plus the pack of this state if there is one."""
    rules, pack = load_rules(), load_pack(state)
    return _with_pack(rules, pack) if pack else rules


def find_scheme(scheme_id: str) -> Optional[dict]:
    """A scheme by its id, from the national rules or any pack."""
    rules = load_rules()
    for path in pack_paths().values():
        rules = _with_pack(rules, load_rules(path))
    return next((s for s in rules["schemes"] if s["id"] == scheme_id), None)


def _check(check: dict, facts: dict):
    """Return True, False, or UNKNOWN for a single check (or an ``any`` group)."""
    if "any" in check:
        results = [_check(c, facts) for c in check["any"]]
        if any(r is True for r in results):
            return True
        if any(r == UNKNOWN for r in results):
            return UNKNOWN
        return False

    value = facts.get(check["field"])
    if value is None or value == "":
        return UNKNOWN
    op, target = check["op"], check["value"]
    if op == "eq":
        return value == target
    if op == "in":
        return value in target
    if op == "gte":
        return value >= target
    if op == "lte":
        return value <= target
    if op == "between":
        low, high = target
        return low <= value <= high
    raise ValueError(f"Unknown operator: {op}")


def _l(obj: dict, key: str, lang: str, default: str = "") -> str:
    """Pick the translated field (``key_<lang>``, e.g. ``name_bn``) when present, else English."""
    if lang != "en" and obj.get(f"{key}_{lang}"):
        return obj[f"{key}_{lang}"]
    return obj.get(key, default)


def localized(obj: dict, key: str, lang: str, default: str = "") -> str:
    """Public name for :func:`_l`: a scheme or criterion field in ``lang``, English if not translated."""
    return _l(obj, key, lang, default)


def _long_date(d: date, lang: str) -> str:
    month = d.strftime("%B")
    return f"{d.day} {i18n.section(lang, 'months').get(month, month)} {d.year}"


def expired_on(rule: dict, today: Optional[date] = None) -> Optional[date]:
    """The scheme's ``valid_until`` date if it has passed, else None."""
    until = rule.get("valid_until")
    if not until:
        return None
    until_d = date.fromisoformat(until)
    return until_d if (today or date.today()) > until_d else None


def evaluate_scheme(rule: dict, applicant: Applicant, lang: str = "en", rules: Optional[dict] = None,
                    today: Optional[date] = None) -> SchemeResult:
    facts = applicant.as_facts()
    sources = rule.get("sources", [])
    results: list[CriterionResult] = []

    for crit in rule["criteria"]:
        if "when" in crit and _check(crit["when"], facts) is not True:
            continue  # criterion doesn't apply to this applicant
        outcome = _check(crit["check"], facts)
        status = "pass" if outcome is True else ("unknown" if outcome == UNKNOWN else "fail")
        if status == "fail" and crit.get("otherwise") == "needs_info":
            status = "unknown"
        src = sources[crit.get("source", 0)] if sources else {"title": "", "url": ""}
        results.append(CriterionResult(text=_l(crit, "text", lang), status=status,
                                       source_title=src["title"], source_url=src["url"],
                                       fix=_l(crit, "fix", lang)))

    ended = expired_on(rule, today)
    if ended:
        texts = rules or load_rules()
        src = sources[0] if sources else {"title": "", "url": ""}
        results.append(CriterionResult(text=_l(texts, "c_expired", lang).format(date=_long_date(ended, lang)),
                                       status="unknown", source_title=src["title"], source_url=src["url"],
                                       fix=_l(texts, "c_expired_fix", lang)))

    if any(r.status == "fail" for r in results):
        overall = "not_fit"
    elif any(r.status == "unknown" for r in results):
        overall = "needs_info"
    else:
        overall = "eligible"

    covers = None
    if rule["kind"] == "loan" and applicant.loan_amount and rule.get("max_amount"):
        covers = min(applicant.loan_amount, rule["max_amount"])

    pack = rule.get("pack")
    return SchemeResult(
        scheme_id=rule["id"], scheme=rule["scheme"], name=_l(rule, "name", lang), kind=rule["kind"],
        status=overall, summary=_l(rule, "summary", lang), benefit=_l(rule, "benefit", lang),
        apply_via=_l(rule, "apply_via", lang), criteria=results, covers_amount=covers,
        indicative_rate=rule.get("indicative_rate"), tenure_months=rule.get("tenure_months"),
        status_note=_l(rule, "status_note", lang), expired=bool(ended),
        pack=state_key(pack["state"]) if pack else "national", pack_name=_l(pack or {}, "state", lang),
        rules_checked_on=(pack or rules or load_rules()).get("checked_on", ""),
    )


STATUS_ORDER = {"eligible": 0, "needs_info": 1, "not_fit": 2}


def match_schemes(applicant: Applicant, rules: Optional[dict] = None, lang: str = "en",
                  today: Optional[date] = None) -> list[SchemeResult]:
    """Evaluate every national scheme and those of the applicant's state. Loans first (cheapest indicative rate first), then guarantees.

    MUDRA categories that don't match the loan amount are dropped from the list
    instead of shown as "not a fit", so the owner sees one MUDRA answer.
    """
    rules = rules or rules_for(applicant.state)
    results = [evaluate_scheme(r, applicant, lang, rules=rules, today=today) for r in rules["schemes"]]

    mudra = [r for r in results if r.scheme == "PM MUDRA Yojana"]
    keep_mudra = [r for r in mudra if r.status != "not_fit"] or mudra[:1]
    results = [r for r in results if r.scheme != "PM MUDRA Yojana"] + keep_mudra

    def key(r: SchemeResult):
        return (STATUS_ORDER[r.status], r.kind != "loan", r.indicative_rate or 99)

    return sorted(results, key=key)


def suggest_plan(applicant: Applicant, results: list[SchemeResult], lang: str = "en") -> list[dict]:
    """Greedy plan: fill the loan need from the cheapest eligible / likely-eligible loans first.

    Returns [{"scheme_id", "name", "amount", "rate", "tenure_months", "status"}]. The owner decides.
    Schemes past their ``valid_until`` date are never put in a plan, and neither are state schemes
    without an ``indicative_rate`` or ``tenure_months``: nothing official says what they cost a month.
    """
    need = applicant.loan_amount or 0
    plan = []
    candidates = [r for r in results if r.kind == "loan" and r.status in ("eligible", "needs_info") and not r.expired
                  and ((r.indicative_rate and r.tenure_months) or r.pack == "national")]
    candidates.sort(key=lambda r: (r.indicative_rate or 99, STATUS_ORDER[r.status]))
    used_schemes = set()
    for r in candidates:
        if need <= 0:
            break
        if r.scheme in used_schemes:
            continue
        amount = min(need, r.covers_amount or need)
        plan.append({"scheme_id": r.scheme_id, "name": r.name, "amount": amount, "rate": r.indicative_rate,
                     "tenure_months": r.tenure_months, "status": r.status})
        used_schemes.add(r.scheme)
        need -= amount

    # A MUDRA category is chosen by the original amount; if part of the need is
    # covered elsewhere, re-pick the MUDRA category that fits the remainder.
    rules = load_rules()
    for item in plan:
        if item["scheme_id"].startswith("pmmy_"):
            for rule in rules["schemes"]:
                if rule["scheme"] != "PM MUDRA Yojana":
                    continue
                amt_rule = next(c for c in rule["criteria"] if c["id"] == "amount")["check"]["value"]
                if amt_rule[0] <= item["amount"] <= amt_rule[1]:
                    item["scheme_id"] = rule["id"]
                    item["name"] = _l(rule, "name", lang)
                    item["tenure_months"] = rule.get("tenure_months")
                    break
    return plan
