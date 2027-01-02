"""Guided check: the same engine as the chat, as a step-by-step form."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from credsbanking import store
from credsbanking.case import analyze, build_package, submission_kwargs
from credsbanking.documents import read_quotation_image, read_statement_file
from credsbanking.explain import template_summary
from credsbanking.models import Applicant
from credsbanking.score import _inr
from credsbanking.statement import read_statement
from ui.common import case, lang, md_bold, render_application, render_profile, render_schemes, render_score, u
from ui.common import t as texts

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample_statement_sunita.csv"

TRADES = ["tailor", "barber", "carpenter", "mason", "cobbler", "potter", "blacksmith", "goldsmith", "washerman",
          "garland_maker", "basket_mat_broom_maker", "doll_toy_maker", "fishing_net_maker", "kirana", "fabrication",
          "dairy", "food_stall", "beauty_parlour", "repair_shop", "other"]
SECTORS = ["manufacturing", "services", "trading", "allied_agriculture"]
def _go(step: int):
    st.session_state.g_step = step
    st.rerun()


def _yn_index(v):
    return 0 if v is True else 1 if v is False else 2


def render() -> None:
    t, c = texts("guided"), case()
    ss = st.session_state
    ss.setdefault("g_step", 0)
    st.markdown(f"## {t['title']}")
    labels = [f"{i + 1} · {s}" for i, s in enumerate(t["steps"])]
    if ss.get("g_consent"):
        pick = st.segmented_control("step", labels, default=labels[ss.g_step], label_visibility="collapsed", key=f"seg_{ss.g_step}_{lang()}")
        if pick and labels.index(pick) != ss.g_step:
            _go(labels.index(pick))
    step = ss.g_step

    if step == 0:
        st.markdown(f"#### {t['consent_h']}")
        st.markdown(f"<div class='cs-card'>{t['consent_body']}</div>", unsafe_allow_html=True)
        a1 = st.checkbox(t["c1"])
        a2 = st.checkbox(t["c2"])
        if st.button(t["continue"], type="primary", disabled=not (a1 and a2)):
            ss.g_consent = True
            _go(1)
        return

    if not ss.get("g_consent"):
        _go(0)

    if step == 1:
        if st.button(t["demo"]):
            c.applicant = Applicant(business_name="Sunita Tailoring Works", owner_name="Sunita", trade="tailor",
                                    sector="manufacturing", enterprise_size="micro", is_new_unit=False, years_in_business=4,
                                    loan_amount=300000, loan_purpose="Two sewing machines and fabric stock before wedding season",
                                    age=34, has_default=False, udyam_registered=False, vishwakarma_trained=None,
                                    prior_scheme_loan=False, district="Bhilwara", state="Rajasthan")
            c.txns, c.statement_name = read_statement(SAMPLE), texts("agent")["sample_name"]
            c.statement_is_sample = True
            c.have_docs.discard("bank_statement")
            c.analysis = analyze(c.applicant, c.txns, c.lang)
            _go(2)
        a = c.applicant
        tl, sl = t["trade_labels"], t["sector_labels"]
        with st.form("biz"):
            c1, c2 = st.columns(2)
            owner = c1.text_input(t["name"], a.owner_name)
            business = c2.text_input(t["business"], a.business_name)
            trade = c1.selectbox(t["trade"], TRADES, format_func=tl.get, index=TRADES.index(a.trade) if a.trade in TRADES else 0)
            sector = c2.selectbox(t["sector"], SECTORS, format_func=sl.get, index=SECTORS.index(a.sector) if a.sector in SECTORS else 0)
            new = c1.radio(t["new"], t["new_opts"], index=1 if a.is_new_unit else 0, horizontal=True) == t["new_opts"][1]
            years = c2.number_input(t["years"], 0.0, 60.0, float(a.years_in_business or 0), 0.5)
            amount = c1.number_input(t["amount"], 10000, 10000000, int(a.loan_amount or 300000), 10000)
            purpose = c2.text_input(t["purpose"], a.loan_purpose)
            age = c1.number_input(t["age"], 18, 90, int(a.age or 30))
            district = c2.text_input(t["district"], a.district)
            state_name = c1.text_input(t["state"], a.state)
            st.markdown(f"**{t['yn_title']}**")
            yn_vals = [True, False, None]
            q = st.columns(5)
            udyam = yn_vals[t["yn"].index(q[0].radio(t["q_udyam"], t["yn"], index=_yn_index(a.udyam_registered)))]
            default = yn_vals[t["yn"].index(q[1].radio(t["q_default"], t["yn"], index=_yn_index(a.has_default)))]
            prior = yn_vals[t["yn"].index(q[2].radio(t["q_prior"], t["yn"], index=_yn_index(a.prior_scheme_loan)))]
            trained = yn_vals[t["yn"].index(q[3].radio(t["q_trained"], t["yn"], index=_yn_index(a.vishwakarma_trained)))]
            tarun = yn_vals[t["yn"].index(q[4].radio(t["q_tarun"], t["yn"], index=_yn_index(a.prior_tarun_repaid)))]
            with st.expander(t["opt_h"]):
                g1, g2, g3 = st.columns(3)
                gender = [None, "female", "male", "other"][t["genders"].index(g1.selectbox(t["gender"], t["genders"]))]
                cat = [None, "general", "obc", "sc", "st"][t["cats"].index(g2.selectbox(t["category"], t["cats"]))]
                area = [None, "urban", "rural"][t["areas"].index(g3.selectbox(t["area"], t["areas"]))]
            st.markdown(f"**{t['docs_h']}**")
            d1, d2 = st.columns(2)
            stmt = d1.file_uploader(t["stmt"], type=["pdf", "csv"])
            quote = d2.file_uploader(t["quote"], type=["jpg", "jpeg", "png", "webp"])
            use_sample = st.checkbox(t["use_sample"], value=c.txns is None)
            go = st.form_submit_button(t["submit"], type="primary")
        if go:
            try:
                if stmt is not None:
                    c.txns, c.statement_name = read_statement_file(stmt.name, stmt.getvalue()), stmt.name
                    c.statement_is_sample = False
                    c.have_docs.add("bank_statement")
                elif use_sample or c.txns is None:
                    c.txns, c.statement_name = read_statement(SAMPLE), texts("agent")["sample_name"]
                    c.statement_is_sample = True
                    c.have_docs.discard("bank_statement")
            except Exception as e:
                st.error(t["err"].format(e=e))
                st.stop()
            if quote is not None:
                reading = read_quotation_image(quote.getvalue())
                if reading.total:
                    c.quotation = reading
                    c.have_docs.add("quotation")
                    st.toast(t["quote_read"].format(v=reading.vendor.title(), t=_inr(reading.total)))
            c.applicant = Applicant(business_name=business, owner_name=owner, trade=trade, sector=sector, enterprise_size="micro",
                                    is_new_unit=new, years_in_business=years, loan_amount=int(amount), loan_purpose=purpose,
                                    age=int(age), has_default=default, udyam_registered=udyam, vishwakarma_trained=trained,
                                    prior_scheme_loan=prior, prior_tarun_repaid=tarun, gender=gender, social_category=cat,
                                    area=area, district=district, state=state_name)
            c.analysis = analyze(c.applicant, c.txns, c.lang)
            _go(2)
        return

    if c.txns is None or not c.applicant.loan_amount:
        st.info(t["first"])
        return
    if c.analysis is None or c.analysis.lang != c.lang:
        c.analysis = analyze(c.applicant, c.txns, c.lang)
    an = c.analysis

    if step == 2:
        st.markdown(f"#### {t['profile_h']}")
        render_profile(an.profile, key="g")
    elif step == 3:
        st.markdown(f"#### {t['schemes_h']}")
        render_schemes(an, c.applicant.loan_amount)
    elif step == 4:
        st.markdown(f"#### {t['score_h']}")
        render_score(an.score)
    elif step == 5:
        st.markdown(f"#### {t['review_h']}")
        st.markdown(f"<div class='cs-card' style='border-left:6px solid #16233F'>"
                    f"{md_bold(template_summary(an.results, an.plan, an.score, c.lang))}</div>", unsafe_allow_html=True)
        opts = t["have_opts"]
        have = set(st.multiselect(t["have_h"], list(opts), format_func=opts.get, default=sorted(c.have_docs & set(opts))))
        c.have_docs = have | ({"quotation"} if c.quotation else set())
        pkg = build_package(
            c.applicant,
            c.txns,
            c.have_docs,
            statement_is_sample=c.statement_is_sample,
        )

        def submit():
            if c.statement_is_sample:
                st.error(u("blocked_sample"))
                return None
            try:
                ref = store.submit(**submission_kwargs(pkg))
            except store.BranchRoutingError:
                st.error(u("branch_required"))
                return None
            c.submitted_ref = ref
            return ref
        render_application(pkg, key="guided", on_submit=submit)
        return
    if st.button(t["next"], type="primary"):
        _go(step + 1)
