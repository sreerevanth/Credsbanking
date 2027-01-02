"""Bank officer workspace: the lender side of Credsbanking."""

from __future__ import annotations

import csv
import hmac
import io
import os
from datetime import datetime
from html import escape

import pandas as pd
import streamlit as st

from credsbanking import audit, auth, demo_seed, oidc, store
from credsbanking.score import _inr
from ui.common import lang
from ui.common import t as texts

SEARCH_FIELDS = ("ref", "business_name", "district")
# Sort menu: option -> (column, highest first). The labels are in the locale files, under officer.sorts.
SORTS = {"newest": ("created_at", True), "oldest": ("created_at", False),
         "score_high": ("score", True), "score_low": ("score", False),
         "amount_high": ("amount", True), "amount_low": ("amount", False)}
# The only columns that go in the CSV. Gender and social category must never be added here.
CSV_FIELDS = ("ref", "business_name", "trade", "district", "amount", "score", "status", "missing_docs", "created_at")


def _ago(iso: str) -> str:
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    days = (datetime.now() - d).days
    if days <= 0:
        return d.strftime(texts("officer")["today"])
    return texts("officer")["days_ago"].format(n=days)


def search_queue(apps: list[dict], query: str) -> list[dict]:
    """Files whose reference, business name or district contains ``query``, ignoring case."""
    q = query.strip().casefold()
    return [a for a in apps if any(q in (a[f] or "").casefold() for f in SEARCH_FIELDS)]


def sort_queue(apps: list[dict], order: str) -> list[dict]:
    """Files in the chosen order. A file with no value in that column always goes last."""
    field, highest_first = SORTS[order]
    known = sorted((a for a in apps if a[field] is not None), key=lambda a: a[field], reverse=highest_first)
    return known + [a for a in apps if a[field] is None]


def _csv_safe(value):
    """Stop a spreadsheet from running text an owner typed, such as ``=HYPERLINK(...)``, as a formula."""
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def queue_csv(apps: list[dict], headers: dict, labels: dict) -> bytes:
    """The given files as CSV: ``CSV_FIELDS`` only, with plain numbers and full dates."""
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([headers[f] for f in CSV_FIELDS])
    for a in apps:
        row = {**a, "status": labels[a["status"]], "trade": (a["trade"] or "").replace("_", " ")}
        writer.writerow([_csv_safe(row[f]) for f in CSV_FIELDS])
    return out.getvalue().encode("utf-8-sig")  # the BOM makes Excel read Hindi correctly


def officer_pin() -> str:
    """The PIN that guards this page, from ``CREDSBANKING_OFFICER_PIN``. Empty means demo mode (no lock)."""
    return os.environ.get("CREDSBANKING_OFFICER_PIN", "").strip()


def _unlocked(t: dict) -> bool:
    pin = officer_pin()
    if not pin or st.session_state.get("officer_ok"):
        return True
    st.markdown(f"## 🏦 {t['title']}")
    st.info(t["lock"])
    with st.form("officer_lock"):
        given = st.text_input(t["pin"], type="password")
        if st.form_submit_button(t["unlock"]):
            if hmac.compare_digest(given.strip(), pin):
                st.session_state.officer_ok = True
                st.rerun()
            st.error(t["bad_pin"])
    return False


def _browser_binding_token() -> str | None:
    """Extract the stable browser-binding token from Streamlit's ``_streamlit_xsrf`` cookie."""
    try:
        cookies = st.context.cookies
        raw = cookies.get("_streamlit_xsrf") if cookies else None
    except Exception:
        return None
    return oidc.extract_browser_binding(raw)


def _clear_oidc_session(*, keep_error: bool = False) -> None:
    """Remove cached OIDC auth state and sensitive officer workspace selections."""
    for key in ("oidc_session", "oidc_principal", "oidc_pending", "provider_logout", "officer_sel", "queue_search"):
        st.session_state.pop(key, None)
    if not keep_error:
        st.session_state.pop("oidc_error", None)
    for key in list(st.session_state.keys()):
        if isinstance(key, str) and key.startswith("queue_table_"):
            st.session_state.pop(key, None)


