"""Bank officer workspace: the lender side of Credsbanking."""

from __future__ import annotations

import hashlib
from datetime import datetime
from html import escape

import pandas as pd
import streamlit as st

from credsbanking import audit, demo_seed, lenders, store
from credsbanking.score import _inr
from ui.common import lang
from ui.common import t as texts


def _ago(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    days = (datetime.now() - d).days
    if days <= 0:
        return d.strftime(texts("officer")["today"])
    return texts("officer")["days_ago"].format(n=days)


def _unlocked(t: dict) -> tuple[str | None, bool]:
    """Return the authenticated branch and whether credentials are configured."""
    try:
        pins = lenders.credentials("PIN", {lender["id"] for lender in store.list_lenders()})
    except ValueError:
        st.error("Officer PIN configuration is invalid." if lang() != "hi" else "अधिकारी का पिन कॉन्फ़िगरेशन अमान्य है।")
        return None, True
    if not pins:
        return lenders.DEMO_LENDER, False
    current = st.session_state.get("officer_branch")
    if current in pins:
        digest = hashlib.sha256(pins[current].encode()).hexdigest()
        if (st.session_state.get("officer_pin_digest") == digest
                and lenders.authenticate(pins[current], pins) == current):
            return current, True
    st.session_state.pop("officer_branch", None)
    st.session_state.pop("officer_sel", None)
    st.markdown(f"## 🏦 {t['title']}")
    st.info(t["lock"])
    with st.form("officer_lock"):
        given = st.text_input(t["pin"], type="password")
        if st.form_submit_button(t["unlock"]):
            branch = lenders.authenticate(given, pins)
            if branch:
                st.session_state.officer_branch = branch
                st.session_state.officer_pin_digest = hashlib.sha256(pins[branch].encode()).hexdigest()
                st.rerun()
            st.error(t["bad_pin"])
    return None, True


def render() -> None:
    t = texts("officer")
    branch, locked = _unlocked(t)
    if branch is None:
        return
    labels = store.STATUS_LABELS[lang()]
    if branch == lenders.DEMO_LENDER:
        demo_seed.seed()
    head, btn = st.columns([4, 1])
    head.markdown(f"## 🏦 {t['title']}")
    destination = next(lender for lender in store.list_lenders() if lender["id"] == branch)
    head.caption(lenders.label(destination))
    if locked and head.button(t["lock_out"]):
        st.session_state.pop("officer_branch", None)
        st.session_state.pop("officer_pin_digest", None)
        st.session_state.pop("officer_sel", None)
        st.rerun()
    if branch == lenders.DEMO_LENDER and btn.button(t["reset"], width="stretch"):
        try:
            demo_seed.seed(force=True)
        except ValueError:
            st.error("Demo reset is unavailable when the store contains non-demo files." if lang() != "hi" else "वास्तविक फ़ाइलें होने पर डेमो रीसेट नहीं हो सकता।")
        else:
            st.session_state.pop("officer_sel", None)
            st.toast(t["reset_done"])
            st.rerun()

    apps = store.list_all(lender_id=branch)
    today = datetime.now().date().isoformat()
    k = st.columns(5)
    kpis = [(len(apps), t["k_files"]), (sum(a["created_at"][:10] == today for a in apps), t["k_new"]),
            (_inr(sum(a["amount"] or 0 for a in apps)), t["k_amount"]),
            (round(sum(a["score"] or 0 for a in apps) / len(apps)) if apps else 0, t["k_score"]),
            (f"{sum(a['missing_docs'] == 0 for a in apps)}/{len(apps)}", t["k_complete"])]
    for col, (v, l) in zip(k, kpis):
        col.markdown(f"<div class='cs-stat'><div class='v'>{v}</div><div class='l'>{l}</div></div>", unsafe_allow_html=True)

    st.markdown(f"#### {t['queue']}")
    status_filter = st.segmented_control(t["filter"], [t["all"]] + [labels[s] for s in store.STATUSES], default=t["all"],
                                         label_visibility="collapsed")
    if status_filter and status_filter != t["all"]:
        key = next(s for s in store.STATUSES if labels[s] == status_filter)
        apps = [a for a in apps if a["status"] == key]
    df = pd.DataFrame([{**{c: a[c] for c in t["cols"]}, "status": labels[a["status"]], "amount": _inr(a["amount"] or 0),
                        "created_at": _ago(a["created_at"]), "trade": (a["trade"] or "").replace("_", " ")} for a in apps])
    if df.empty:
        st.info("—")
        return
    df = df.rename(columns=t["cols"])
    event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                         column_config={t["cols"]["score"]: st.column_config.ProgressColumn(t["cols"]["score"], min_value=0, max_value=100, format="%d")},
                         key="queue_table")
    rows = event.selection.rows if event and event.selection else []
    if rows and 0 <= rows[0] < len(apps):
        st.session_state.officer_sel = apps[rows[0]]["ref"]
    ref = st.session_state.get("officer_sel")
    if not ref or not any(a["ref"] == ref for a in apps):
        st.caption(t["pick"])
        return

    app = store.get(ref, lender_id=branch)
    if app is None:
        return
    f = app["file"]
    cf, sc = f.get("cash_flow", {}), f.get("readiness_score", {})
    st.markdown(f"<div class='cs-band'><h3>{app['business_name']} · {app['owner_name']} · {app['ref']}</h3>"
                f"<p>{(app['trade'] or '').replace('_', ' ').title()} · {app['district']}, {app['state']} · {_inr(app['amount'])} · "
                f"<span class='pill {app['status']}'>{labels[app['status']]}</span></p></div>", unsafe_allow_html=True)
    st.caption(t["owner_ok"] + " " + t["privacy"])
    with store.connect() as con:
        history = audit.verify_ref(con, ref)
    if history.ok:
        st.caption("🔒 " + t["history_ok"].format(n=history.events))
    else:
        st.error(t["history_bad"] + "\n\n" + "\n".join(f"- {p}" for p in history.problems))
    with st.expander(t["history"]):
        for e in app["events"]:
            note = f" · {e['note']}" if e.get("note") else ""
            st.markdown(f"`{e['at'].replace('T', ' ')}` **{labels.get(e['status'], e['status'])}** · {e.get('actor') or ''}{note}")

    flags = app.get("review_flags", [])
    tabs = st.tabs([t["summary"], t["cashflow"], t["schemes"], t["docs"], t["full"], t["flags"].format(n=len(flags))])
    with tabs[0]:
        a, b = st.columns([1, 2])
        a.markdown(f"<div class='cs-card'><div class='score-big'>{sc.get('total', '–')}</div><div class='small'>{t['score']} · {sc.get('band', '')}</div>"
                   f"<div class='small' style='margin-top:8px'>EMI ≈ {_inr(sc.get('emi', 0))}/month</div></div>", unsafe_allow_html=True)
        plan_rows = "".join(f"<li><b>{p['name']}</b>: {_inr(p['amount'])} @ ~{p['rate']:g}% · {p['tenure_months']} months</li>" for p in app["plan"])
        b.markdown(f"<div class='cs-card'><b>{t['plan']}</b><ul>{plan_rows}</ul></div>", unsafe_allow_html=True)
        html = "".join(f"<div class='factor'><div class='fh'><b>{x['name']}</b><span>{x['points']:g} / {x['max_points']:g}</span></div>"
                       f"<div class='bar'><div style='width:{max(0, x['points']) / x['max_points'] * 100:.0f}%'></div></div>"
                       f"<div class='fm'>{x['measured']}</div></div>" for x in sc.get("factors", []))
        st.markdown(f"<div class='cs-card'><b>{t['why']}</b>{html}</div>", unsafe_allow_html=True)
    with tabs[1]:
        k = st.columns(4)
        for col, (v, l) in zip(k, [(_inr(cf.get("avg_monthly_inflow", 0)), t["avg_in"]), (_inr(cf.get("avg_monthly_surplus", 0)), t["surplus"]),
                                   (f"{round(cf.get('digital_share', 0) * 100)}%", t["digital"]), (cf.get("bounced_count", 0), t["bounces"])]):
            col.markdown(f"<div class='cs-stat'><div class='v'>{v}</div><div class='l'>{l}</div></div>", unsafe_allow_html=True)
        if cf.get("monthly"):
            mdf = pd.DataFrame(cf["monthly"]).set_index("month")
            st.bar_chart(mdf, color=["#E8A33D", "#16233F"], height=280, stack=False)
    with tabs[2]:
        for r in f.get("scheme_results", []):
            if r["status"] == "not_fit":
                continue
            crit = "".join(f"<div class='crit {c['status']}'>{c['text']} <a href='{c['source_url']}' target='_blank'>[{c['source_title']}]</a></div>"
                           for c in r["criteria"])
            st.markdown(f"<div class='cs-card'><span class='pill {r['status']}'>{r['status'].replace('_', ' ')}</span>"
                        f"<h4 style='margin:6px 0'>{r['name']}</h4>{crit}</div>", unsafe_allow_html=True)
    with tabs[3]:
        icons = {"have": "✅", "missing": "⬜", "ready": "✨"}
        for d in app["documents"]:
            st.markdown(f"{icons.get(d['status'], '•')} {d['label']}")
    with tabs[4]:
        st.markdown(app["draft_md"] or "")
        st.download_button("Download JSON loan file", app["file_json"] or "{}", file_name=f"{app['ref']}.json")
    with tabs[5]:
        st.caption(t["flags_note"])
        if not flags:
            st.markdown(t["flags_none"])
        for fl in flags:
            # payer names come from the uploaded statement, so escape everything shown as HTML
            st.markdown(f"<div class='cs-card'><b>{escape(fl['title'])}</b><p>{escape(fl['detail'])}</p>"
                        f"<p><i>{t['flags_ask']}:</i> {escape(fl['ask'])}</p></div>", unsafe_allow_html=True)
            if fl.get("transactions"):
                st.dataframe(pd.DataFrame(fl["transactions"]), hide_index=True, width="stretch")

    st.markdown(f"#### {t['action']}")
    with st.form(f"act_{ref}"):
        c1, c2 = st.columns([1, 2])
        new_status = c1.selectbox(t["status"], store.STATUSES, index=store.STATUSES.index(app["status"]), format_func=labels.get)
        note = c2.text_input(t["note"], app.get("officer_note") or "")
        if st.form_submit_button(t["save"], type="primary"):
            store.update_status(ref, new_status, note, lender_id=branch)
            st.toast(t["saved"])
            st.rerun()
