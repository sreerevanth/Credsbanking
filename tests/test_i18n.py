"""Every locale is complete, consistent with English, and usable end to end by the offline agent."""

import json

import pytest

from credsbanking import i18n
from credsbanking.agent.nlu import normalize, parse_amount, yes_no
from credsbanking.agent.offline import CaseState, OfflineAgent
from credsbanking.assistants import app_languages, load_assistants
from credsbanking.rules_check import validate_rules
from credsbanking.schemes import load_rules

EN = i18n.raw("en")
OTHERS = [code for code in i18n.languages() if code != "en"]
# The bank officer workspace is for bank staff; a locale may leave it to English.
OPTIONAL = ("officer.",)
# Word tables whose keys are the words themselves.
FREE = ("nlu.numbers",)


def _leaves(node, prefix=""):
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _leaves(v, f"{prefix}.{k}" if prefix else k)
    else:
        yield prefix, node


def _get(node, path):
    for part in path.split("."):
        node = node[part]
    return node


@pytest.mark.parametrize("lang", OTHERS)
def test_locale_has_exactly_the_english_keys(lang):
    loc = i18n.raw(lang)
    en_keys = {k for k in i18n.key_paths(EN) if not k.startswith(OPTIONAL)}
    loc_keys = {k for k in i18n.key_paths(loc) if not k.startswith(OPTIONAL + FREE)}
    en_keys = {k for k in en_keys if not k.startswith(FREE)}
    assert not (en_keys - loc_keys), f"{lang} is missing {sorted(en_keys - loc_keys)[:10]}"
    stray = loc_keys - i18n.key_paths(EN)
    assert not stray, f"{lang} has keys English doesn't: {sorted(stray)}"


@pytest.mark.parametrize("lang", OTHERS)
def test_placeholders_and_list_lengths_match_english(lang):
    loc = i18n.raw(lang)
    for path, value in _leaves(loc):
        if path.startswith("nlu."):
            continue
        en = _get(EN, path)
        if isinstance(en, str):
            assert isinstance(value, str) and value.strip(), f"{lang}:{path} is empty"
            mine, theirs = i18n.placeholders(value), i18n.placeholders(en)
            if path == "summary.fix":  # may name the factor or quote the tip
                assert mine and mine <= {"factor", "improve"}, f"{lang}:{path}"
            else:
                assert mine <= theirs and theirs - mine <= {"band"}, f"{lang}:{path} placeholders differ"
        elif isinstance(en, list):
            assert len(value) == len(en), f"{lang}:{path} should have {len(en)} items"


@pytest.mark.parametrize("lang", OTHERS)
def test_meta_matches_the_assistant_roster(lang):
    meta = i18n.raw(lang)["meta"]
    a = next(a for a in load_assistants() if a["lang"] == lang)
    assert meta["lang"] == lang and meta["native"] == a["language_native"]
    assert meta["dir"] == ("rtl" if lang in ("ur", "sd") else "ltr")


def test_every_app_language_has_a_locale_and_scheme_texts():
    assert set(app_languages()) <= set(i18n.languages())
    report = validate_rules(load_rules())
    translation = [w for w in report.warnings if "translation" in w]
    assert not report.errors and not translation, (report.errors + translation)[:10]


def test_missing_keys_fall_back_to_english():
    assert i18n.text("xx", "ui.nav_home") == "Home"
    assert i18n.supported("xx") == "en"


def test_digits_in_every_script_become_ascii():
    assert normalize("৩ লাখ ௫ ۷ ੨ ૪ ౬ ೮ ൯ ୧") == "3 লাখ 5 7 2 4 6 8 9 1"


