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

Officer endpoints are off unless ``CREDSBANKING_OFFICER_TOKEN`` is set; callers then send
``Authorization: Bearer <token>``.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import asdict
from datetime import date as Date
from typing import Literal, Optional

from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import __version__, audit, i18n, store
from .case import analyze, build_package, submission_kwargs
from .documents import read_statement_file
from .models import Applicant, Transaction
from .profile import build_profile
from .schemes import load_rules, localized, match_schemes, suggest_plan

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


class StatusUpdate(BaseModel):
    status: Literal["received", "under_review", "documents_requested", "sanctioned", "not_sanctioned"]
    note: str = Field("", max_length=2000)


# ---------------------------------------------------------------- helpers

def _txns(items: list[TransactionIn]) -> list[Transaction]:
    return sorted((t.to_transaction() for t in items), key=lambda t: t.date)


def _request_hash(req: BaseModel) -> str:
    canonical = json.dumps(req.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _caller_id(request: Request, authorization: Optional[str]) -> str:
    """Scope idempotency keys per API caller without storing raw credentials."""
    if authorization and authorization.strip():
        identity = f"auth:{authorization.strip()}"
    else:
        host = request.client.host if request.client and request.client.host else "anonymous"
        identity = f"ip:{host}"
    return hashlib.sha256(identity.encode("utf-8")).hexdigest()[:32]


def _public_application(app: dict) -> dict:
    """What an owner's channel may see when tracking a file."""
    keep = ("ref", "created_at", "updated_at", "business_name", "amount", "score", "band", "status", "officer_note")
    out = {k: app.get(k) for k in keep}
    out["plan"] = app.get("plan", [])
    out["documents"] = app.get("documents", [])
    out["events"] = [{k: e[k] for k in ("at", "status", "note")} for e in app.get("events", [])]
    return out


def require_officer(authorization: Optional[str] = Header(None)) -> str:
    token = os.environ.get("CREDSBANKING_OFFICER_TOKEN", "")
    if not token:
        raise HTTPException(503, "Officer API is disabled. Set CREDSBANKING_OFFICER_TOKEN to enable it.")
    scheme, _, given = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(given.strip(), token):
        raise HTTPException(401, "Missing or wrong officer token.", headers={"WWW-Authenticate": "Bearer"})
    return "officer"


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
                "schemes": len(rules["schemes"])}

    @api.get("/v1/statuses", tags=["meta"])
    def statuses(lang: Literal["en", "hi"] = Query("en")) -> list[dict[str, str]]:
        """Return application status keys with their English or Hindi labels."""
        labels = store.STATUS_LABELS[lang]
        return [
            {"key": status, "label": labels[status]}
            for status in store.STATUSES
        ]

    @api.get("/v1/schemes", tags=["schemes"])
    def schemes(lang: Lang = Query("en")) -> dict:
        rules = load_rules()
        def pick(s: dict, k: str) -> str:
            return localized(s, k, lang)
        items = [{"id": s["id"], "scheme": s["scheme"], "name": pick(s, "name"), "kind": s["kind"],
                  "summary": pick(s, "summary"), "benefit": pick(s, "benefit"),
                  "max_amount": s.get("max_amount"), "indicative_rate": s.get("indicative_rate"),
                  "tenure_months": s.get("tenure_months"), "sources": s.get("sources", [])}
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
    def submit_application(
        req: SubmitRequest,
        request: Request,
        idempotency_key: Optional[str] = Header(
            None,
            alias="Idempotency-Key",
            min_length=1,
            max_length=255,
            description=(
                "Optional key (1–255 characters) to make retries safe. Repeating the same key "
                "with the same body within 24 hours returns the original response without creating "
                "a duplicate application. Reusing a key with a different body returns 422. "
                "Keys are scoped per API caller."
            ),
            examples=["550e8400-e29b-41d4-a716-446655440000"],
        ),
        authorization: Optional[str] = Header(None, include_in_schema=False),
    ):
        """Send an owner-approved file to the bank queue. Refused unless ``owner_approved`` is true."""
        key: Optional[str] = None
        caller: Optional[str] = None
        req_hash: Optional[str] = None
        if idempotency_key is not None:
            key = idempotency_key.strip()
            if not key:
                raise HTTPException(422, "Idempotency-Key must not be blank.")
            caller = _caller_id(request, authorization)
            req_hash = _request_hash(req)
            try:
                cached = store.get_idempotency(caller, key, req_hash)
            except store.IdempotencyConflict as exc:
                raise HTTPException(422, str(exc)) from exc
            if cached is not None:
                return JSONResponse(status_code=cached[0], content=cached[1])

        if req.owner_approved is not True:
            detail = "The owner must approve the application before it is sent."
            if key is not None and caller is not None and req_hash is not None:
                try:
                    code, body = store.save_idempotency(caller, key, req_hash, 403, {"detail": detail})
                except store.IdempotencyConflict as exc:
                    raise HTTPException(422, str(exc)) from exc
                return JSONResponse(status_code=code, content=body)
            raise HTTPException(403, detail)

        pkg = build_package(req.applicant.to_applicant(), _txns(req.transactions), set(req.documents_have))
        kwargs = {**submission_kwargs(pkg), "source": "api"}

        def _response_body(ref: str) -> dict:
            return {"ref": ref, "status": "received", "score": pkg.analysis.score.total,
                    "checklist": pkg.checklist}

        if key is not None and caller is not None and req_hash is not None:
            try:
                code, body = store.submit_idempotent(
                    caller=caller, key=key, request_hash=req_hash,
                    submit_kwargs=kwargs, response_builder=_response_body, status_code=201,
                )
            except store.IdempotencyConflict as exc:
                raise HTTPException(422, str(exc)) from exc
            return JSONResponse(status_code=code, content=body)

        ref = store.submit(**kwargs)
        return _response_body(ref)

    @api.get("/v1/applications/{ref}", tags=["applications"])
    def track_application(ref: str) -> dict:
        """Owner-side tracking: status, officer note and timeline. The reference acts as the key."""
        app_ = store.get(ref)
        if not app_:
            raise HTTPException(404, "No application with that reference.")
        return _public_application(app_)

    @api.get("/v1/officer/applications", tags=["officer"])
    def officer_queue(status: Optional[str] = None, _: str = Depends(require_officer)) -> dict:
        rows = store.list_all()
        if status:
            rows = [r for r in rows if r["status"] == status]
        keep = ("ref", "created_at", "updated_at", "business_name", "owner_name", "trade", "district", "state",
                "amount", "score", "band", "status", "missing_docs", "n_flags", "source")
        return {"applications": [{k: r.get(k) for k in keep} for r in rows]}

    @api.get("/v1/officer/applications/{ref}", tags=["officer"])
    def officer_file(ref: str, _: str = Depends(require_officer)) -> dict:
        app_ = store.get(ref)
        if not app_:
            raise HTTPException(404, "No application with that reference.")
        for k in ("plan_json", "file_json", "documents_json"):
            app_.pop(k, None)
        with store.connect() as con:
            report = audit.verify_ref(con, app_["ref"])
        app_["history_verified"] = report.ok
        return app_

    @api.patch("/v1/officer/applications/{ref}", tags=["officer"])
    def officer_update(ref: str, upd: StatusUpdate, _: str = Depends(require_officer)) -> dict:
        if not store.get(ref):
            raise HTTPException(404, "No application with that reference.")
        store.update_status(ref.strip().upper(), upd.status, upd.note, actor="officer-api")
        return _public_application(store.get(ref))

    return api


app = create_app()
