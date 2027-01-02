"""State packs: the right one is added for the right state, and a bad one never gets through the validator."""

import copy
import io
import json
import shutil
from datetime import date

import pytest

from credsbanking import cli, schemes
from credsbanking.agent.claude_agent import TOOLS
from credsbanking.agent.offline import CaseState, OfflineAgent
from credsbanking.models import Applicant
from credsbanking.rules_check import validate_pack, validate_rules
from credsbanking.schemes import (
    DEFAULT_RULES,
    find_scheme,
    load_pack,
    load_rules,
    match_schemes,
    pack_paths,
    rules_for,
    suggest_plan,
)
from credsbanking.states import STATES, state_key

VBY = "gj_vajpayee_bankable"


def owner(**kw) -> Applicant:
    base = dict(trade="tailor", sector="manufacturing", is_new_unit=True, years_in_business=2, loan_amount=800000, age=30,
                has_default=False, prior_scheme_loan=False, state="Gujarat")
    return Applicant(**{**base, **kw})


def vby(lang="en", **kw):
    return next(r for r in match_schemes(owner(**kw), lang=lang) if r.scheme_id == VBY)


def run(*argv) -> tuple[int, str]:
    out = io.StringIO()
    return cli.main(list(argv), out=out), out.getvalue()


# --- which pack -------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("written", ["Gujarat", " gujarat ", "GUJARAT.", "GJ", "Gujrat", "गुजरात", "ગુજરાત"])
def test_a_state_is_found_however_it_is_written(written):
    assert load_pack(written)["state"] == "Gujarat"


@pytest.mark.parametrize("state", ["", "   ", "Rajasthan", "Atlantis", "../schemes", "guj"])
def test_without_a_pack_everything_stays_as_it_was(state):
    assert load_pack(state) is None
    assert rules_for(state) == load_rules()
    results = match_schemes(owner(state=state))
    assert results == match_schemes(owner(state=state), rules=load_rules())
    assert {r.pack for r in results} == {"national"} and {r.pack_name for r in results} == {""}


def test_names_of_states_survive_punctuation_and_other_scripts():
    assert state_key("Jammu & Kashmir") == "jammu-and-kashmir" and state_key("  TAMIL   Nadu") == "tamil-nadu"
    assert all(state_key(name) == key for key, name in STATES.items())
    assert state_key("हरियाणा") != state_key("हरयण")      # vowel signs are kept


def test_every_result_says_which_rules_it_comes_from():
    results = {r.scheme_id: r for r in match_schemes(owner())}
    mine, mudra = results[VBY], results["pmmy_tarun"]
    assert (mine.pack, mine.pack_name, mine.rules_checked_on) == ("gujarat", "Gujarat", load_pack("Gujarat")["checked_on"])
    assert (mudra.pack, mudra.pack_name, mudra.rules_checked_on) == ("national", "", load_rules()["checked_on"])
    assert vby(lang="hi").pack_name == "गुजरात" and vby(lang="gu").pack_name == "ગુજરાત"


def test_a_custom_rules_file_does_not_get_the_bundled_packs(tmp_path, monkeypatch):
    shutil.copy(DEFAULT_RULES, tmp_path / "mine.json")
    monkeypatch.setenv("CREDSBANKING_RULES", str(tmp_path / "mine.json"))
    assert pack_paths() == {} and load_pack("Gujarat") is None
    (tmp_path / "packs").mkdir()
    shutil.copy(DEFAULT_RULES.parent / "packs" / "gujarat.json", tmp_path / "packs")
    assert load_pack("Gujarat")["state"] == "Gujarat"


def test_find_scheme_looks_everywhere():
    assert find_scheme("pmegp")["scheme"] == "PMEGP" and find_scheme(VBY)["pack"]["state"] == "Gujarat"
    assert find_scheme("nope") is None


# --- the Gujarat rules ------------------------------------------------------------------------------------------

def test_gujarat_eligible():
    r = vby()
    assert r.status == "eligible" and r.covers_amount == 800000
    assert all(c.source_url.startswith("https://cottage.gujarat.gov.in/") for c in r.criteria)


