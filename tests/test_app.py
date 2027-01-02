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


def test_owner_selects_eligible_branch_before_approval():
    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        from credsbanking import demo_seed, store
        from credsbanking.case import build_package, submission_kwargs
        from credsbanking.statement import read_statement
        from ui.common import render_application
        st.session_state.setdefault("lang", "en")
        pkg = build_package(demo_seed.DEMO_CASES[0][0], read_statement(demo_seed.SUNITA_CSV))
        render_application(pkg, "test", lambda branch: store.submit(**submission_kwargs(pkg), lender_id=branch))

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception
    assert at.button[0].disabled
    picker = at.selectbox[0]
    assert len(picker.options) == 2 and not any("Jaipur" in o for o in picker.options)
    picker.select("demo-bhilwara").run()
    assert at.button[0].disabled and "Bhilwara" in at.checkbox[0].label
    at.checkbox[0].check().run()
    assert not at.button[0].disabled
    at.selectbox[0].select("demo-ajmer").run()
    assert at.button[0].disabled and "Ajmer" in at.checkbox[0].label
    at.checkbox[0].check().run()
    at.button[0].click().run()
    assert not at.exception and at.success
    from credsbanking import store
    rows = store.list_all(lender_id="demo-ajmer")
    assert len(rows) == 1
    assert not store.list_all(lender_id="demo-bhilwara")


def test_officer_pin_is_branch_scoped(monkeypatch):
    monkeypatch.setenv("CREDSBANKING_OFFICER_PINS", '{"demo-bhilwara":"1111","demo-ajmer":"2222"}')
    from credsbanking import demo_seed, store
    from credsbanking.case import build_package, submission_kwargs
    from credsbanking.statement import read_statement
    pkg = build_package(demo_seed.DEMO_CASES[0][0], read_statement(demo_seed.SUNITA_CSV))
    ref_a = store.submit(**submission_kwargs(pkg), lender_id="demo-ajmer")
    ref_b = store.submit(**submission_kwargs(pkg), lender_id="demo-bhilwara")

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", "en")
        from ui import officer
        officer.render()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.dataframe
    at.text_input[0].input("2222")
    at.button[0].click().run()
    assert not at.exception and at.dataframe
    queue = at.dataframe[0].value.to_string()
    assert ref_a in queue and ref_b not in queue