def _authenticate_oidc(t: dict) -> auth.Principal | None:
    """Handle browser-bound OIDC sign-in, callback validation, and bounded session expiry.

    Never falls back to demo mode on missing browser binding, failed validation, or session expiry.
    """
    session = st.session_state.get("oidc_session")
    if session is not None:
        if isinstance(session, auth.AuthenticatedSession) and not session.is_expired():
            return session.principal
        # Session expired or malformed: clear auth and sensitive officer state, then require fresh sign-in.
        _clear_oidc_session()
        st.session_state["oidc_error"] = t["oidc_session_expired"]
    elif "oidc_principal" in st.session_state:
        # Never trust a legacy/bare principal without a bounded AuthenticatedSession.
        _clear_oidc_session()
        st.session_state["oidc_error"] = t["oidc_session_expired"]

    try:
        client = oidc.get_oidc_client("ui")
    except auth.AuthError as exc:
        st.markdown(f"## 🏦 {t['title']}")
        st.error(t["oidc_config_error"].format(error=str(exc)))
        return None

    binding = _browser_binding_token()
    qp = st.query_params
    if any(key in qp for key in ("error", "code", "state")):
        st.session_state.pop("oidc_pending", None)
    if "error" in qp:
        qp.clear()
        st.session_state["oidc_error"] = t["oidc_failed"]
    elif "code" in qp or "state" in qp:
        code = str(qp.get("code") or "")
        state = str(qp.get("state") or "")
        qp.clear()
        if not binding:
            st.session_state["oidc_error"] = t["oidc_browser_binding_error"]
        else:
            try:
                new_session = client.complete_login_session(code, state, browser_binding=binding)
            except auth.AuthorizationError:
                st.session_state["oidc_error"] = t["oidc_forbidden"]
            except auth.IdPUnavailableError:
                st.session_state["oidc_error"] = t["oidc_unavailable"]
            except auth.AuthError:
                st.session_state["oidc_error"] = t["oidc_failed"]
            else:
                _clear_oidc_session()
                st.session_state["oidc_session"] = new_session
                st.rerun()

    st.markdown(f"## 🏦 {t['title']}")
    if logout := st.session_state.get("provider_logout"):
        st.link_button(t["provider_logout"], url=logout)
    st.info(t["oidc_prompt"])
    err = st.session_state.get("oidc_error")
    if err:
        st.error(err)
    if not binding:
        st.error(t["oidc_browser_binding_error"])
        st.caption(t["oidc_note"])
        return None
    try:
        pending = st.session_state.get("oidc_pending")
        if not pending or not client.login_pending(pending[1], binding):
            pending = client.begin_login(browser_binding=binding)
            st.session_state["oidc_pending"] = pending
        auth_url, _ = pending
    except auth.AuthError:
        st.error(t["oidc_unavailable"])
        return None
    st.link_button(t["oidc_sign_in"], url=auth_url, type="primary")
    st.caption(t["oidc_note"])
    return None


def _authenticate(t: dict) -> auth.Principal | None:
    try:
        mode = auth.resolve_auth_mode("ui")
    except auth.AuthConfigError as exc:
        st.markdown(f"## 🏦 {t['title']}")
        st.error(t["oidc_config_error"].format(error=str(exc)))
        return None

    if mode == "oidc":
        return _authenticate_oidc(t)

    if mode == "demo_pin":
        if not _unlocked(t):
            return None
        return auth.demo_principal("demo_pin")

    return auth.demo_principal("demo_open")


def _role_label(t: dict, role: str) -> str:
    return t.get("roles", {}).get(role, role)


