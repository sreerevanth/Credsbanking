"""Credsbanking REST API: the same engine as the app, for other channels.

A WhatsApp bot, an SHG federation's app, or a bank's own system can use Credsbanking
without the Streamlit UI. The guarantees stay the same:

- Eligibility only ever comes from the cited rule engine.
- A file reaches the bank only with ``owner_approved: true``, sent by the owner's channel.
- Gender and social category are used for scheme rules, never for the score, and are
  left out of the loan file sent to the bank.

Run it::

    credsbanking api                  # or: uvicorn credsbanking.api:app --reload

Interactive docs are at http://localhost:8000/docs.

Officer endpoints support optional OpenID Connect authentication (``CREDSBANKING_OIDC_*``)
with role-based and branch-scoped access control. When OIDC is not configured, legacy demo
mode uses ``CREDSBANKING_OFFICER_TOKEN`` with ``Authorization: Bearer <token>``.
"""

from __future__ import annotations

import hmac
import os
from dataclasses import asdict
from datetime import date as Date
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field

from . import __version__, audit, auth, i18n, oidc, store
from .case import analyze, build_package, submission_kwargs
from .documents import read_statement_file
from .models import Applicant, Transaction
from .profile import build_profile
from .schemes import load_rules, localized, match_schemes, pack_paths, rules_for, suggest_plan
from .states import state_key

Lang = Literal[tuple(i18n.languages())]  # every language with a locale file
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


# ---------------------------------------------------------------- request models

class ApplicantIn(BaseModel):
    """What the owner has told us. Leave a field out (or null) if it isn't known yet:
    the engine answers "needs info" instead of guessing."""

    model_config = ConfigDict(extra="forbid")

    business_name: str = ""
    owner_name: str = ""
    trade: Optional[str] = Field(None, examples=["tailor"])
    sector: Optional[Literal["manufacturing", "trading", "services", "allied_agriculture"]] = None
    enterprise_size: Optional[Literal["micro", "small", "medium"]] = "micro"
    is_new_unit: Optional[bool] = None
    years_in_business: Optional[float] = Field(None, ge=0)
    loan_amount: Optional[int] = Field(None, ge=0, examples=[300000])
    loan_purpose: str = ""
    age: Optional[int] = Field(None, ge=0, le=120)
    has_default: Optional[bool] = None
    udyam_registered: Optional[bool] = None
    prior_tarun_repaid: Optional[bool] = None
    vishwakarma_trained: Optional[bool] = None
    prior_scheme_loan: Optional[bool] = None
    gender: Optional[Literal["female", "male", "other"]] = None
    social_category: Optional[Literal["general", "obc", "sc", "st"]] = None
    area: Optional[Literal["urban", "rural"]] = None
    district: str = ""
    state: str = ""

    def to_applicant(self) -> Applicant:
        return Applicant(**self.model_dump())


class TransactionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    date: Date
    description: str = ""
    amount: float = Field(..., gt=0)
    direction: Literal["CR", "DR"]
    mode: str = "OTHER"
    counterparty: str = ""
    balance: Optional[float] = None

    def to_transaction(self) -> Transaction:
        return Transaction(**self.model_dump())


class EligibilityRequest(BaseModel):
    applicant: ApplicantIn
    lang: Lang = "en"


class AnalyzeRequest(BaseModel):
    applicant: ApplicantIn
    transactions: list[TransactionIn] = Field(..., min_length=1)
    lang: Lang = "en"


class SubmitRequest(BaseModel):
    applicant: ApplicantIn
    transactions: list[TransactionIn] = Field(..., min_length=1)
    documents_have: list[str] = Field(default_factory=list, examples=[["aadhaar", "pan", "bank_statement"]])
    owner_approved: bool = Field(..., description="Must be true. Set only after the owner has read the draft "
                                                  "and pressed approve in your channel.")
    statement_is_sample: bool = Field(
        ...,
        description="True when transactions come from synthetic demo data. "
                    "Sample-data applications cannot be submitted."
    )
    branch_id: Optional[str] = Field(
        None,
        description="Optional branch identifier assigned to the application for branch-scoped access.",
    )


class StatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["received", "under_review", "documents_requested", "sanctioned", "not_sanctioned"]
    note: str = Field("", max_length=2000)


# ---------------------------------------------------------------- helpers

def _txns(items: list[TransactionIn]) -> list[Transaction]:
    return sorted((t.to_transaction() for t in items), key=lambda t: t.date)


def _public_application(app: dict) -> dict:
    """What an owner's channel may see when tracking a file."""
    keep = ("ref", "created_at", "updated_at", "business_name", "amount", "score", "band", "status", "officer_note")
    out = {k: app.get(k) for k in keep}
    out["plan"] = app.get("plan", [])
    out["documents"] = app.get("documents", [])
    out["events"] = [{k: e[k] for k in ("at", "status", "note")} for e in app.get("events", [])]
    return out


def _raise_http_auth_error(exc: auth.AuthError) -> None:
    if isinstance(exc, auth.AuthenticationError):
        raise HTTPException(401, str(exc), headers={"WWW-Authenticate": "Bearer"}) from exc
    if isinstance(exc, auth.AuthorizationError):
        raise HTTPException(403, str(exc)) from exc
    raise HTTPException(503, str(exc)) from exc