@pytest.mark.parametrize("lang", [a for a in app_languages() if a != "en"])
def test_quick_reply_buttons_carry_a_whole_conversation(lang):
    """Click only the buttons the agent offers, in that language, from hello to results and beyond."""
    agent = OfflineAgent(CaseState(lang=lang))
    t = i18n.section(lang, "agent")
    replies = agent.start()
    assert replies[0]["text"].startswith(t["hello"][:12])
    replies = agent.handle(t["hello_quick"][0])          # "I'm a tailor and need ₹3 lakh"
    picks = {"q_trade": 0, "q_amount": 2, "q_new": 0, "q_statement": 0, "q_udyam": 1, "q_default": 0,
             "q_age": 0, "q_trained": 0, "q_prior": 0, "q_category": 2}
    for _ in range(14):
        last = replies[-1]
        if any(r["kind"] == "score" for r in replies):
            break
        key = next((k for k in picks if last["text"] == t[k] or ("{" in t[k] and last["text"].startswith(t[k].split("{")[0]))),
                   None)
        assert key, f"{lang}: unexpected reply {last['text'][:80]!r}"
        replies = agent.handle(t[f"{key}_quick"][picks[key]])
        assert not any(r["text"] == t["unknown"] for r in replies), f"{lang}: '{t[f'{key}_quick'][picks[key]]}' not understood"
    assert agent.s.applicant.trade == "tailor" and agent.s.applicant.loan_amount == 300000
    assert agent.s.applicant.is_new_unit is False and agent.s.applicant.udyam_registered is False
    kinds = [r["kind"] for r in replies]
    assert {"profile", "schemes", "score"} <= set(kinds), f"{lang}: never reached results"
    names = {r.name for r in agent.s.analysis.results}
    rules = load_rules()
    assert any(s.get(f"name_{lang}") in names for s in rules["schemes"]), f"{lang}: scheme names not translated"

    # every follow-up button after the results is understood
    for q in t["after_quick"]:
        out = OfflineAgent(agent.s).handle(q)
        assert out and out[0]["text"] != t["unknown"], f"{lang}: '{q}' not understood"
    # the hello buttons too (a fresh agent each time)
    for q in t["hello_quick"]:
        out = OfflineAgent(CaseState(lang=lang)).handle(q)
        assert out and out[0]["text"] != t["unknown"], f"{lang}: '{q}' not understood"


@pytest.mark.parametrize("lang", [a for a in app_languages() if a not in ("en", "hi")])
def test_amounts_and_yes_no_in_the_language(lang):
    nlu = i18n.raw(lang)["nlu"]
    lakh, thousand = nlu["units"]["lakh"][0], nlu["units"]["thousand"][0]
    assert parse_amount(f"3 {lakh}") == 300_000
    assert parse_amount(f"50 {thousand}") == 50_000
    one_and_half = next(w for w, v in nlu["numbers"].items() if v == 1.5)
    assert parse_amount(f"{one_and_half} {lakh}") == 150_000
    assert yes_no(nlu["yes"][0]) is True and yes_no(nlu["no"][0]) is False


def test_locale_words_match_at_word_starts_only():
    from credsbanking.agent.nlu import find_gender, find_new_unit, find_trade
    assert find_trade("मी महाराष्ट्रात किराणा दुकान चालवतो") == "kirana"      # हार is not inside महाराष्ट्रात
    assert find_trade("मी हार बनवतो") == "garland_maker"
    assert find_trade("मातीची भांडी बनवतो") == "potter"                        # a phrase with a space
    assert find_gender("मैं राजमिस्त्री हूँ") is None                          # स्त्री inside मिस्त्री
    assert find_new_unit("नवीन धंदा, जुना माल") is True                         # a new business selling old goods


def test_assamese_letters_ra_and_wa_parse():
    from credsbanking.agent.nlu import find_trade
    assert find_trade("মই দৰ্জী") == "tailor"            # ৰ, not Bengali র
    assert find_trade("মই ৰাজমিস্ত্ৰী") == "mason"
    assert find_trade("মই কুমাৰ") == "potter"
    assert find_trade("মোৰ ৱেল্ডিঙৰ দোকান") == "fabrication"   # ৱ, not Bengali ও/ব


def test_locales_ship_inside_the_package():
    from pathlib import Path
    assert i18n.LOCALES == Path(i18n.__file__).resolve().parent / "locales"
    assert "locales/*.json" in (Path(__file__).resolve().parents[1] / "pyproject.toml").read_text()


def test_locales_are_valid_json_with_a_newline():
    for path in i18n.LOCALES.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        json.loads(text)
        assert text.endswith("\n"), path.name