@pytest.mark.parametrize("facts, status", [
    ({"age": 17}, "not_fit"), ({"age": 18}, "eligible"), ({"age": 65}, "eligible"), ({"age": 66}, "not_fit"),
    ({"age": None}, "needs_info"),
    ({"loan_amount": 2_500_000}, "eligible"), ({"loan_amount": 2_500_001}, "not_fit"),
    ({"sector": "services"}, "eligible"), ({"sector": "trading"}, "eligible"),
    # The resolutions don't settle these, so the answer is never "not a fit".
    ({"sector": "allied_agriculture"}, "needs_info"),
    ({"is_new_unit": False}, "needs_info"),
    ({"years_in_business": 0.5}, "needs_info"), ({"years_in_business": None}, "needs_info"),
    ({"prior_scheme_loan": True}, "needs_info"),
    # Meat and intoxicants are excluded, so a trade that may involve them is never simply eligible.
    ({"trade": "meat_shop", "sector": "trading"}, "needs_info"), ({"trade": "food_stall", "sector": "services"}, "needs_info"),
    ({"trade": None}, "needs_info"),
    # A real failure still decides, whatever else is open.
    ({"is_new_unit": False, "age": 70}, "not_fit"),
])
def test_gujarat_limits_and_open_questions(facts, status):
    r = vby(**facts)
    assert r.status == status
    if status == "needs_info" and facts != {"age": None}:  # an open point always comes with advice
        assert all(c.fix for c in r.criteria if c.status == "unknown")


def test_gujarat_says_nothing_about_gender_or_category():
    """The subsidy differs, but who can apply doesn't."""
    assert {vby(gender=g, social_category=c).status for g in ("female", "male", None) for c in ("sc", "general", None)} == {"eligible"}


def test_a_state_loan_without_an_official_rate_is_shown_but_never_planned():
    assert vby().indicative_rate is None
    for amount in (100_000, 800_000, 1_500_000, 2_500_000):
        here, there = owner(loan_amount=amount), owner(loan_amount=amount, state="Rajasthan")
        plan = suggest_plan(here, match_schemes(here))
        assert plan == suggest_plan(there, match_schemes(there))      # so the score doesn't depend on the state either
        assert all(p["rate"] for p in plan)


@pytest.mark.parametrize("known, planned", [
    ({"indicative_rate": 4.0}, False),
    ({"tenure_months": 60}, False),
    ({"indicative_rate": 4.0, "tenure_months": 60}, True),
])
def test_a_state_loan_is_planned_when_its_rate_and_its_months_are_known(known, planned):
    here = owner()
    results = match_schemes(here)
    for name, value in known.items():
        setattr(next(r for r in results if r.scheme_id == VBY), name, value)
    plan = suggest_plan(here, results)
    assert (VBY in {p["scheme_id"] for p in plan}) is planned
    assert all(p["tenure_months"] for p in plan)


# --- the validator ----------------------------------------------------------------------------------------------

@pytest.mark.parametrize("name", list(pack_paths()))
def test_bundled_packs_are_clean(name):
    pack = load_rules(pack_paths()[name])
    report = validate_pack(pack, name, today=date.fromisoformat(pack["checked_on"]))
    assert not report.errors and not report.warnings, report.errors + report.warnings


@pytest.fixture
def pack():
    return copy.deepcopy(load_pack("Gujarat"))


@pytest.mark.parametrize("change, expected", [
    (lambda p: p.pop("checked_on"), "its own 'checked_on'"),
    (lambda p: p.update(checked_on="soon"), "YYYY-MM-DD"),
    (lambda p: p.update(checked_on=20270102), "YYYY-MM-DD"),
    (lambda p: p.update(state="Goa"), "'state' must be 'Gujarat'"),
    (lambda p: p.pop("languages"), "'languages' must list"),
    (lambda p: p.update(languages=["gu"]), "'languages' must list"),
    (lambda p: p.update(languages=["hi", "xx"]), "'languages' must list"),
    (lambda p: p.update(also_written="GJ"), "'also_written' must be a list"),
    (lambda p: p.update(also_written=["Goa"]), "another state"),
    (lambda p: p["schemes"][0].pop("sources"), "at least one official source"),
    (lambda p: p["schemes"][0]["criteria"][0].update(otherwise="pass"), "'otherwise' can only be"),
    (lambda p: p["schemes"][0].update(also_called="Vajpayee"), "'also_called' must be a list"),
    (lambda p: p["schemes"][0].update(id="pmegp"), "already used in schemes.json"),
])
def test_bad_packs_are_errors(pack, change, expected):
    change(pack)
    taken = {f"id {s['id']}": "schemes.json" for s in load_rules()["schemes"]}
    report = validate_pack(pack, "gujarat", taken=taken, today=date(2027, 1, 2))
    assert any(expected in e for e in report.errors), report.errors


