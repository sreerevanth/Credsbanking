"""Landing page."""

from __future__ import annotations

import streamlit as st

from credsbanking import store
from ui.common import t as texts


def render(pages: dict) -> None:
    t = texts("home")
    st.markdown(f"<div class='cs-hero'><div class='eyebrow'>{t['eyebrow']}</div><h1>{t['title']}</h1><p>{t['sub']}</p></div>",
                unsafe_allow_html=True)
    c1, c2, c3 = st.columns(3)
    if c1.button(t["cta_chat"], type="primary", width="stretch"):
        st.switch_page(pages["chat"])
    if c2.button(t["cta_demo"], width="stretch"):
        st.session_state.chat_autostart = "demo"
        st.switch_page(pages["chat"])
    if c3.button(t["cta_guided"], width="stretch"):
        st.switch_page(pages["guided"])

    st.markdown("&nbsp;")
    cols = st.columns(4)
    for col, (v, label) in zip(cols, t["stats"]):
        col.markdown(f"<div class='cs-stat'><div class='v'>{v}</div><div class='l'>{label}</div></div>", unsafe_allow_html=True)

    st.markdown(f"### {t['how']}")
    cols = st.columns(4)
    for col, (title, body) in zip(cols, t["steps"]):
        col.markdown(f"<div class='cs-feature'><h4>{title}</h4><div class='small'>{body}</div></div>", unsafe_allow_html=True)

    st.markdown(f"### {t['trust']}")
    cols = st.columns(4)
    for col, (title, body) in zip(cols, t["trust_items"]):
        col.markdown(f"<div class='cs-feature'><h4>{title}</h4><div class='small'>{body}</div></div>", unsafe_allow_html=True)

    st.markdown("&nbsp;")
    try:
        n = store.count()
    except Exception:
        n = 0
    st.markdown(f"<div class='cs-band'><h3>{t['banks']}</h3><p>{t['banks_sub']}</p>"
                f"<p style='color:#E8A33D;margin-top:8px'>● {t['live'].format(n=n)}</p></div>", unsafe_allow_html=True)
    if st.button(t["cta_officer"]):
        st.switch_page(pages["officer"])
    st.caption(t["foot"])
