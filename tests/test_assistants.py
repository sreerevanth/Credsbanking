"""One named assistant per language, configured in data/assistants.json."""

import json

from credsbanking.agent.claude_agent import system_prompt
from credsbanking.agent.offline import S
from credsbanking.assistants import ASSISTANTS_FILE, app_languages, assistant_for, assistant_name, load_assistants

INDIAN = {"hi", "bn", "mr", "gu", "pa", "ta", "te", "kn", "ml", "or", "as", "ur", "ne", "sd"}


def test_one_assistant_per_language():
    rows = load_assistants()
    codes = [a["lang"] for a in rows]
    assert len(codes) == len(set(codes)) == 15
    assert set(codes) == INDIAN | {"en"}
    names = [a["name"] for a in rows]
    assert len(names) == len(set(names)), "every assistant has its own name"
    for a in rows:
        for key in ("language", "language_native", "name", "name_native", "voice"):
            assert a[key], f"{a['lang']} is missing {key}"
        assert a["voice"] in {"female", "male", "any"}


def test_every_live_language_has_a_complete_locale():
    from credsbanking import i18n
    live = app_languages()
    assert live[:2] == ["en", "hi"]
    assert set(live) <= set(i18n.languages()), "an assistant marked app_text needs locales/<lang>.json"


def test_names_and_fallback():
    assert assistant_name("en") == "Maya"
    assert assistant_name("hi") == "Asha" and assistant_name("hi", native=True) == "आशा"
    assert assistant_for("xx")["lang"] == "en"


def test_agents_introduce_themselves_by_their_configured_name():
    assert "**Maya**" in S["en"]["hello"]
    assert "**आशा**" in S["hi"]["hello"]
    assert "You are Maya" in system_prompt("en")
    assert "Asha (आशा)" in system_prompt("hi") and "feminine" in system_prompt("hi")


def test_no_trace_of_the_old_name():
    from credsbanking import i18n
    text = json.dumps({code: i18n.raw(code) for code in i18n.languages()}, ensure_ascii=False)
    text += system_prompt("en") + system_prompt("hi")
    assert "Setu" not in text and "सेतु" not in text
    assert "Setu" not in ASSISTANTS_FILE.read_text(encoding="utf-8")


def test_landing_page_lists_every_assistant():
    import html
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    check = subprocess.run([sys.executable, str(root / "site" / "build_assistants.py"), "--check"])
    assert check.returncode == 0, "the landing page is out of date: run python site/build_assistants.py"
    page = (root / "site" / "index.html").read_text(encoding="utf-8")
    for a in load_assistants():
        assert html.escape(a["name_native"]) in page and html.escape(a["name"]) in page
        if not a["app_text"]:
            assert f'/issues/{a["issue"]}"' in page, f"{a['lang']} card should link to its issue"
        assert a["app_text"] or a["issue"], f"{a['lang']} needs its GitHub issue number in data/assistants.json"
