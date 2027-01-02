"""Shared UI: styling, language strings, session state, and the result cards used by
both the chat and the guided flow."""

from __future__ import annotations

import os
import re
from decimal import Decimal

import pandas as pd
import streamlit as st

from credsbanking import i18n
from credsbanking.agent.offline import CaseState
from credsbanking.case import analyze
from credsbanking.schemes import load_rules, localized
from credsbanking.score import _inr

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@500;700&family=Inter:wght@400;600&family=Noto+Sans+Devanagari:wght@400;600&family=Noto+Sans+Bengali:wght@400;600&family=Noto+Sans+Gujarati:wght@400;600&family=Noto+Sans+Gurmukhi:wght@400;600&family=Noto+Sans+Tamil:wght@400;600&family=Noto+Sans+Telugu:wght@400;600&family=Noto+Sans+Kannada:wght@400;600&family=Noto+Sans+Malayalam:wght@400;600&family=Noto+Sans+Oriya:wght@400;600&family=Noto+Naskh+Arabic:wght@400;600&display=swap');
:root { --ink:#16233F; --ink2:#22335C; --paper:#F7F4EC; --paper2:#EDE6D6; --accent:#E8A33D; --deep:#8F5410;
        --good:#23694A; --bad:#A13A24; --muted:#4A5568;
        --scripts: 'Noto Sans Devanagari', 'Noto Sans Bengali', 'Noto Sans Gujarati', 'Noto Sans Gurmukhi', 'Noto Sans Tamil',
                   'Noto Sans Telugu', 'Noto Sans Kannada', 'Noto Sans Malayalam', 'Noto Sans Oriya', 'Noto Naskh Arabic'; }
