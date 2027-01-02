"""The offline Credsbanking agent: one named assistant per language (names in data/assistants.json).

A conversational agent that needs no API key. It gathers facts through chat (in any
language with a locale file, and Hinglish), reads documents, calls the same deterministic tools as the rest of
the app (profile, scheme engine, score, application drafter) and answers follow-up
questions. It never decides eligibility on its own and never submits without the
owner pressing "Approve".

Replies are plain dicts so the UI can render them as chat bubbles and cards:
    {"kind": "text" | "profile" | "schemes" | "score" | "application" | "submitted",
     "text": str, "quick": [str, ...]}
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Optional

from .. import i18n
from ..case import Analysis, analyze, build_package
from ..models import Applicant
from ..schemes import find_scheme, localized, rules_for
from ..score import _inr
from .nlu import (
    TRADE_SECTOR,
    VISHWAKARMA_TRADES,
    extract_facts,
    find_trade,
    has_text,
    has_word,
    intent,
    normalize,
    parse_amount,
    scheme_words,
    yes_no,
)


class _Texts(dict):
    """``S[lang]``: the agent's lines for ``lang`` from ``locales/<lang>.json`` (English fills any gaps)."""

    def __missing__(self, lang: str) -> dict:
        t = dict(i18n.section(lang, "agent"))
        t["new_words"] = {True: t["new_words"]["true"], False: t["new_words"]["false"]}
        return t


S = _Texts()

SCHEME_WORDS = {
    "pm_vishwakarma_t1": r"vishwakarma|विश्वकर्मा",
    "pmmy_kishore": r"mudra|मुद्रा",
    "pmegp": r"pmegp|पीएमईजीपी",
    "stand_up_india": r"stand.?up|स्टैंड.?अप",
    "cgtmse": r"cgtmse",
    "cgfmu": r"cgfmu",
}


@dataclass
class CaseState:
    applicant: Applicant = field(default_factory=lambda: Applicant(enterprise_size="micro"))
    txns: Optional[list] = None
    statement_name: str = ""
    statement_is_sample: bool = False
    have_docs: set = field(default_factory=set)
    quotation: Optional[object] = None
    lang: str = "en"
    pending: Optional[str] = None
    asked: set = field(default_factory=set)
    analysis: Optional[Analysis] = None
    stage: str = "collect"          # collect | analyzed | application | submitted
    package: Optional[object] = None
    submitted_ref: str = ""


QUESTION_ORDER = ["trade", "loan_amount", "is_new_unit", "statement", "udyam_registered", "has_default",
                  "age", "vishwakarma_trained", "prior_scheme_loan", "category"]


