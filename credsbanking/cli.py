"""``credsbanking`` command line: check schemes, validate rules, run the API.

Examples::

    credsbanking schemes
    credsbanking check --trade tailor --amount 300000 --existing --age 34 --no-default
    credsbanking check --trade tailor --amount 300000 --existing --statement data/sample_statement_sunita.csv
    credsbanking check ... --lang hi --json
    credsbanking rules validate [path/to/schemes.json]
    credsbanking api --port 8000
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Optional

from . import __version__, i18n
from .models import Applicant
from .rules_check import validate_rules
from .schemes import load_rules, match_schemes, rules_path, suggest_plan
from .score import _inr

STATUS_MARK = {"eligible": "✅", "needs_info": "❔", "not_fit": "✖"}
CRIT_MARK = {"pass": "✓", "fail": "✗", "unknown": "?"}


def _tri(parser: argparse.ArgumentParser, name: str, help_yes: str, help_no: str) -> None:
    """Add --name / --no-name flags that default to None ("not answered")."""
    dest = name.replace("-", "_")
    group = parser.add_mutually_exclusive_group()
    group.add_argument(f"--{name}", dest=dest, action="store_true", default=None, help=help_yes)
    group.add_argument(f"--no-{name}", dest=dest, action="store_false", help=help_no)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="credsbanking", description="Credsbanking: cited scheme checks and loan readiness.")
    p.add_argument("--version", action="version", version=f"credsbanking {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("schemes", help="List the schemes Credsbanking knows, with their sources")
    s.add_argument("--json", action="store_true")

    c = sub.add_parser("check", help="Check scheme eligibility (and readiness, with a statement)")
    c.add_argument("--trade", help="e.g. tailor, carpenter, kirana, dairy")
    c.add_argument("--sector", choices=["manufacturing", "trading", "services", "allied_agriculture"])
    c.add_argument("--amount", type=int, help="Loan amount in rupees")
    c.add_argument("--age", type=int)
    c.add_argument("--gender", choices=["female", "male", "other"])
    c.add_argument("--category", dest="social_category", choices=["general", "obc", "sc", "st"])
    c.add_argument("--area", choices=["urban", "rural"])
    unit = c.add_mutually_exclusive_group()
    unit.add_argument("--new", dest="is_new_unit", action="store_true", default=None, help="A new business")
    unit.add_argument("--existing", dest="is_new_unit", action="store_false", help="An existing business")
    _tri(c, "udyam", "Registered on Udyam", "Not registered on Udyam")
    _tri(c, "default", "Has an existing loan default", "No loan default")
    _tri(c, "vishwakarma-trained", "Completed PM Vishwakarma training", "Not yet trained")
    c.add_argument("--statement", type=Path, help="CSV or PDF bank statement for the readiness score")
    c.add_argument("--lang", choices=i18n.languages(), default="en")
    c.add_argument("--json", action="store_true", help="Machine-readable output")

    r = sub.add_parser("rules", help="Work with the scheme rules file")
    rsub = r.add_subparsers(dest="rules_cmd", required=True)
    v = rsub.add_parser("validate", help="Check a rules file for errors and missing translations")
    v.add_argument("path", nargs="?", type=Path)
    v.add_argument("--strict", action="store_true", help="Treat warnings as errors")

    a = sub.add_parser("api", help="Run the REST API (needs fastapi and uvicorn)")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8000)
    a.add_argument("--reload", action="store_true")
    return p


def _applicant(args: argparse.Namespace) -> Applicant:
    return Applicant(trade=args.trade, sector=args.sector, loan_amount=args.amount, age=args.age, gender=args.gender,
                     social_category=args.social_category, area=args.area, is_new_unit=args.is_new_unit,
                     udyam_registered=args.udyam, has_default=args.default,
                     vishwakarma_trained=args.vishwakarma_trained)


def cmd_schemes(args: argparse.Namespace, out) -> int:
    rules = load_rules()
    if args.json:
        json.dump(rules["schemes"], out, ensure_ascii=False, indent=2)
        out.write("\n")
        return 0
    out.write(f"Rules checked on {rules.get('checked_on', '?')}\n\n")
    for s in rules["schemes"]:
        cap = f"up to {_inr(s['max_amount'])}" if s.get("max_amount") else ""
        rate = f"~{s['indicative_rate']}%" if s.get("indicative_rate") else ""
        out.write(f"• {s['name']}  [{s['kind']}] {cap} {rate}\n  {s['summary']}\n")
        for src in s.get("sources", []):
            out.write(f"  ↳ {src['title']}: {src['url']}\n")
        out.write("\n")
    return 0


def cmd_check(args: argparse.Namespace, out) -> int:
    applicant = _applicant(args)
    payload: dict = {}
    if args.statement:
        from .case import analyze
        from .documents import read_statement_file

        txns = read_statement_file(args.statement.name, args.statement.read_bytes())
        a = analyze(applicant, txns, args.lang)
        results, plan = a.results, a.plan
        payload.update(profile=asdict(a.profile), score=asdict(a.score))
    else:
        results = match_schemes(applicant, lang=args.lang)
        plan = suggest_plan(applicant, results, lang=args.lang)
    payload.update(results=[asdict(r) for r in results], plan=plan)

    if args.json:
        json.dump(payload, out, ensure_ascii=False, indent=2, default=str)
        out.write("\n")
        return 0

    for r in results:
        out.write(f"{STATUS_MARK[r.status]} {r.name}: {r.status.replace('_', ' ')}\n")
        for c in r.criteria:
            out.write(f"    {CRIT_MARK[c.status]} {c.text}\n")
            if c.status != "pass" and c.fix:
                out.write(f"      → {c.fix}\n")
        if r.criteria:
            out.write(f"    source: {r.criteria[0].source_url}\n")
    if plan:
        out.write("\nCheapest-first plan:\n")
        for p in plan:
            out.write(f"  {_inr(p['amount'])} via {p['name']} at ~{p['rate']}% for {p['tenure_months']} months\n")
    if "score" in payload:
        sc = payload["score"]
        out.write(f"\nReadiness score: {sc['total']}/100 ({sc['band']}), not yet calibrated on repayment data\n")
        for f in sc["factors"]:
            out.write(f"  {f['name']}: {f['points']}/{f['max_points']}  {f['measured']}\n")
    out.write("\nNot financial advice. Confirm on the official scheme page before applying.\n")
    return 0


def cmd_rules_validate(args: argparse.Namespace, out) -> int:
    path = args.path or rules_path()
    try:
        rules = load_rules(path)
    except (OSError, json.JSONDecodeError) as exc:
        out.write(f"✗ couldn't read {path}: {exc}\n")
        return 2
    report = validate_rules(rules)
    for e in report.errors:
        out.write(f"ERROR   {e}\n")
    for w in report.warnings:
        out.write(f"warning {w}\n")
    failed = bool(report.errors) or (args.strict and bool(report.warnings))
    n = len(rules.get("schemes", [])) if isinstance(rules, dict) else 0
    out.write(f"{'✗' if failed else '✓'} {path}: {n} schemes, {len(report.errors)} errors, "
              f"{len(report.warnings)} warnings\n")
    return 1 if failed else 0


def cmd_api(args: argparse.Namespace, out) -> int:
    try:
        import uvicorn
    except ImportError:
        out.write("The API needs extra packages: pip install -r requirements.txt\n")
        return 2
    uvicorn.run("credsbanking.api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def main(argv: Optional[list[str]] = None, out=None) -> int:
    out = out or sys.stdout
    args = _build_parser().parse_args(argv)
    if args.cmd == "schemes":
        return cmd_schemes(args, out)
    if args.cmd == "check":
        return cmd_check(args, out)
    if args.cmd == "rules":
        return cmd_rules_validate(args, out)
    return cmd_api(args, out)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
