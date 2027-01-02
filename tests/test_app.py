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


def test_old_sample_chat_card_cannot_submit_after_real_statement_replacement():
    def script():
        import sys
        from types import SimpleNamespace

        import streamlit as st
        sys.path.insert(0, ".")

        st.session_state["lang"] = "en"
        st.session_state.setdefault("submission_calls", 0)

        class FakeAgent:
            def approve_and_submit(self):
                st.session_state["submission_calls"] += 1
                return [{"kind": "submitted", "text": "CB-TEST", "quick": []}]

        from ui.chat import _fingerprint, _render_reply
        from ui.common import case

        package = SimpleNamespace(
            checklist=[],
            draft_md="DEMO ONLY",
            file_json="{}",
            statement_is_sample=True,
        )
        reply = {"kind": "application", "package": package,
                 "case_fingerprint": _fingerprint(case())}

        # Simulate the active case having since received a real statement.
        _render_reply(0, reply, FakeAgent())

    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(script).run()
    assert not at.exception, at.exception

    at.checkbox[0].check().run()
    at.button[0].click().run()

    assert at.session_state["submission_calls"] == 0
    assert any("synthetic sample" in e.value for e in at.error)


@pytest.mark.parametrize("change", ["unchanged", "applicant", "transactions", "stale_draft"])
def test_old_genuine_chat_card_cannot_submit_after_case_changes(change):
    def script(change):
        import sys

        import streamlit as st
        sys.path.insert(0, ".")

        from datetime import date

        from credsbanking.agent.offline import CaseState
        from credsbanking.case import build_package
        from credsbanking.models import Applicant, Transaction
        from ui.chat import _push, _render_reply

        st.session_state["lang"] = "en"
        st.session_state["chat"] = []
        st.session_state.setdefault("submission_calls", 0)

        class FakeAgent:
            def approve_and_submit(self):
                st.session_state["submission_calls"] += 1
                return [{"kind": "submitted", "text": "CB-TEST", "quick": []}]

        c = CaseState(
            applicant=Applicant(business_name="Original Business", trade="tailor", sector="manufacturing",
                                loan_amount=300000, is_new_unit=False, age=34),
            txns=[
                Transaction(
                    date=date(2026, 12, 1),
                    description="Customer payment",
                    amount=1000.0,
                    direction="CR",
                    mode="UPI",
                )
            ],
            statement_name="statement.csv",
            statement_is_sample=False,
            have_docs={"aadhaar"},
        )
        st.session_state.case = c

        c.package = build_package(c.applicant, c.txns, c.have_docs)
        if change == "stale_draft":  # changed after drafting, before the card appears
            c.applicant.business_name = "Changed Business"

        _push([{"kind": "application"}])
        reply = st.session_state.chat[0]["reply"]

        if change == "applicant":
            c.applicant.business_name = "Changed Business"
        elif change == "transactions":
            c.txns[0].amount = 2000.0

        _render_reply(0, reply, FakeAgent())

    from streamlit.testing.v1 import AppTest

    at = AppTest.from_function(script, args=(change,)).run()
    assert not at.exception, at.exception

    at.checkbox[0].check().run()
    at.button[0].click().run()

    if change == "unchanged":
        assert at.session_state["submission_calls"] == 1
        assert not at.error
    else:
        assert at.session_state["submission_calls"] == 0
        assert any("Submission blocked" in e.value for e in at.error)


def test_guided_sample_application_is_blocked(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "guided.db"))

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")

        from credsbanking.agent.offline import CaseState
        from credsbanking.models import Applicant
        from credsbanking.statement import read_statement
        from ui import guided

        st.session_state.setdefault("lang", "en")
        st.session_state.setdefault("_pages", {})
        st.session_state.setdefault("g_consent", True)
        st.session_state.setdefault("g_step", 5)
        st.session_state.setdefault("case", CaseState(
            applicant=Applicant(business_name="Sunita Tailoring Works", owner_name="Sunita", trade="tailor",
                                sector="manufacturing", loan_amount=300000, is_new_unit=False, age=34),
            txns=read_statement(guided.SAMPLE),
            statement_is_sample=True,
        ))
        guided.render()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception, at.exception

    at.checkbox[0].check().run()
    at.button[0].click().run()

    from credsbanking import store

    assert not at.exception, at.exception
    assert any("synthetic sample" in e.value for e in at.error)
    assert store.list_all() == []


