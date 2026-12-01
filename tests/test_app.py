"""UI smoke tests: every page renders, the chat demo reaches results, and the officer
dashboard opens with seeded files."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "ui.db"))
    monkeypatch.chdir(ROOT)


def test_home_renders():
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
    labels = [b.label for b in at.button]
    assert any("Chat with Maya" in l for l in labels)


@pytest.mark.parametrize("lang", ["en", "mr", "ur", "sd"])  # ur and sd run right to left
@pytest.mark.parametrize("page", ["chat", "guided", "track", "officer"])
def test_page_renders(page, lang):
    def script(page_name, lang_code):
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", lang_code)
        st.session_state.setdefault("_pages", {})
        mod = __import__(f"ui.{page_name}", fromlist=["render"])
        mod.render()
    at = AppTest.from_function(script, args=(page, lang), default_timeout=60).run()
    assert not at.exception, at.exception


@pytest.mark.parametrize("lang, rtl", [("ur", True), ("sd", True), ("en", False), ("hi", False)])
def test_right_to_left_languages_get_rtl_styles(lang, rtl):
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60)
    at.session_state["lang"] = lang
    at.run()
    assert not at.exception, at.exception
    styled = any("direction: rtl" in m.value for m in at.markdown)
    assert styled is rtl


def test_chat_demo_reaches_results_in_every_live_language():
    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("_pages", {})
        from ui import chat
        chat.render()
    import json

    from credsbanking.assistants import app_languages
    rules = json.loads((ROOT / "data" / "schemes.json").read_text(encoding="utf-8"))
    kishore = next(s for s in rules["schemes"] if s["id"] == "pmmy_kishore")
    for lang in app_languages():
        expect = kishore["name"] if lang == "en" else kishore[f"name_{lang}"]
        at = AppTest.from_function(script, default_timeout=60)
        at.session_state["lang"] = lang
        at.session_state["chat_autostart"] = "demo"
        at.run()
        assert not at.exception
        text = " ".join(str(m.value) for m in at.markdown)
        assert expect in text, lang


def test_officer_queue_is_seeded():
    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", "en")
        from ui import officer
        officer.render()
    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception
    from credsbanking import store
    assert store.count() >= 6


def test_officer_page_locks_with_pin(monkeypatch):
    monkeypatch.setenv("CREDSBANKING_OFFICER_PIN", "2468")

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", "en")
        from ui import officer
        officer.render()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception
    assert not at.dataframe, "queue must stay hidden until the PIN is entered"
    at.text_input[0].input("0000")
    at.button[0].click().run()
    assert at.error and not at.dataframe
    at.text_input[0].input("2468")
    at.button[0].click().run()
    assert not at.exception and at.dataframe