class OfflineAgent:
    def __init__(self, state: CaseState):
        self.s = state

    # ------------------------------------------------------------ helpers
    @property
    def t(self) -> dict:
        return S[i18n.supported(self.s.lang)]

    def _reply(self, text: str, kind: str = "text", quick: Optional[list] = None) -> dict:
        return {"kind": kind, "text": text, "quick": quick or []}

    def _needed(self) -> Optional[str]:
        a = self.s.applicant
        for key in QUESTION_ORDER:
            if key in self.s.asked and key not in ("statement",):
                continue
            if key == "trade" and not a.trade:
                return key
            if key == "loan_amount" and not a.loan_amount:
                return key
            if key == "is_new_unit" and a.is_new_unit is None:
                return key
            if key == "statement" and self.s.txns is None:
                return key
            if key == "udyam_registered" and a.udyam_registered is None:
                return key
            if key == "has_default" and a.has_default is None:
                return key
            if key == "age" and a.age is None:
                return key
            if key == "vishwakarma_trained" and a.trade in VISHWAKARMA_TRADES and a.vishwakarma_trained is None:
                return key
            if key == "prior_scheme_loan" and a.trade in VISHWAKARMA_TRADES and a.prior_scheme_loan is None:
                return key
            if (key == "category" and a.is_new_unit and (a.loan_amount or 0) >= 1_000_000
                    and a.gender is None and a.social_category is None):
                return key
        return None

    def _ask(self, key: str) -> dict:
        self.s.pending = key
        t = self.t
        if key == "trade":
            return self._reply(t["q_trade"], quick=t["q_trade_quick"])
        if key == "loan_amount":
            return self._reply(t["q_amount"], quick=t["q_amount_quick"])
        if key == "is_new_unit":
            return self._reply(t["q_new"], quick=t["q_new_quick"])
        if key == "statement":
            return self._reply(t["q_statement"], quick=t["q_statement_quick"])
        if key == "udyam_registered":
            return self._reply(t["q_udyam"], quick=t["q_udyam_quick"])
        if key == "has_default":
            return self._reply(t["q_default"], quick=t["q_default_quick"])
        if key == "age":
            return self._reply(t["q_age"], quick=t["q_age_quick"])
        if key == "vishwakarma_trained":
            trade = t["trade_names"].get(self.s.applicant.trade, self.s.applicant.trade.replace("_", " "))
            return self._reply(t["q_trained"].format(trade=trade), quick=t["q_trained_quick"])
        if key == "prior_scheme_loan":
            return self._reply(t["q_prior"], quick=t["q_prior_quick"])
        if key == "category":
            return self._reply(t["q_category"], quick=t["q_category_quick"])
        if key == "owner_name":
            return self._reply(t["q_owner"])
        if key == "business_name":
            return self._reply(t["q_business"])
        raise ValueError(key)

    def _describe(self, facts: dict) -> str:
        t = self.t
        parts = []
        for k, v in facts.items():
            if k in ("sector",):
                continue
            label = t["fact_names"].get(k)
            if not label:
                continue
            if k == "loan_amount":
                v = _inr(v)
            elif k == "trade":
                v = t["trade_names"].get(v, v.replace("_", " "))
            elif k == "is_new_unit":
                v = t["new_words"][v]
            elif isinstance(v, bool):
                v = t["yes"] if v else t["no"]
            elif isinstance(v, float):
                v = f"{v:g}"
            parts.append(f"{label}: **{v}**")
        return ", ".join(parts)

    def _apply(self, facts: dict) -> None:
        for k, v in facts.items():
            setattr(self.s.applicant, k, v)
        self.s.analysis = None  # facts changed: results must be recomputed

    # ------------------------------------------------------------ analysis
    def _analyze(self) -> list[dict]:
        self.s.analysis = analyze(self.s.applicant, self.s.txns, self.s.lang)
        self.s.stage = "analyzed"
        t = self.t
        return [
            self._reply(t["analyzing"]),
            self._reply("", kind="profile"),
            self._reply("", kind="schemes"),
            self._reply("", kind="score"),
            self._reply(t["after"], quick=t["after_quick"]),
        ]

    def _continue(self, prefix: Optional[list] = None) -> list[dict]:
        out = list(prefix or [])
        nxt = self._needed()
        if nxt:
            out.append(self._ask(nxt))
        elif self.s.stage == "collect" or self.s.analysis is None:
            self.s.pending = None
            out.extend(self._analyze())
        return out

    # ------------------------------------------------------------ events
    def start(self) -> list[dict]:
        return [self._reply(self.t["hello"], quick=self.t["hello_quick"])]

    def load_demo(self) -> list[dict]:
        from pathlib import Path

        from ..statement import read_statement
        sample = Path(__file__).resolve().parents[2] / "data" / "sample_statement_sunita.csv"
        self.s.applicant = Applicant(
            business_name="Sunita Tailoring Works", owner_name="Sunita", trade="tailor", sector="manufacturing",
            enterprise_size="micro", is_new_unit=False, years_in_business=4, loan_amount=300000,
            loan_purpose="Two sewing machines and fabric stock before wedding season", age=34, has_default=False,
            udyam_registered=False, vishwakarma_trained=None, prior_scheme_loan=False,
            district="Bhilwara", state="Rajasthan")
        self.s.txns = read_statement(sample)
        self.s.statement_name = self.t["sample_name"]
        self.s.statement_is_sample = True
        self.s.have_docs.discard("bank_statement")
        self.s.asked = {"vishwakarma_trained"}
        return self._continue([self._reply(self.t["demo_intro"])])

    def statement_loaded(self, txns: list, name: str, is_sample: bool = False) -> list[dict]:
        self.s.txns = txns
        self.s.statement_name = name
        self.s.statement_is_sample = is_sample
        if is_sample:
            self.s.have_docs.discard("bank_statement")
        else:
            self.s.have_docs.add("bank_statement")
        self.s.analysis = None
        if self.s.stage != "collect":
            self.s.stage = "collect"
        return self._continue([self._reply(self.t["statement_ok"].format(n=len(txns), name=name))])

    def quotation_loaded(self, reading) -> list[dict]:
        t = self.t
        if not reading or not reading.total:
            return [self._reply(t["quote_fail"])]
        self.s.quotation = reading
        self.s.have_docs.add("quotation")
        note = ""
        if not self.s.applicant.loan_amount:
            self.s.applicant.loan_amount = int(reading.total)
            note = t["quote_amount_note"].format(total=_inr(reading.total))
        if not self.s.applicant.loan_purpose and reading.items:
            self.s.applicant.loan_purpose = ", ".join(d for d, _ in reading.items[:3])
        out = [self._reply(t["quote_ok"].format(vendor=reading.vendor.title(), total=_inr(reading.total),
                                                amount_note=note),
                           quick=t["after_quick"] if self.s.stage == "analyzed" else [])]
        if self.s.stage == "collect":
            return self._continue(out)
        if self.s.stage == "application":
            return out + self._prepare_application()
        return out

    def approve_and_submit(self) -> list[dict]:
        from .. import store
        from ..case import submission_kwargs
        if self.s.statement_is_sample:
            return [self._reply(i18n.section(i18n.supported(self.s.lang), "ui")["blocked_sample"])]
        pkg = build_package(self.s.applicant, self.s.txns, self.s.have_docs,
                            statement_is_sample=self.s.statement_is_sample)
        try:
            ref = store.submit(**submission_kwargs(pkg))
        except store.BranchRoutingError:
            return [self._reply(i18n.section(i18n.supported(self.s.lang), "ui")["branch_required"])]
        self.s.submitted_ref = ref
        self.s.stage = "submitted"
        return [self._reply(self.t["submitted"].format(ref=ref), kind="submitted")]

    # ------------------------------------------------------------ intents
    def _intent(self, text: str) -> Optional[list[dict]]:
        t, low = self.t, normalize(text).lower()
        if re.search(r"start over|restart|reset|फिर से शुरू|dobara", low) or intent(text, "restart"):
            lang = self.s.lang
            self.__init__(CaseState(lang=lang))
            self.s = CaseState(lang=lang)
            return [self._reply(t["restart"])] + self.start()
        if re.search(r"\bdemo\b|डेमो", low) or intent(text, "demo"):
            return self.load_demo()
        if re.search(r"sample statement|सैंपल", low) or intent(text, "sample"):
            from pathlib import Path

            from ..statement import read_statement
            sample = Path(__file__).resolve().parents[2] / "data" / "sample_statement_sunita.csv"
            return self.statement_loaded(read_statement(sample), t["sample_name"], is_sample=True)
        if re.search(r"safe|privacy|data|सुरक्षित|डेटा|surakshit", low) or intent(text, "privacy"):
            return [self._reply(t["privacy"])] + self._continue()
        if (re.search(r"which schemes|what schemes|schemes exist|kaun.?si yojana|कौन-सी योजना|कौन सी योजना", low)
                or intent(text, "schemes")):
            rules = rules_for(self.s.applicant.state)
            rows = "\n".join(f"- **{localized(r, 'name', self.s.lang)}**: {localized(r, 'summary', self.s.lang)}"
                             for r in rules["schemes"] if r["id"] not in ("pmmy_shishu", "pmmy_tarun", "pmmy_tarun_plus"))
            return [self._reply(t["schemes_list"].format(rows=rows))] + self._continue()
        if re.search(r"why not|kyon nahi|kyu nahi|क्यों नहीं|kyun nahi", low) or intent(text, "why_not"):
            return self._why_not(self._scheme_in(text))
        if re.search(r"what is|kya hai|क्या है|tell me about|batao|बताइए|explain", low) or intent(text, "what_is"):
            sid = self._scheme_in(text)
            if sid:
                return [self._scheme_info(sid)] + ([self._ask(self.s.pending)] if self.s.pending else [])
        if re.search(r"improve|score kaise|स्कोर कैसे|badha|बढ़ा", low) or intent(text, "improve"):
            return self._improve()
        if re.search(r"document|dastavez|दस्तावेज़|दस्तावेज|kagaz|कागज़|papers", low) or intent(text, "documents"):
            return self._documents()
        if re.search(r"\bemi\b|kist|किस्त|interest|byaj|ब्याज", low) or intent(text, "emi"):
            return self._emi()
        if re.search(r"prepare|application|aavedan|आवेदन|apply", low) or intent(text, "prepare"):
            return self._prepare_application()
        return None

    def _scheme_in(self, text: str) -> Optional[str]:
        low = normalize(text).lower()
        for sid, pat in SCHEME_WORDS.items():
            if re.search(pat, low) or has_text(text, scheme_words(sid)):
                return sid
        state_schemes = (r for r in rules_for(self.s.applicant.state)["schemes"] if r.get("pack"))
        return next((r["id"] for r in state_schemes if has_text(text, r.get("also_called", []))), None)

    def _scheme_info(self, sid: str) -> dict:
        rule = find_scheme(sid)
        lang = self.s.lang
        src = " · ".join(f"[{s['title']}]({s['url']})" for s in rule["sources"])
        return self._reply(f"**{localized(rule, 'name', lang)}**: {localized(rule, 'summary', lang)}\n\n"
                           f"{localized(rule, 'benefit', lang)}\n\n{self.t['sources']}: {src}")

    def _need_analysis(self) -> Optional[list[dict]]:
        if self.s.analysis is None:
            if self._needed():
                return [self._reply(self.t["need_more"])] + self._continue()
            self._analyze()
        return None

    def _why_not(self, sid: Optional[str]) -> list[dict]:
        early = self._need_analysis()
        if early:
            return early
        t = self.t
        res = next((r for r in self.s.analysis.results if sid and r.scheme_id == sid), None)
        if res is None or res.status != "not_fit":
            if sid:
                return [self._reply(t["why_not_none"]), self._scheme_info(sid)]
            res = next((r for r in self.s.analysis.results if r.status == "not_fit"), None)
            if res is None:
                return [self._reply(t["why_not_none"])]
        rows = "\n".join(f"- ❌ {c.text} — [{c.source_title}]({c.source_url})" for c in res.criteria if c.status == "fail")
        return [self._reply(t["why_not"].format(name=res.name, rows=rows), quick=t["after_quick"])]

    def _improve(self) -> list[dict]:
        early = self._need_analysis()
        if early:
            return early
        t = self.t
        fixes = sorted((f for f in self.s.analysis.score.factors if f.improve), key=lambda f: f.points - f.max_points)
        if not fixes:
            return [self._reply(t["improve_none"])]
        rows = "\n".join(f"- **{f.name}** ({f.points:g}/{f.max_points:g}): {f.improve}" for f in fixes[:3])
        return [self._reply(t["improve"].format(rows=rows), quick=t["after_quick"])]

    def _documents(self) -> list[dict]:
        from ..application import document_checklist
        t = self.t
        plan = self.s.analysis.plan if self.s.analysis else []
        items = document_checklist(self.s.applicant, self.s.have_docs, plan)
        icon = {"have": "✅", "missing": "⬜", "ready": "✨"}
        labels = i18n.section(self.s.lang, "docs")
        rows = "\n".join(f"- {icon[i['status']]} {labels.get(i['key'], i['label'])}" for i in items)
        return [self._reply(t["docs"].format(rows=rows), quick=t["app_quick"] if self.s.stage == "application" else t["after_quick"])]

    def _emi(self) -> list[dict]:
        early = self._need_analysis()
        if early:
            return early
        t = self.t
        a = self.s.analysis
        unit = t["months_unit"]
        rows = "\n".join(f"- **{p['name']}**: {_inr(p['amount'])} @ ~{p['rate']:g}% · {p['tenure_months']} {unit}" for p in a.plan)
        return [self._reply(t["emi"].format(rows=rows, emi=_inr(Decimal(a.score.emi) / Decimal(100))), quick=t["after_quick"])]

    def _prepare_application(self) -> list[dict]:
        early = self._need_analysis()
        if early:
            return early
        if not self.s.applicant.owner_name:
            return [self._ask("owner_name")]
        if not self.s.applicant.business_name:
            return [self._ask("business_name")]
        self.s.pending = None
        self.s.package = build_package(self.s.applicant, self.s.txns, self.s.have_docs,
                                       statement_is_sample=self.s.statement_is_sample)
        self.s.stage = "application"
        return [self._reply(self.t["app_ready"], kind="application", quick=self.t["app_quick"])]

    # ------------------------------------------------------------ main entry
    def handle(self, text: str) -> list[dict]:
        text = (text or "").strip()
        if not text:
            return []
        pending = self.s.pending

        # Free-text answers for names
        if pending in ("owner_name", "business_name"):
            setattr(self.s.applicant, pending, text.strip().title() if text.isascii() else text.strip())
            self.s.pending = None
            return self._prepare_application()

        intent = self._intent(text)
        if intent is not None:
            return intent

        facts = extract_facts(text)
        # Answers to the pending question
        yn = yes_no(text)
        low = normalize(text).lower()
        unsure = (bool(re.search(r"not sure|pata nahi|पता नहीं|don't know|skip|छोड़ें|neither|कोई नहीं", low))
                  or has_text(text, i18n.nlu_words("unsure")))
        if pending == "trade" and "trade" not in facts and len(text) > 1:
            facts["trade"] = find_trade(text) or "other"
            facts["sector"] = TRADE_SECTOR.get(facts["trade"], "services")
        if pending == "loan_amount" and "loan_amount" not in facts:
            amt = parse_amount(text)
            if amt:
                facts["loan_amount"] = amt
        if pending == "is_new_unit" and "is_new_unit" not in facts and yn is not None:
            facts["is_new_unit"] = yn
        if pending == "age" and "age" not in facts:
            if re.search(r"under 18|18 से कम|below 18", low) or has_word(text, i18n.nlu_words("age_under")):
                facts["age"] = 17
            elif (re.search(r"18 or older|18 या ज़्यादा|above 18|over 18|adult", low)
                  or has_word(text, i18n.nlu_words("age_over"))):
                facts["age"] = 18
            else:
                m = re.search(r"\b(\d{2})\b", low)
                if m:
                    facts["age"] = int(m.group(1))
        if pending in ("udyam_registered", "has_default", "vishwakarma_trained", "prior_scheme_loan"):
            if unsure:
                self.s.asked.add(pending)
            elif yn is not None:
                facts[pending] = yn
        if pending == "category":
            self.s.asked.add("category")
        if pending == "statement" and unsure:
            pass

        if not facts and not (pending and pending in self.s.asked):
            if pending:
                return [self._reply(self.t["unknown"]), self._ask(pending)]
            return [self._reply(self.t["unknown"], quick=self.t["after_quick"] if self.s.analysis else self.t["hello_quick"])]

        self._apply(facts)
        if self.s.stage in ("analyzed", "application", "submitted") and facts:
            self.s.stage = "collect"
        prefix = [self._reply(self.t["got"].format(facts=self._describe(facts)))] if self._describe(facts) else []
        return self._continue(prefix)