def test_guided_receipt_does_not_carry_over_to_a_new_draft(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "receipt.db"))

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")

        from credsbanking.agent.offline import CaseState
        from credsbanking.models import Applicant
        from credsbanking.statement import read_statement
        from ui import guided

        st.session_state.setdefault("lang", "en")
        st.session_state.setdefault("_pages", {})
        st.session_state.setdefault("g_consent", True)
        st.session_state.setdefault("g_step", 5)
        st.session_state.setdefault("case", CaseState(
            applicant=Applicant(business_name="Test Tailors", owner_name="Test", trade="tailor",
                                sector="manufacturing", loan_amount=300000, is_new_unit=False, age=34),
            txns=read_statement(guided.SAMPLE),  # stands in for an uploaded statement
            statement_is_sample=False,
        ))
        guided.render()

    from credsbanking import store

    at = AppTest.from_function(script, default_timeout=60).run()
    at.checkbox[0].check().run()
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert any("Sent to the bank" in s.value for s in at.success)

    at.session_state["case"].statement_is_sample = True
    at.run()
    assert not any("Sent to the bank" in s.value for s in at.success)

    at.checkbox[0].check().run()
    at.button[0].click().run()
    assert any("synthetic sample" in e.value for e in at.error)
    assert len(store.list_all()) == 1


def test_guided_receipt_survives_a_new_day_and_drives_tracking(tmp_path, monkeypatch):
    from datetime import date

    from credsbanking import application, store

    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "day.db"))

    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")

        from credsbanking.agent.offline import CaseState
        from credsbanking.models import Applicant
        from credsbanking.statement import read_statement
        from ui import guided

        st.session_state.setdefault("lang", "en")
        st.session_state.setdefault("_pages", {})
        st.session_state.setdefault("g_consent", True)
        st.session_state.setdefault("g_step", 5)
        st.session_state.setdefault("case", CaseState(
            applicant=Applicant(business_name="First", owner_name="Test", trade="tailor",
                                sector="manufacturing", loan_amount=300000, is_new_unit=False, age=34),
            txns=read_statement(guided.SAMPLE),  # stands in for an uploaded statement
        ))
        guided.render()

    class LaterDate(date):
        @classmethod
        def today(cls):
            return cls(2099, 1, 1)

    at = AppTest.from_function(script, default_timeout=60).run()
    at.checkbox[0].check().run()
    at.button[0].click().run()
    first = at.session_state["case"].submitted_ref

    monkeypatch.setattr(application, "date", LaterDate)
    at.run()
    assert any(first in s.value for s in at.success)

    at.session_state["case"].applicant.business_name = "Second"
    at.run()
    at.checkbox[0].check().run()
    at.button[0].click().run()
    assert at.session_state["case"].submitted_ref != first

    second = at.session_state["case"].submitted_ref
    at.session_state["case"].applicant.business_name = "First"
    at.run()
    assert at.session_state["case"].submitted_ref == second  # viewing changes nothing
    next(b for b in at.button if b.key.startswith("trkr_")).click().run()
    assert at.session_state["case"].submitted_ref == first
    assert len(store.list_all()) == 2


def test_chat_track_button_opens_its_own_reference():
    def script():
        import sys

        import streamlit as st
        sys.path.insert(0, ".")

        from credsbanking.agent.offline import CaseState
        from ui.chat import _render_reply

        st.session_state.setdefault("lang", "en")
        st.session_state.setdefault("case", CaseState(submitted_ref="CB-LATER"))
        _render_reply(0, {"kind": "submitted", "text": "", "ref": "CB-MINE"}, None)

    at = AppTest.from_function(script).run()
    at.button[0].click().run()
    assert not at.exception, at.exception
    assert at.session_state["case"].submitted_ref == "CB-MINE"