def require_principal(authorization: Optional[str] = Header(None)) -> auth.Principal:
    """Authenticate an officer API caller using OIDC (preferred) or demo bearer token.

    Never falls back to demo authentication when OIDC is configured or partially configured.
    """
    try:
        mode = auth.resolve_auth_mode("api")
    except auth.AuthConfigError as exc:
        _raise_http_auth_error(exc)

    if mode == "oidc":
        scheme, _, given = (authorization or "").partition(" ")
        if scheme.lower() != "bearer" or not given.strip():
            raise HTTPException(401, "Missing bearer token.", headers={"WWW-Authenticate": "Bearer"})
        try:
            verifier = oidc.get_oidc_client("api")
            return verifier.authenticate_bearer(given.strip())
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)

    if mode == "disabled":
        raise HTTPException(
            503,
            "Officer API is disabled. Configure OIDC (CREDSBANKING_OIDC_*) or demo CREDSBANKING_OFFICER_TOKEN.",
        )

    token = os.environ.get("CREDSBANKING_OFFICER_TOKEN", "")
    scheme, _, given = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip(), token):
        raise HTTPException(401, "Missing or wrong officer token.", headers={"WWW-Authenticate": "Bearer"})
    return auth.demo_principal("demo_token")


def require_officer(principal: auth.Principal = Depends(require_principal)) -> str:
    return principal.role


# ---------------------------------------------------------------- app

