"""Command line: the same cited results, readable and as JSON."""

import io
import json
from pathlib import Path

from credsbanking.cli import main

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample_statement_sunita.csv"


def run(*argv):
    out = io.StringIO()
    code = main(list(argv), out=out)
    return code, out.getvalue()


def test_schemes_lists_sources():
    code, text = run("schemes")
    assert code == 0 and "PM Vishwakarma" in text and "https://" in text


def test_schemes_hindi():
    code, text = run("schemes", "--lang", "hi")
    assert code == 0 and "पीएम विश्वकर्मा" in text and "https://" in text
    jcode, jtext = run("schemes", "--lang", "hi", "--json")
    data = json.loads(jtext)
    assert jcode == 0 and any("विश्वकर्मा" in s["name"] for s in data)


def test_check_text_and_plan():
    code, text = run("check", "--trade", "tailor", "--amount", "300000", "--existing", "--age", "34", "--no-default")
    assert code == 0
    assert "MUDRA Kishore" in text and "Cheapest-first plan" in text and "Not financial advice" in text


def test_check_json_with_statement():
    code, text = run("check", "--trade", "tailor", "--amount", "300000", "--existing", "--age", "34",
                     "--no-default", "--statement", str(SAMPLE), "--json")
    data = json.loads(text)
    assert code == 0 and 0 <= data["score"]["total"] <= 100 and data["profile"]["months"] >= 12


def test_check_hindi():
    _, text = run("check", "--trade", "tailor", "--amount", "100000", "--lang", "hi")
    assert "विश्वकर्मा" in text


def test_rules_validate(tmp_path):
    assert run("rules", "validate")[0] == 0
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"checked_on": "2026-11-20", "schemes": [{"id": "x"}]}))
    code, text = run("rules", "validate", str(bad))
    assert code == 1 and "ERROR" in text
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert run("rules", "validate", str(broken))[0] == 2