def test_a_pack_for_a_place_that_is_no_state(pack):
    assert any("not named after a state" in e for e in validate_pack(pack, "atlantis").errors)


def test_two_packs_cannot_share_an_id_or_a_spelling(pack):
    taken: dict[str, str] = {}
    assert validate_pack(pack, "gujarat", taken=taken).ok
    pack.update(state="Goa")
    errors = validate_pack(pack, "goa", taken=taken).errors
    assert any("duplicate id, already used in gujarat" in e for e in errors) and any("'GJ', already used in gujarat" in e for e in errors)


def test_an_old_or_untranslated_pack_only_warns(pack):
    pack["schemes"][0].pop("name_gu")
    report = validate_pack(pack, "gujarat", today=date(2028, 1, 1))
    assert report.ok and any("re-verify" in w for w in report.warnings) and any("name_gu" in w for w in report.warnings)


@pytest.mark.parametrize("garbage", [[], None, {"schemes": [42]}, {"schemes": [{"id": "a"}], "also_written": [1], "languages": "hi"}])
def test_garbage_does_not_raise(garbage):
    assert not validate_pack(garbage, "goa").ok and not validate_rules(garbage).ok


# --- command line and API ---------------------------------------------------------------------------------------

def test_cli_validates_every_pack(tmp_path, monkeypatch):
    code, out = run("rules", "validate")
    assert code == 0 and "schemes.json: 9 schemes, 0 errors" in out and "gujarat.json: 1 schemes, 0 errors" in out

    shutil.copy(DEFAULT_RULES, tmp_path / "schemes.json")
    (tmp_path / "packs").mkdir()
    (tmp_path / "packs" / "goa.json").write_text("{", encoding="utf-8")
    shutil.copy(DEFAULT_RULES.parent / "packs" / "gujarat.json", tmp_path / "packs")
    monkeypatch.setenv("CREDSBANKING_RULES", str(tmp_path / "schemes.json"))
    code, out = run("rules", "validate")
    assert code == 2 and "couldn't read" in out and "✓" in out.splitlines()[-1]      # the others are still checked
    assert run("rules", "validate", str(tmp_path / "packs" / "gujarat.json"))[0] == 0
    bad = json.loads((tmp_path / "packs" / "gujarat.json").read_text(encoding="utf-8"))
    bad["state"] = "Goa"
    (tmp_path / "packs" / "goa.json").write_text(json.dumps(bad), encoding="utf-8")
    code, out = run("rules", "validate")
    assert code == 1 and "duplicate id, already used in goa" in out


def test_cli_validates_packs_as_json(tmp_path, monkeypatch):
    data = json.loads(run("rules", "validate", "--json")[1])
    assert data["schemes"] == 10 and data["errors"] == []                            # nine national and Gujarat's

    shutil.copy(DEFAULT_RULES, tmp_path / "schemes.json")
    gujarat = tmp_path / "packs" / "gujarat.json"
    gujarat.parent.mkdir()
    bad = json.loads((DEFAULT_RULES.parent / "packs" / "gujarat.json").read_text(encoding="utf-8"))
    gujarat.write_text(json.dumps({**bad, "state": "Goa"}), encoding="utf-8")
    (gujarat.parent / "goa.json").write_text("{", encoding="utf-8")
    monkeypatch.setenv("CREDSBANKING_RULES", str(tmp_path / "schemes.json"))
    code, out = run("rules", "validate", "--json")
    data = json.loads(out)
    assert code == 2 and data["schemes"] == 10 and data["path"] == str(tmp_path / "schemes.json")
    assert len(data["errors"]) == 2 and "couldn't read" in data["errors"][0]
    assert data["errors"][1] == "gujarat.json: 'state' must be 'Gujarat', got 'Goa'"

    code, out = run("rules", "validate", str(gujarat), "--json")
    assert code == 1 and json.loads(out) == {
        "path": str(gujarat), "schemes": 1, "errors": ["'state' must be 'Gujarat', got 'Goa'"], "warnings": []}


