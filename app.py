"""Credsbanking – the bridge to formal credit for India's small businesses.

Run:  streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

st.set_page_config(page_title="Credsbanking", page_icon="🌉", layout="wide")

from credsbanking import demo_seed, i18n  # noqa: E402
from credsbanking.assistants import app_languages, assistant_for  # noqa: E402
from ui import chat, guided, home, officer, track  # noqa: E402
from ui.common import CSS, RTL_CSS, api_key, lang  # noqa: E402

st.markdown(CSS, unsafe_allow_html=True)
st.session_state.setdefault("lang", "en")

# Make sure the bank queue has demo files from the first visit.
try:
    demo_seed.seed()
except Exception:
    pass

with st.sidebar:
    codes = app_languages()
    if st.session_state.lang not in codes:
        st.session_state.lang = "en"

    def _label(code: str) -> str:
        a = assistant_for(code)
        return a["language_native"] if code == "en" else f"{a['language_native']} · {a['language']}"
    st.session_state.lang = st.selectbox("Language / भाषा", codes, index=codes.index(st.session_state.lang),
                                         format_func=_label)
    a = assistant_for(st.session_state.lang)
    st.caption(f"🗣️ {a['name_native']}" + (f" ({a['name']})" if a["name_native"] != a["name"] else ""))

if i18n.is_rtl(lang()):
    st.markdown(RTL_CSS, unsafe_allow_html=True)

u = i18n.section(lang(), "ui")
pages = {}
pages["home"] = st.Page(lambda: home.render(pages), title=u["nav_home"], icon="🏠", default=True)
pages["chat"] = st.Page(chat.render, title=u["nav_chat"], icon="💬", url_path="chat")
pages["guided"] = st.Page(guided.render, title=u["nav_guided"], icon="🧭", url_path="guided")
pages["track"] = st.Page(track.render, title=u["nav_track"], icon="📦", url_path="track")
pages["officer"] = st.Page(officer.render, title=u["nav_officer"], icon="🏦", url_path="bank")
st.session_state["_pages"] = pages
nav = st.navigation(list(pages.values()), position="top")
st.logo("assets/logo.svg", size="large", icon_image="assets/icon.svg")

with st.sidebar:
    st.markdown("---")
    with st.expander(u["ai_mode"]):
        st.caption(u["ai_help"])
        key = st.text_input(u["ai_key"], type="password", value=st.session_state.get("anthropic_key", ""))
        st.session_state.anthropic_key = key.strip()
        st.markdown(f"<span class='mode-badge'>{u['mode_claude'] if api_key() else u['mode_offline']}</span>",
                    unsafe_allow_html=True)
    st.caption(u["privacy_note"])
    if st.button(u["reset"], width="stretch"):
        keep = {"lang": st.session_state.lang}
        st.session_state.clear()
        st.session_state.update(keep)
        st.rerun()

nav.run()
