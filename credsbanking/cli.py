"""``credsbanking`` command line: check schemes, validate rules, run the API.

Examples::

    credsbanking schemes
    credsbanking check --trade tailor --amount 300000 --existing --age 34 --no-default
    credsbanking check --trade tailor --amount 300000 --existing --statement data/sample_statement_sunita.csv
    credsbanking check ... --lang hi --json
    credsbanking rules validate [path/to/schemes.json]
    credsbanking rules validate --json [path/to/schemes.json]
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
from .rules_check import validate_pack, validate_rules
from .schemes import (
    load_rules,
    localized,
    match_schemes,
    pack_paths,
    rules_for,
    rules_path,
    suggest_plan,
)
from .score import _inr
from .states import state_key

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
    s.add_argument("--state", default="", help="Add the schemes of this state, e.g. Gujarat")
    s.add_argument("--lang", choices=i18n.languages(), default="en")
    s.add_argument("--json", action="store_true")

    c = sub.add_parser("check", help="Check scheme eligibility (and readiness, with a statement)")
    c.add_argument("--trade", help="e.g. tailor, carpenter, kirana, dairy")
    c.add_argument("--sector", choices=["manufacturing", "trading", "services", "allied_agriculture"])
    c.add_argument("--amount", type=int, help="Loan amount in rupees")
    c.add_argument("--age", type=int)
    c.add_argument("--gender", choices=["female", "male", "other"])
    c.add_argument("--category", dest="social_category", choices=["general", "obc", "sc", "st"])
    c.add_argument("--area", choices=["urban", "rural"])
    c.add_argument("--state", default="", help="e.g. Gujarat. Also checks that state's own schemes, if there is a pack")
    c.add_argument("--years", dest="years_in_business", type=float, help="Years in this line of work")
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
    v = rsub.add_parser("validate", help="Check the rules for errors and missing translations")
    v.add_argument("path", nargs="?", type=Path, help="One file (default: the national rules and every state pack)")
    v.add_argument("--strict", action="store_true", help="Treat warnings as errors")
    v.add_argument("--json", action="store_true", help="Machine-readable output")

    au = sub.add_parser("audit", help="Check that the status history has not been edited")
    ausub = au.add_subparsers(dest="audit_cmd", required=True)
    av = ausub.add_parser("verify", help="Verify the hash chain over every status change")
    av.add_argument("--branch", help="Verify per-file chains in a branch export with this branch ID")
    av.add_argument("--anchor", help="A head hash saved earlier; fails if history up to it changed")
    av.add_argument("--file", type=Path, help="Verify an exported .jsonl file instead of the database")
    av.add_argument("--db", type=Path, help="Database path (default: CREDSBANKING_DB)")
    av.add_argument("--json", action="store_true")
    ah = ausub.add_parser("head", help="Print the latest hash, to keep somewhere outside this database")
    ah.add_argument("--db", type=Path)
    ae = ausub.add_parser("export", help="Write the full history as JSON Lines for an auditor")
    ae.add_argument("--out", type=Path, help="File to write (default: print)")
    ae.add_argument("--db", type=Path)

    k = sub.add_parser("keys", help="Encryption at rest: make, apply and rotate keys")
    ksub = k.add_subparsers(dest="keys_cmd", required=True)
    ksub.add_parser("generate", help="Print a new random key for CREDSBANKING_KEY")
    for name, help_ in (("status", "Count plain and encrypted applications, by key"),
                        ("encrypt-existing", "Encrypt every plain application with CREDSBANKING_KEY"),
                        ("rotate", "Re-wrap every data key under CREDSBANKING_KEY (old keys in CREDSBANKING_OLD_KEYS)")):
        kp = ksub.add_parser(name, help=help_)
        kp.add_argument("--db", type=Path, help="Database path (default: CREDSBANKING_DB)")

    a = sub.add_parser("api", help="Run the REST API (needs fastapi and uvicorn)")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8000)
    a.add_argument("--reload", action="store_true")
    return p


def _applicant(args: argparse.Namespace) -> Applicant:
    return Applicant(trade=args.trade, sector=args.sector, loan_amount=args.amount, age=args.age, gender=args.gender,
                     social_category=args.social_category, area=args.area, is_new_unit=args.is_new_unit,
                     udyam_registered=args.udyam, has_default=args.default,
                     vishwakarma_trained=args.vishwakarma_trained, state=args.state,
                     years_in_business=args.years_in_business)


def cmd_schemes(args: argparse.Namespace, out) -> int:
    rules = rules_for(args.state)
    if args.json:
        items = [
            {**s, "pack": state_key(s["pack"]["state"]) if s.get("pack") else "national",
             "rules_checked_on": (s.get("pack") or rules).get("checked_on", "")}
            for s in rules["schemes"]
        ]
        if args.lang != "en":
            items = [
                {**s, **{k: localized(s, k, args.lang) for k in ("name", "summary", "benefit") if k in s}}
                for s in items
            ]
        json.dump(items, out, ensure_ascii=False, indent=2)
        out.write("\n")
        return 0
    out.write(f"Rules checked on {rules.get('checked_on', '?')}\n\n")
    for s in rules["schemes"]:
        cap = f"up to {_inr(s['max_amount'])}" if s.get("max_amount") else ""
        rate = f"~{s['indicative_rate']}%" if s.get("indicative_rate") else ""
        out.write(f"• {localized(s, 'name', args.lang)}  [{s['kind']}] {cap} {rate}\n"
                  f"  {localized(s, 'summary', args.lang)}\n")
        if s.get("pack"):
            out.write(f"  rules: {s['pack']['state']} pack, checked on {s['pack']['checked_on']}\n")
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
        score_data = asdict(a.score)
        score_data["emi"] = score_data["emi"] / 100
        payload.update(profile=asdict(a.profile), score=score_data)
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
        out.write(f"    rules: {r.pack_name + ' pack' if r.pack_name else 'national'}, checked on {r.rules_checked_on}\n")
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
    packs = {} if args.path else pack_paths()
    if args.path and args.path.resolve().parent == (rules_path().parent / "packs").resolve():
        packs, path = {args.path.stem: args.path}, None
    found = {"path": str(args.path or path), "schemes": 0, "errors": [], "warnings": []}
    taken: dict[str, str] = {}
    worst = 0

    def say(text: str) -> None:
        if not args.json:
            out.write(text + "\n")

    for name, file in [(None, path)] * (path is not None) + list(packs.items()):
        # With several files in one list, a pack's problems need to say which pack they are in.
        where = f"{file.name}: " if name and not args.path else ""
        try:
            rules = load_rules(file)
        except (OSError, ValueError) as exc:
            found["errors"].append(f"couldn't read {file}: {exc}")
            say(f"✗ couldn't read {file}: {exc}")
            worst = 2
            continue
        if name is None:
            report = validate_rules(rules)
            if report.ok:
                taken.update({f"id {s['id']}": file.name for s in rules["schemes"]})
        else:
            report = validate_pack(rules, name, taken=taken)
        for e in report.errors:
            say(f"ERROR   {e}")
        for w in report.warnings:
            say(f"warning {w}")
        failed = bool(report.errors) or (args.strict and bool(report.warnings))
        n = len(rules["schemes"]) if isinstance(rules, dict) and isinstance(rules.get("schemes"), list) else 0
        say(f"{'✗' if failed else '✓'} {file}: {n} schemes, {len(report.errors)} errors, "
            f"{len(report.warnings)} warnings")
        found["schemes"] += n
        found["errors"] += [where + e for e in report.errors]
        found["warnings"] += [where + w for w in report.warnings]
        worst = max(worst, int(failed))
    if args.json:
        out.write(json.dumps(found, ensure_ascii=False) + "\n")
    return worst


def cmd_api(args: argparse.Namespace, out) -> int:
    try:
        import uvicorn
    except ImportError:
        out.write("The API needs extra packages: pip install -r requirements.txt\n")
        return 2
    uvicorn.run("credsbanking.api:app", host=args.host, port=args.port, reload=args.reload)
    return 0


def cmd_audit(args: argparse.Namespace, out) -> int:
    from . import audit, store
    if args.audit_cmd == "verify":
        if args.file:
            header, rows = audit.read_export(args.file.read_text(encoding="utf-8"))
            if args.branch is not None:
                if (args.anchor or header.get("scope") != "branch" or header.get("branch_id") != args.branch
                        or header.get("spec") != audit.BRANCH_SPEC):
                    print("Expected a matching branch export without a global anchor.", file=out)
                    return 1
            elif "branch_id" in header or "scope" in header:
                print("Branch exports require --branch ID for per-file verification.", file=out)
                return 1
            report = audit.verify_rows(rows, anchor=args.anchor, per_file=args.branch is not None)
            if header.get("events") != report.events:
                report.problems.append("the header event count does not match the export")
                report.ok = False
            if header.get("head") != report.head:
                report.problems.append("the export's header head does not match its last event")
                report.ok = False
        else:
            if args.branch is not None:
                print("--branch requires --file.", file=out)
                return 1
            with store.connect(args.db) as con:
                report = audit.verify(con, anchor=args.anchor)
        if args.json:
            result = report.as_dict()
            if args.branch is not None:
                result.update(scope="per-file", branch_id=args.branch)
            print(json.dumps(result, indent=2), file=out)
        elif report.ok:
            label = "Per-file chains verified" if args.branch is not None else "History verified"
            print(f"{label}: {report.events} events, chain intact. Head {report.head}", file=out)
        else:
            print(f"History check FAILED ({len(report.problems)} problems in {report.events} events):", file=out)
            for line in report.problems:
                print(f"  - {line}", file=out)
        return 0 if report.ok else 1
    with store.connect(args.db) as con:
        if args.audit_cmd == "head":
            print(audit.head(con), file=out)
            return 0
        text = audit.export(con)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
        print(f"Wrote {args.out} ({text.count(chr(10)) - 1} events)", file=out)
    else:
        out.write(text)
    return 0


def cmd_keys(args: argparse.Namespace, out) -> int:
    from . import crypto, store
    try:
        if args.keys_cmd == "generate":
            print(crypto.generate_key(), file=out)
            print("Keep it in a secret store. Losing it makes encrypted applications unreadable.", file=sys.stderr)
            return 0
        if args.keys_cmd == "status":
            st = store.encryption_status(args.db)
            current = crypto.provider().current_id()
            print(f"Current key: {current or 'none (CREDSBANKING_KEY not set; new files are stored plain)'}", file=out)
            print(f"Plain applications: {st['plain']}", file=out)
            for kid, n in sorted(st["by_key"].items()):
                print(f"Encrypted under {kid}: {n}" + ("  (current)" if kid == current else ""), file=out)
            return 0
        if args.keys_cmd == "encrypt-existing":
            print(f"Encrypted {store.encrypt_existing(args.db)} applications.", file=out)
            return 0
        print(f"Re-wrapped {store.rotate_key(args.db)} data keys under {crypto.provider().current_id()}.", file=out)
        return 0
    except crypto.KeyError_ as e:
        print(f"error: {e}", file=out)
        return 2


def main(argv: Optional[list[str]] = None, out=None) -> int:
    out = out or sys.stdout
    args = _build_parser().parse_args(argv)
    if args.cmd == "schemes":
        return cmd_schemes(args, out)
    if args.cmd == "check":
        return cmd_check(args, out)
    if args.cmd == "rules":
        return cmd_rules_validate(args, out)
    if args.cmd == "audit":
        return cmd_audit(args, out)
    if args.cmd == "keys":
        return cmd_keys(args, out)
    return cmd_api(args, out)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