def test_cli_shows_where_a_result_comes_from():
    args = ("check", "--sector", "manufacturing", "--amount", "800000", "--age", "30", "--new", "--years", "2")
    _, out = run(*args, "--state", "gujarat")
    checked = load_pack("Gujarat")["checked_on"]
    assert "Shri Vajpayee Bankable Yojana" in out and f"rules: Gujarat pack, checked on {checked}" in out
    assert "rules: national, checked on" in out
    assert "Vajpayee" not in run(*args)[1]
    data = json.loads(run(*args, "--state", "GJ", "--json")[1])
    assert {r["pack"] for r in data["results"]} == {"national", "gujarat"}
    listed = {s["id"]: s for s in json.loads(run("schemes", "--state", "GJ", "--lang", "hi", "--json")[1])}
    assert (listed[VBY]["pack"], listed[VBY]["rules_checked_on"]) == ("gujarat", checked) and "गुजरात" in listed[VBY]["name"]
    assert (listed["pmegp"]["pack"], listed["pmegp"]["rules_checked_on"]) == ("national", load_rules()["checked_on"])
    assert "rules: Gujarat pack" in run("schemes", "--state", "Gujarat")[1] and "Vajpayee" not in run("schemes")[1]


def test_api_shows_where_a_result_comes_from():
    pytest.importorskip("multipart")
    testclient = pytest.importorskip("fastapi.testclient")
    from credsbanking.api import create_app
    client = testclient.TestClient(create_app())
    assert client.get("/health").json()["state_packs"] == ["gujarat"]
    assert {s["pack"] for s in client.get("/v1/schemes").json()["schemes"]} == {"national"}
    mine = client.get("/v1/schemes", params={"state": "Gujarat", "lang": "hi"}).json()["schemes"][-1]
    assert mine["id"] == VBY and mine["pack"] == "gujarat" and mine["checked_on"] == load_pack("Gujarat")["checked_on"]
    assert "गुजरात" in mine["name"]
    body = {"applicant": {"state": "Gujarat", "age": 30, "loan_amount": 800000}}
    packs = {r["scheme_id"]: r["pack"] for r in client.post("/v1/eligibility", json=body).json()["results"]}
    assert packs[VBY] == "gujarat" and packs["pmegp"] == "national"


def test_offline_agent_lists_the_state_schemes(monkeypatch):
    agent = OfflineAgent(CaseState(lang="en"))
    agent.start()
    assert "Vajpayee" not in agent.handle("which schemes")[0]["text"]
    agent.s.applicant.state = "Gujarat"
    assert "Vajpayee" in agent.handle("which schemes")[0]["text"]
    assert schemes.rules_path() == DEFAULT_RULES


@pytest.mark.parametrize("lang, text, name", [
    ("en", "tell me about Shri Vajpayee Bankable Yojana", "Shri Vajpayee"), ("hi", "वाजपेयी योजना क्या है", "श्री वाजपेयी")])
def test_offline_agent_explains_a_state_scheme(lang, text, name):
    agent = OfflineAgent(CaseState(lang=lang))
    agent.start()
    assert not any("cottage.gujarat.gov.in" in r["text"] for r in agent.handle(text))      # the state isn't known yet
    agent.s.applicant.state = "Gujarat"
    answer = agent.handle(text)[0]["text"]
    assert name in answer and "cottage.gujarat.gov.in" in answer
    assert "PMEGP" in agent.handle("what is pmegp")[0]["text"]


def test_claude_tools_can_explain_a_state_scheme():
    tool = next(t for t in TOOLS if t["name"] == "explain_scheme")
    assert "enum" not in tool["input_schema"]["properties"]["scheme_id"]