def create_app() -> FastAPI:
    api = FastAPI(
        title="Credsbanking API",
        version=__version__,
        description="Cited scheme eligibility, cash-flow profiles and explainable readiness scores for "
                    "India's small businesses. Not financial advice; always confirm on the official scheme page.",
    )
    origins = [o.strip() for o in os.environ.get("CREDSBANKING_CORS_ORIGINS", "").split(",") if o.strip()]
    if origins:
        api.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["*"], allow_headers=["*"])

    @api.get("/health", tags=["meta"])
    def health() -> dict:
        rules = load_rules()
        return {"status": "ok", "version": __version__, "rules_checked_on": rules.get("checked_on"),
                "schemes": len(rules["schemes"]), "state_packs": list(pack_paths())}

    @api.get("/v1/statuses", tags=["meta"])
    def statuses(lang: Literal["en", "hi"] = Query("en")) -> list[dict[str, str]]:
        """Return application status keys with their English or Hindi labels."""
        labels = store.STATUS_LABELS[lang]
        return [
            {"key": status, "label": labels[status]}
            for status in store.STATUSES
        ]

    @api.get("/v1/schemes", tags=["schemes"])
    def schemes(lang: Lang = Query("en"),
                state: str = Query("", description="Add this state's own schemes, e.g. Gujarat")) -> dict:
        """The national schemes, and those of a state if there is a pack for it."""
        rules = rules_for(state)
        def pick(s: dict, k: str) -> str:
            return localized(s, k, lang)
        items = [{"id": s["id"], "scheme": s["scheme"], "name": pick(s, "name"), "kind": s["kind"],
                  "summary": pick(s, "summary"), "benefit": pick(s, "benefit"),
                  "max_amount": s.get("max_amount"), "indicative_rate": s.get("indicative_rate"),
                  "tenure_months": s.get("tenure_months"), "sources": s.get("sources", []),
                  "pack": state_key(s["pack"]["state"]) if s.get("pack") else "national",
                  "checked_on": (s.get("pack") or rules).get("checked_on")}
                 for s in rules["schemes"]]
        return {"checked_on": rules.get("checked_on"), "disclaimer": localized(rules, "disclaimer", lang),
                "schemes": items}

    @api.post("/v1/eligibility", tags=["schemes"])
    def eligibility(req: EligibilityRequest) -> dict:
        """Check every scheme for an applicant. No statement needed."""
        applicant = req.applicant.to_applicant()
        results = match_schemes(applicant, lang=req.lang)
        plan = suggest_plan(applicant, results, lang=req.lang)
        return {"results": [asdict(r) for r in results], "plan": plan}

    @api.post("/v1/statements/parse", tags=["statements"])
    async def parse_statement(file: UploadFile = File(...)) -> dict:
        """Read a CSV or PDF bank statement. The file is processed in memory and not stored."""
        data = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "Statement is larger than 10 MB.")
        try:
            txns = read_statement_file(file.filename or "statement.csv", data)
        except Exception as exc:  # parser errors are user errors here
            raise HTTPException(422, f"Couldn't read this statement: {exc}") from exc
        return {"transactions": [asdict(t) for t in txns], "profile": asdict(build_profile(txns))}

    @api.post("/v1/analyze", tags=["analysis"])
    def analyze_case(req: AnalyzeRequest) -> dict:
        """Full analysis: cash-flow profile, cited scheme results, cheapest-first plan, readiness score."""
        a = analyze(req.applicant.to_applicant(), _txns(req.transactions), req.lang)
        score_data = asdict(a.score)
        score_data["emi"] = score_data["emi"] / 100

        return {"profile": asdict(a.profile),"results": [asdict(r) for r in a.results],"plan": a.plan,"score": score_data,}

    @api.post("/v1/applications", status_code=201, tags=["applications"])
    def submit_application(req: SubmitRequest) -> dict:
        """Send an owner-approved file to the bank queue. Refused unless ``owner_approved`` is true."""
        if req.owner_approved is not True:
            raise HTTPException(403, "The owner must approve the application before it is sent.")
        if req.statement_is_sample:
            raise HTTPException(
                422,
                "Sample bank transactions cannot be submitted. "
                "Upload the applicant's real bank statement."
            )
        branch_id: Optional[str] = None
        if req.branch_id is not None:
            try:
                branch_id = auth.validate_branch_id(req.branch_id)
            except auth.AuthorizationError as exc:
                raise HTTPException(422, str(exc)) from exc
        pkg = build_package(req.applicant.to_applicant(), _txns(req.transactions), set(req.documents_have))
        try:
            ref = store.submit(**submission_kwargs(pkg), source="api", branch_id=branch_id)
        except store.BranchRoutingError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"ref": ref, "status": "received", "score": pkg.analysis.score.total,
                "checklist": pkg.checklist}

    @api.get("/v1/applications/{ref}", tags=["applications"])
    def track_application(ref: str) -> dict:
        """Owner-side tracking: status, officer note and timeline. The reference acts as the key."""
        app_ = store.get(ref)
        if not app_:
            raise HTTPException(404, "No application with that reference.")
        return _public_application(app_)

    @api.get("/v1/officer/me", tags=["officer"])
    def officer_me(principal: auth.Principal = Depends(require_principal)) -> dict:
        """Return the authenticated caller's verified identity summary and permissions."""
        return principal.public_dict()

    @api.get("/v1/officer/applications", tags=["officer"])
    def officer_queue(
        status: Optional[str] = None,
        branch_id: Optional[str] = Query(None, description="Optional branch filter (must match caller's branch)."),
        principal: auth.Principal = Depends(require_principal),
    ) -> dict:
        try:
            effective_branch = principal.enforce_branch(branch_id)
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)
        rows = store.list_all(branch_id=effective_branch)
        if status:
            rows = [r for r in rows if r["status"] == status]
        keep = ("ref", "created_at", "updated_at", "business_name", "owner_name", "trade", "district", "state",
                "amount", "score", "band", "status", "missing_docs", "n_flags", "source", "branch_id")
        return {"applications": [{k: r.get(k) for k in keep} for r in rows]}

    @api.get("/v1/officer/applications/{ref}", tags=["officer"])
    def officer_file(ref: str, principal: auth.Principal = Depends(require_principal)) -> dict:
        try:
            effective_branch = principal.enforce_branch(None)
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)
        app_ = store.get(ref, branch_id=effective_branch)
        if not app_:
            raise HTTPException(404, "No application with that reference.")
        for k in ("plan_json", "file_json", "documents_json"):
            app_.pop(k, None)
        with store.connect() as con:
            report = audit.verify_ref(con, app_["ref"])
        app_["history_verified"] = report.ok
        return app_

    @api.patch("/v1/officer/applications/{ref}", tags=["officer"])
    def officer_update(ref: str, upd: StatusUpdate, principal: auth.Principal = Depends(require_principal)) -> dict:
        try:
            principal.require_update_status()
            effective_branch = principal.enforce_branch(None)
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)
        normalized = ref.strip().upper()
        if not store.get(normalized, branch_id=effective_branch):
            raise HTTPException(404, "No application with that reference.")
        try:
            store.update_status(
                normalized,
                upd.status,
                upd.note,
                actor=principal.actor_id,
                branch_id=effective_branch,
            )
        except LookupError as exc:
            raise HTTPException(404, "No application with that reference.") from exc
        updated = store.get(normalized, branch_id=effective_branch)
        if not updated:
            raise HTTPException(404, "No application with that reference.")
        return _public_application(updated)

    @api.get("/v1/officer/audit/verify", tags=["officer"])
    def officer_audit_verify(
        branch_id: Optional[str] = Query(None),
        principal: auth.Principal = Depends(require_principal),
    ) -> dict:
        try:
            principal.require_view_audit()
            effective_branch = principal.enforce_branch(branch_id)
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)
        if effective_branch is not None:
            return store.verify_branch_audit(effective_branch)
        with store.connect() as con:
            return audit.verify(con).as_dict()

    @api.get("/v1/officer/audit/export", tags=["officer"])
    def officer_audit_export(
        branch_id: Optional[str] = Query(None),
        principal: auth.Principal = Depends(require_principal),
    ) -> Response:
        try:
            principal.require_export_audit()
            effective_branch = principal.enforce_branch(branch_id)
        except auth.AuthError as exc:
            _raise_http_auth_error(exc)
        if effective_branch is not None:
            body = store.export_branch_audit(effective_branch)
        else:
            with store.connect() as con:
                body = audit.export(con)
        return Response(content=body, media_type="application/x-ndjson")

    return api


app = create_app()