html, body, [class*="css"], .stMarkdown, p, li, label, input, textarea { font-family: 'Inter', var(--scripts), sans-serif; }
h1, h2, h3, h4 { font-family: 'Space Grotesk', var(--scripts), sans-serif !important; color: var(--ink); letter-spacing: -0.4px; }
.stApp { background: var(--paper); }
section[data-testid="stSidebar"] { background: var(--ink); }
section[data-testid="stSidebar"] * { color: #F7F4EC; }
section[data-testid="stSidebar"] .acc { color: var(--accent) !important; }
section[data-testid="stSidebar"] input { color: var(--ink) !important; }
section[data-testid="stSidebar"] .stButton > button { background: transparent; border: 1px solid var(--accent); }
section[data-testid="stSidebar"] .stButton > button p { color: #F7F4EC !important; }
section[data-testid="stSidebar"] a[data-testid="stSidebarNavLink"] span { color: #F7F4EC !important; }
.acc { color: var(--accent) !important; }
.cs-hero { background: var(--ink); color: var(--paper); border-radius: 22px; padding: 36px 40px; margin-bottom: 18px; position: relative; overflow: hidden; }
.cs-hero h1 { color: var(--paper) !important; margin: 0 0 6px; font-size: 3rem; line-height: 1.05; }
.cs-hero p { color: #C5CEDF; margin: 0; font-size: 1.15rem; max-width: 760px; }
.cs-hero .eyebrow { color: var(--accent); font-weight: 600; letter-spacing: 2px; font-size: .85rem; margin-bottom: 10px; }
.cs-band { background: var(--ink); color: var(--paper); border-radius: 18px; padding: 16px 22px; margin-bottom: 14px; }
.cs-band h3 { color: var(--paper) !important; margin: 0; }
.cs-band p { color: #C5CEDF; margin: 4px 0 0; }
.cs-card { background: #FFFDF8; border: 1px solid #E2DACA; border-radius: 16px; padding: 18px 20px; margin-bottom: 12px; }
.cs-feature { background: #FFFDF8; border: 1px solid #E2DACA; border-top: 5px solid var(--accent); border-radius: 16px; padding: 18px 20px; height: 100%; }
.cs-feature h4 { margin: 4px 0 6px; }
.cs-stat { background: var(--paper2); border-radius: 14px; padding: 14px 16px; border-top: 4px solid var(--accent); min-height: 112px; margin-bottom: 10px; }
.cs-stat .v { font-family: 'Space Grotesk', sans-serif; font-size: 1.7rem; font-weight: 700; color: var(--ink); }
.cs-stat .l { color: var(--muted); font-size: .9rem; }
.pill { display: inline-block; padding: 3px 12px; border-radius: 999px; font-size: .82rem; font-weight: 600; }
.pill.eligible, .pill.sanctioned { background: #DCEFE4; color: var(--good); }
.pill.needs_info, .pill.documents_requested, .pill.under_review { background: #FBEBCF; color: var(--deep); }
.pill.not_fit, .pill.not_sanctioned { background: #F6DDD6; color: var(--bad); }
.pill.received { background: #E3E8F2; color: var(--ink); }
.crit { margin: 3px 0; font-size: .94rem; }
.crit.pass::before { content: "✔ "; color: var(--good); font-weight: 700; }
.crit.fail::before { content: "✘ "; color: var(--bad); font-weight: 700; }
.crit.unknown::before { content: "? "; color: var(--deep); font-weight: 700; }
.crit a { color: var(--deep); font-size: .85rem; }
.small { color: var(--muted); font-size: .9rem; }
.factor { padding: 9px 0; border-bottom: 1px solid #ECE4D3; }
.factor:last-child { border-bottom: none; }
.factor .fh { display: flex; justify-content: space-between; color: var(--ink); }
.factor .bar { height: 8px; background: var(--paper2); border-radius: 99px; margin: 6px 0; overflow: hidden; }
.factor .bar div { height: 8px; background: var(--accent); border-radius: 99px; }
.factor .fm { font-size: .92rem; color: #2D3748; }
.score-big { font-family: 'Space Grotesk', sans-serif; font-size: 4.6rem; font-weight: 700; line-height: 1; color: var(--ink); }
.timeline { border-left: 3px solid var(--accent); margin-left: 8px; padding-left: 18px; }
.timeline .ev { margin-bottom: 14px; }
.timeline .ev .when { color: var(--muted); font-size: .82rem; }
.mode-badge { display:inline-block; padding: 2px 10px; border-radius: 99px; font-size: .78rem; font-weight: 600; background: #E3E8F2; color: var(--ink); }
.stButton > button[kind="primary"], .stDownloadButton > button[kind="primary"], .stFormSubmitButton > button { background: var(--ink); border: none; }
.stButton > button[kind="primary"] p, .stDownloadButton > button[kind="primary"] p, .stFormSubmitButton > button p { color: #F7F4EC !important; font-weight: 600; }
.stButton > button[kind="primary"]:disabled { opacity: .45; }
div[data-testid="stChatMessage"] { background: transparent; }
</style>
"""

RTL_CSS = """
<style>
.stMarkdown, .stChatMessage, .stCaption, .cs-card, .cs-hero, .cs-band, .cs-feature, .cs-stat, label, .stAlert,
div[data-testid="stChatInput"] textarea { direction: rtl; text-align: right; }
.cs-card a, code { direction: ltr; unicode-bidi: embed; }
</style>
"""


def lang() -> str:
    return i18n.supported(st.session_state.get("lang", "en"))


def u(key: str):
    return i18n.text(lang(), f"ui.{key}")


def t(name: str) -> dict:
    """One page's strings (``home``, ``chat``…) in the current language."""
    return i18n.section(lang(), name)


def case() -> CaseState:
    if "case" not in st.session_state:
        st.session_state.case = CaseState(lang=lang())
    c = st.session_state.case
    c.lang = lang()
    return c


def current_analysis():
    """Analysis for the case in the current language (recomputed if the language changed)."""
    c = case()
    if c.analysis is not None and getattr(c.analysis, "lang", "en") != c.lang and c.txns is not None:
        c.analysis = analyze(c.applicant, c.txns, c.lang)
    return c.analysis


def api_key() -> str:
    key = st.session_state.get("anthropic_key") or os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        try:
            key = st.secrets.get("ANTHROPIC_API_KEY", "")
        except Exception:
            key = ""
    return key


def md_bold(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)


def months(names: list) -> str:
    return i18n.months(lang(), names)


# ------------------------------------------------------------------ cards
def render_profile(profile, key: str = "p") -> None:
    cols = st.columns(4)
    stats = [(_inr(profile.avg_monthly_inflow), u("avg_in")), (_inr(profile.avg_monthly_surplus), u("avg_surplus")),
             (f"{round(profile.avg_payers_per_month)}", u("payers")), (f"{round(profile.digital_share * 100)}%", u("digital"))]
    for col, (v, label) in zip(cols, stats):
        col.markdown(f"<div class='cs-stat'><div class='v'>{v}</div><div class='l'>{label}</div></div>", unsafe_allow_html=True)
    df = pd.DataFrame(profile.monthly).rename(columns={"inflow": u("money_in"), "outflow": u("money_out")}).set_index("month")
    st.bar_chart(df, color=["#E8A33D", "#16233F"], height=260, stack=False)
    st.markdown(f"<div class='small'>📈 <b>{u('busiest')}:</b> {months(profile.peak_months)} · 📉 <b>{u('slowest')}:</b> "
                f"{months(profile.low_months)} · <b>{u('bounced')}:</b> {profile.bounced_count} · "
                f"<b>{profile.months}</b> {u('history')}</div>", unsafe_allow_html=True)


def _scheme_card(r) -> str:
    covers = f" · {u('covers')} {_inr(r.covers_amount)}" if r.covers_amount and r.status != "not_fit" else ""
    rate = f" · ~{r.indicative_rate:g}% {u('a_year')}" if r.indicative_rate else ""
    kind = f" · {u('guarantee')}" if r.kind == "guarantee" else ""
    state = f" · 📍 {r.pack_name} ({r.rules_checked_on})" if r.pack_name else ""
    crit = "".join(
        f"<div class='crit {c.status}'>{c.text} <a href='{c.source_url}' target='_blank'>[{c.source_title}]</a>"
        + (f"<br><span class='small'>→ {c.fix}</span>" if c.fix and c.status != "pass" else "") + "</div>"
        for c in r.criteria)
    note = f"<div class='small' style='margin-top:6px'>⚠️ {r.status_note}</div>" if r.status_note else ""
    return (f"<div class='cs-card'><span class='pill {r.status}'>{u('status')[r.status]}</span>"
            f"<h4 style='margin:8px 0 2px'>{r.name}</h4><div class='small'>{r.scheme}{kind}{rate}{covers}{state}</div>"
            f"<p style='margin:8px 0'>{r.benefit}</p>{crit}{note}"
            f"<div class='small' style='margin-top:8px'>{u('apply_via')}: {r.apply_via}</div></div>")


def render_schemes(analysis, amount: int) -> None:
    plan = analysis.plan
    if plan:
        parts = " + ".join(f"<b>{p['name']}</b> {_inr(p['amount'])} @ ~{p['rate']:g}%" for p in plan)
        st.markdown(f"<div class='cs-card' style='border-left:6px solid #E8A33D'>💡 <b>"
                    f"{u('plan_title').format(amount=_inr(amount))}:</b> {parts}<br>"
                    f"<span class='small'>{u('plan_note')}</span></div>", unsafe_allow_html=True)
    fits = [r for r in analysis.results if r.status != "not_fit"]
    nots = [r for r in analysis.results if r.status == "not_fit"]
    for r in fits:
        st.markdown(_scheme_card(r), unsafe_allow_html=True)
    if nots:
        with st.expander(u("not_fit_group").format(n=len(nots))):
            for r in nots:
                st.markdown(_scheme_card(r), unsafe_allow_html=True)
    rules = load_rules()
    disc = localized(rules, "disclaimer", lang())
    st.caption(f"{disc} ({rules['checked_on']})")


def render_score(score) -> None:
    left, right = st.columns([1, 2])
    with left:
        st.markdown(f"<div class='cs-card'><div class='score-big'>{score.total}</div><div class='small'>{u('out_of')}</div>"
                    f"<h4 style='margin-top:10px'>{score.band}</h4><div class='small'>{u('emi_line').format(emi=_inr(Decimal(score.emi) / Decimal(100)))}</div></div>"
                    f"<div class='cs-card small'>{u('fair')}</div>", unsafe_allow_html=True)
    with right:
        html = ""
        for f in score.factors:
            pct = max(0, f.points) / f.max_points * 100
            tip = f"<div class='small'>→ {f.improve}</div>" if f.improve else ""
            html += (f"<div class='factor'><div class='fh'><b>{f.name}</b><span>{f.points:g} / {f.max_points:g}</span></div>"
                     f"<div class='bar'><div style='width:{pct:.0f}%'></div></div><div class='fm'>{f.measured}</div>{tip}</div>")
        st.markdown(f"<div class='cs-card'>{html}</div>", unsafe_allow_html=True)
    st.caption(u("calib"))


def render_checklist(checklist: list) -> None:
    icons = u("doc_icons")
    cols = st.columns(2)
    for i, item in enumerate(checklist):
        label = i18n.section(lang(), "docs").get(item["key"], item["label"])
        cols[i % 2].markdown(f"{icons[item['status']]} {label}")


def _draft_id(pkg) -> str:
    """Identity of a draft's content, ignoring the day it was generated."""
    import hashlib
    import json
    import re

    data = json.loads(pkg.file_json)
    data.pop("generated_on", None)
    draft = re.sub(r"(Prepared with Credsbanking on )[^.]*", r"\1", pkg.draft_md)
    return hashlib.sha256((json.dumps(data, sort_keys=True) + draft).encode("utf-8")).hexdigest()


def render_application(pkg, key: str, on_submit) -> None:
    """Checklist, draft, approval gate and submit button. ``on_submit()`` returns a reference."""
    st.markdown(f"#### {u('docs_title')}")
    render_checklist(pkg.checklist)
    with st.expander(u("draft_title")):
        st.markdown(pkg.draft_md)
    draft_id = _draft_id(pkg)  # a receipt belongs to one draft
    sent_key = f"sent_{key}_{draft_id}"
    if st.session_state.get(sent_key):
        ref, draft_md, file_json = st.session_state[sent_key]  # exactly what was sent
        st.success(u("sent").format(ref=ref))
        if st.button("\U0001F4E6 " + u("nav_track"), key=f"trkr_{key}_{draft_id}"):
            case().submitted_ref = ref  # only a click changes what Track opens
            page = st.session_state.get("_pages", {}).get("track")
            if page:
                st.switch_page(page)
        c1, c2 = st.columns(2)
        c1.download_button(u("dl_md"), draft_md, file_name="credsbanking_application.md", key=f"dlm_{key}", width="stretch")
        c2.download_button(u("dl_json"), file_json, file_name="credsbanking_loan_file.json", key=f"dlj_{key}", width="stretch")
        return
    ok = st.checkbox(u("approve_box"), key=f"ok_{key}_{draft_id}")
    if st.button(u("approve_btn"), type="primary", disabled=not ok, key=f"send_{key}"):
        ref = on_submit()
        if ref:
            st.session_state[sent_key] = (ref, pkg.draft_md, pkg.file_json)
            st.rerun()
