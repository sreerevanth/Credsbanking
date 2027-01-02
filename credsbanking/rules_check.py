"""Validate ``data/schemes.json`` and the state packs so a bad edit can never reach users.

Every scheme rule Credsbanking shows must be well-formed and cite an official source.
This module checks the structure; ``tests/test_rules_check.py`` and CI run it on
every pull request, and contributors can run it locally::

    credsbanking rules validate            # checks data/schemes.json and every pack in data/packs
    credsbanking rules validate my.json    # checks another file

``validate_rules`` returns two lists: **errors** (the file is unsafe to use) and
**warnings** (it works, but something is missing, such as a Hindi translation).
"""

from __future__ import annotations

from dataclasses import dataclass, field, fields
from datetime import date
from typing import Any

from . import i18n
from .models import Applicant
from .states import STATES, state_key

OPERATORS = {"eq", "in", "gte", "lte", "between"}
KINDS = {"loan", "guarantee"}
APPLICANT_FIELDS = {f.name for f in fields(Applicant)}

REQUIRED_SCHEME_KEYS = ("id", "scheme", "name", "kind", "summary", "benefit", "apply_via", "sources", "criteria")
TRANSLATED_SCHEME_KEYS = ("name", "summary", "benefit", "apply_via", "status_note")
REQUIRED_CRITERION_KEYS = ("id", "text", "check")
LANGUAGES = tuple(code for code in i18n.languages() if code != "en")  # every language with a locale file
MAX_AGE_DAYS = 180    # warn when the rules haven't been re-checked for ~6 months


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _check_condition(cond: Any, where: str, report: Report) -> None:
    if not isinstance(cond, dict):
        report.errors.append(f"{where}: a check must be an object")
        return
    if "any" in cond:
        group = cond["any"]
        if not isinstance(group, list) or not group:
            report.errors.append(f"{where}: 'any' must be a non-empty list of checks")
            return
        for i, sub in enumerate(group):
            _check_condition(sub, f"{where}.any[{i}]", report)
        return

    missing = [key for key in ("field", "op", "value") if key not in cond]
    if missing:
        report.errors.extend(f"{where}: missing '{key}'" for key in missing)
        return

    fld, op, value = cond["field"], cond["op"], cond["value"]
    if fld not in APPLICANT_FIELDS:
        report.errors.append(f"{where}: unknown field '{fld}' (must be one of the Applicant fields in models.py)")
    if op not in OPERATORS:
        report.errors.append(f"{where}: unknown operator '{op}' (use one of {sorted(OPERATORS)})")
    elif op == "in" and (not isinstance(value, list) or not value):
        report.errors.append(f"{where}: 'in' needs a non-empty list")
    elif op == "between":
        if not (isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value)):
            report.errors.append(f"{where}: 'between' needs [low, high] numbers")
        elif value[0] > value[1]:
            report.errors.append(f"{where}: 'between' low {value[0]} is above high {value[1]}")
    elif op in {"gte", "lte"} and not isinstance(value, (int, float)):
        report.errors.append(f"{where}: '{op}' needs a number")


def _check_sources(scheme: dict, where: str, report: Report) -> int:
    sources = scheme.get("sources")
    if not isinstance(sources, list) or not sources:
        report.errors.append(f"{where}: every scheme needs at least one official source")
        return 0
    for i, src in enumerate(sources):
        if not isinstance(src, dict) or not src.get("title") or not src.get("url"):
            report.errors.append(f"{where}.sources[{i}]: needs a 'title' and a 'url'")
        elif not str(src["url"]).startswith("https://"):
            report.errors.append(f"{where}.sources[{i}]: url must start with https://")
    return len(sources)


