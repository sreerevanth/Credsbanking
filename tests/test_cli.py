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


def test_rules_validate(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDSBANKING_RULES", raising=False)
    code, text = run("rules", "validate")
    assert code == 0 and text.rstrip().splitlines()[-1].startswith("✓ ") and " schemes," in text
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"checked_on": "2026-11-20", "schemes": [{"id": "x"}]}))
    code, text = run("rules", "validate", str(bad))
    assert code == 1 and "ERROR" in text
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert run("rules", "validate", str(broken))[0] == 2


def test_rules_validate_json(tmp_path, monkeypatch):
    monkeypatch.delenv("CREDSBANKING_RULES", raising=False)
    code, text = run("rules", "validate", "--json")
    data = json.loads(text)
    assert code == 0
    assert set(data) == {"path", "schemes", "errors", "warnings"}
    assert Path(data["path"]).name == "schemes.json"
    assert Path(data["path"]).parent.name == "data"
    assert isinstance(data["schemes"], int) and data["schemes"] > 0
    assert data["errors"] == []
    assert isinstance(data["warnings"], list)

    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"checked_on": "2026-11-20", "schemes": [{"id": "x"}]}))
    code, text = run("rules", "validate", str(bad), "--json")
    data = json.loads(text)
    assert code == 1
    assert data["path"] == str(bad)
    assert data["schemes"] == 1
    assert isinstance(data["errors"], list) and data["errors"]
    assert isinstance(data["warnings"], list)
    assert all(isinstance(error, str) for error in data["errors"])

    warned = tmp_path / "warned.json"
    warned.write_text(json.dumps({"schemes": []}))
    code, text = run("rules", "validate", str(warned), "--json")
    data = json.loads(text)
    assert code == 0 and data["errors"] == [] and data["warnings"]
    code, text = run("rules", "validate", str(warned), "--strict", "--json")
    assert code == 1 and json.loads(text)["warnings"]

    missing = tmp_path / "missing.json"
    code, text = run("rules", "validate", str(missing), "--json")
    data = json.loads(text)
    assert code == 2
    assert data["path"] == str(missing)
    assert data["schemes"] == 0
    assert len(data["errors"]) == 1 and "couldn't read" in data["errors"][0]
    assert data["warnings"] == []

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    code, text = run("rules", "validate", str(broken), "--json")
    data = json.loads(text)
    assert code == 2
    assert data["path"] == str(broken)
    assert len(data["errors"]) == 1 and "couldn't read" in data["errors"][0]

    invalid_utf8 = tmp_path / "invalid-utf8.json"
    invalid_utf8.write_bytes(b'{"schemes": [], "note": "\xff"}')
    code, text = run("rules", "validate", str(invalid_utf8), "--json")
    data = json.loads(text)
    assert code == 2
    assert data["path"] == str(invalid_utf8)
    assert len(data["errors"]) == 1 and "couldn't read" in data["errors"][0]

    wrong_date_type = tmp_path / "wrong-date-type.json"
    wrong_date_type.write_text(json.dumps({"checked_on": 123, "schemes": []}))
    code, text = run("rules", "validate", str(wrong_date_type))
    assert code == 1 and "'checked_on' must be YYYY-MM-DD" in text
    code, text = run("rules", "validate", str(wrong_date_type), "--json")
    data = json.loads(text)
    assert code == 1
    assert data["path"] == str(wrong_date_type)
    assert any("'checked_on' must be YYYY-MM-DD" in error for error in data["errors"])