def render() -> None:
    t = texts("officer")
    principal = _authenticate(t)
    if principal is None:
        return
    labels = store.STATUS_LABELS[lang()]
    demo_seed.seed()
    head, btn = st.columns([4, 1])
    head.markdown(f"## 🏦 {t['title']}")
    if principal.auth_mode == "oidc":
        head.caption(
            t["oidc_branch_banner"].format(
                branch=principal.branch_id,
                role=_role_label(t, principal.role),
                user=principal.display_name or principal.subject,
            )
        )
        if btn.button(t["oidc_sign_out"], width="stretch"):
            _clear_oidc_session()
            client = oidc.get_oidc_client("ui")
            if client.config.post_logout_redirect_uri:
                st.session_state["provider_logout"] = client.logout_url()
            st.rerun()
        if principal.role == "auditor":
            st.info(t["auditor_readonly"])
    else:
        head.caption(t["branch_locked"] if officer_pin() else t["branch"])
        if officer_pin() and head.button(t["lock_out"]):
            st.session_state.pop("officer_ok", None)
            st.rerun()
        if btn.button(t["reset"], width="stretch"):
            demo_seed.seed(force=True)
            st.session_state.pop("officer_sel", None)
            st.toast(t["reset_done"])
            st.rerun()

    apps = store.list_all(branch_id=principal.branch_id)
    today = datetime.now().date().isoformat()
    if principal.auth_mode == "oidc" and principal.can_view_audit and principal.branch_id:
        with st.expander(t["audit_panel"]):
            rep = store.verify_branch_audit(principal.branch_id)
            if rep["ok"]:
                st.success(t["audit_panel_ok"].format(n=rep["events"], apps=rep["applications_checked"], branch=principal.branch_id))
            else:
                st.error(t["history_bad"] + "\n\n" + "\n".join(f"- {p}" for p in rep["problems"]))
            st.download_button(
                t["audit_export"],
                store.export_branch_audit(principal.branch_id),
                file_name=f"credsbanking_audit_{principal.branch_id}_{today}.jsonl",
                mime="application/x-ndjson",
            )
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
    find, order, export = st.columns([3, 2, 2], vertical_alignment="bottom")
    query = find.text_input(t["search"], placeholder=t["search_hint"], key="queue_search")
    # No key here: with one, the menu keeps showing the old language's label after a language switch.
    sort_by = order.selectbox(t["sort"], list(SORTS), format_func=t["sorts"].get)
    apps = sort_queue(search_queue(apps, query), sort_by)
    export.download_button(t["csv"], queue_csv(apps, t["cols"], labels), file_name=f"credsbanking_queue_{today}.csv",
                           mime="text/csv", disabled=not apps, width="stretch")
    df = pd.DataFrame([{**{c: a[c] for c in t["cols"]}, "status": labels[a["status"]], "amount": _inr(a["amount"] or 0),
                        "created_at": _ago(a["created_at"]), "trade": (a["trade"] or "").replace("_", " ")} for a in apps])
    if df.empty:
        st.info(t["no_match"])
        return
    df = df.rename(columns=t["cols"])
    # Streamlit remembers the selected row by its number, so a new order needs a new key.
    # Otherwise, sorting the table would open whichever file moved into that row.
    table_key = f"queue_table_{hash(tuple(a['ref'] for a in apps))}"
    event = st.dataframe(df, hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
                         column_config={t["cols"]["score"]: st.column_config.ProgressColumn(t["cols"]["score"], min_value=0, max_value=100, format="%d")},
                         key=table_key)
    rows = event.selection.rows if event and event.selection else []
    if rows:
        st.session_state.officer_sel = apps[rows[0]]["ref"]
    ref = st.session_state.get("officer_sel")
    if not ref or not any(a["ref"] == ref for a in apps):
        st.caption(t["pick"])
        return

    app = store.get(ref, branch_id=principal.branch_id)
    if not app:
        st.caption(t["pick"])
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

    if not principal.can_update_status:
        st.caption(t["auditor_readonly"])
        return

    st.markdown(f"#### {t['action']}")
    with st.form(f"act_{ref}"):
        c1, c2 = st.columns([1, 2])
        new_status = c1.selectbox(t["status"], store.STATUSES, index=store.STATUSES.index(app["status"]), format_func=labels.get)
        note = c2.text_input(t["note"], app.get("officer_note") or "")
        if st.form_submit_button(t["save"], type="primary"):
            try:
                store.update_status(
                    ref,
                    new_status,
                    note,
                    actor=principal.actor_id,
                    branch_id=principal.branch_id,
                )
            except LookupError:
                st.error(t["no_match"])
            else:
                st.toast(t["saved"])
                st.rerun()