def validate_rules(rules: Any, *, today: date | None = None, languages: tuple[str, ...] = LANGUAGES,
                   state_pack: bool = False) -> Report:
    """Check a loaded rules document. Never raises on bad data; reports instead.

    A missing translation is a warning for each of ``languages``.
    """
    report = Report()
    if not isinstance(rules, dict) or not isinstance(rules.get("schemes"), list):
        report.errors.append("top level must be an object with a 'schemes' list")
        return report

    checked_on = rules.get("checked_on")
    if checked_on is None or checked_on == "":
        report.warnings.append("missing 'checked_on' date (when the rules were last verified)")
    elif not isinstance(checked_on, str):
        report.errors.append(f"'checked_on' must be YYYY-MM-DD, got {checked_on!r}")
    else:
        try:
            age = ((today or date.today()) - date.fromisoformat(checked_on)).days
            if age > MAX_AGE_DAYS:
                report.warnings.append(f"rules were last checked {age} days ago ({checked_on}); please re-verify")
        except (ValueError, TypeError):
            report.errors.append(f"'checked_on' must be YYYY-MM-DD, got {checked_on!r}")

    for key in ("c_expired", "c_expired_fix"):
        for lang in languages:
            if rules.get(key) and not rules.get(f"{key}_{lang}"):
                report.warnings.append(f"no '{key}_{lang}' translation")
    if any("valid_until" in s for s in rules["schemes"] if isinstance(s, dict)) and "{date}" not in rules.get("c_expired", ""):
        report.errors.append("schemes use 'valid_until', so 'c_expired' must exist and contain {date}")

    seen_ids: set[str] = set()
    for idx, scheme in enumerate(rules["schemes"]):
        sid = scheme.get("id", f"#{idx}") if isinstance(scheme, dict) else f"#{idx}"
        where = f"schemes[{sid}]"
        if not isinstance(scheme, dict):
            report.errors.append(f"{where}: must be an object")
            continue
        for key in REQUIRED_SCHEME_KEYS:
            if key not in scheme or scheme[key] in ("", None):
                report.errors.append(f"{where}: missing '{key}'")
        if sid in seen_ids:
            report.errors.append(f"{where}: duplicate id")
        seen_ids.add(sid)

        if scheme.get("kind") not in KINDS:
            report.errors.append(f"{where}: kind must be one of {sorted(KINDS)}")
        if scheme.get("kind") == "loan":
            for num in ("max_amount", "indicative_rate", "tenure_months"):
                val = scheme.get(num)
                if val is None and state_pack and num != "max_amount":
                    continue  # many states publish no rate; such a loan is shown but never put in a plan
                if val is None:
                    report.warnings.append(f"{where}: loan has no '{num}' (plans and EMIs use a default)")
                elif not isinstance(val, (int, float)) or val <= 0:
                    report.errors.append(f"{where}: '{num}' must be a positive number")

        n_sources = _check_sources(scheme, where, report)

        for key, why in (("valid_until", "it is no longer shown as eligible; check whether it was extended"),
                         ("verify_after", "please re-check this scheme against its official source")):
            if key not in scheme:
                continue
            try:
                when = date.fromisoformat(str(scheme[key]))
            except ValueError:
                report.errors.append(f"{where}: '{key}' must be YYYY-MM-DD, got {scheme[key]!r}")
                continue
            if when < (today or date.today()):
                report.warnings.append(f"{where}: {key} {when.isoformat()} has passed; {why}")

        for lang in languages:
            for key in TRANSLATED_SCHEME_KEYS:
                if scheme.get(key) and not scheme.get(f"{key}_{lang}"):
                    report.warnings.append(f"{where}: no '{key}_{lang}' translation")

        criteria = scheme.get("criteria")
        if not isinstance(criteria, list) or not criteria:
            report.errors.append(f"{where}: needs a non-empty 'criteria' list")
            continue
        crit_ids: set[str] = set()
        for c_idx, crit in enumerate(criteria):
            cwhere = f"{where}.criteria[{crit.get('id', c_idx) if isinstance(crit, dict) else c_idx}]"
            if not isinstance(crit, dict):
                report.errors.append(f"{cwhere}: must be an object")
                continue
            for key in REQUIRED_CRITERION_KEYS:
                if key not in crit:
                    report.errors.append(f"{cwhere}: missing '{key}'")
            if crit.get("id") in crit_ids:
                report.errors.append(f"{cwhere}: duplicate criterion id")
            crit_ids.add(crit.get("id"))
            if "check" in crit:
                _check_condition(crit["check"], f"{cwhere}.check", report)
            if "when" in crit:
                _check_condition(crit["when"], f"{cwhere}.when", report)
            if crit.get("otherwise", "needs_info") != "needs_info":
                report.errors.append(f"{cwhere}: 'otherwise' can only be \"needs_info\", got {crit['otherwise']!r}")
            src = crit.get("source", 0)
            if not isinstance(src, int) or not (0 <= src < max(n_sources, 1)):
                report.errors.append(f"{cwhere}: 'source' {src!r} doesn't point at one of the scheme's sources")
            for lang in languages:
                for key in ("text", "fix"):
                    if crit.get(key) and not crit.get(f"{key}_{lang}"):
                        report.warnings.append(f"{cwhere}: no '{key}_{lang}' translation")

    return report


def validate_pack(pack: Any, name: str, *, taken: dict[str, str] | None = None, today: date | None = None) -> Report:
    """Check a state pack: the same rules, and that it is clear which state it is for.

    ``name`` is its file name without ``.json``. ``taken`` maps the scheme and spelling ids of the files
    checked before it to those files; this pack's own are added to it.
    """
    wanted = pack.get("languages") if isinstance(pack, dict) else None
    known = isinstance(wanted, list) and all(lang in LANGUAGES for lang in wanted)
    report = validate_rules(pack, today=today, languages=tuple(wanted) if known else (), state_pack=True)
    if not isinstance(pack, dict) or not isinstance(pack.get("schemes"), list):
        return report

    if not pack.get("checked_on"):
        report.errors.append("a pack needs its own 'checked_on' date")
    if name not in STATES:
        report.errors.append(f"'{name}.json' is not named after a state, such as 'tamil-nadu.json'")
    elif pack.get("state") != STATES[name]:
        report.errors.append(f"'state' must be {STATES[name]!r}, got {pack.get('state')!r}")
    if not known or "hi" not in wanted:
        report.errors.append("'languages' must list the languages this pack is translated into, with at least \"hi\"")
    else:
        report.warnings.extend(f"no 'state_{lang}' translation" for lang in wanted if not pack.get(f"state_{lang}"))

    for s in pack["schemes"]:
        words = s.get("also_called", []) if isinstance(s, dict) else []
        if not isinstance(words, list) or not all(isinstance(w, str) and w.strip() for w in words):
            report.errors.append(f"schemes[{s.get('id')}]: 'also_called' must be a list of words")

    spellings = pack.get("also_written", [])
    if not isinstance(spellings, list) or not all(isinstance(s, str) and state_key(s) for s in spellings):
        report.errors.append("'also_written' must be a list of other ways to write the state")
        spellings = []
    for spelling in spellings:
        if state_key(spelling) in STATES and state_key(spelling) != name:
            report.errors.append(f"'also_written' has {spelling!r}, which is another state")

    taken = {} if taken is None else taken
    ids = [(f"schemes[{s['id']}]: duplicate id", f"id {s['id']}") for s in pack["schemes"]
           if isinstance(s, dict) and s.get("id")]
    ids += [(f"'also_written' has {s!r}", f"spelling {state_key(s)}") for s in spellings]
    for problem, key in ids:
        if taken.get(key, name) != name:
            report.errors.append(f"{problem}, already used in {taken[key]}")
        taken.setdefault(key, name)
    return report
