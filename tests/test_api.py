"""REST API: same engine, same guarantees (citations, owner approval, officer auth)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from credsbanking import store  # noqa: E402
from credsbanking.api import create_app  # noqa: E402
from credsbanking.statement import read_statement  # noqa: E402

SAMPLE = Path(__file__).resolve().parent.parent / "data" / "sample_statement_sunita.csv"
SUNITA = dict(business_name="Sunita Tailoring Works", owner_name="Sunita", trade="tailor", sector="manufacturing",
              is_new_unit=False, loan_amount=300000, age=34, has_default=False, udyam_registered=False,
              prior_scheme_loan=False, gender="female", social_category="obc", area="urban")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "api.db"))
    monkeypatch.delenv("CREDSBANKING_OFFICER_TOKEN", raising=False)
    return TestClient(create_app())


@pytest.fixture(scope="module")
def txns():
    return [{"date": t.date.isoformat(), "description": t.description, "amount": t.amount,
             "direction": t.direction, "mode": t.mode, "counterparty": t.counterparty}
            for t in read_statement(SAMPLE)]


def test_health_and_schemes(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["schemes"] >= 9
    schemes = client.get("/v1/schemes", params={"lang": "hi"}).json()["schemes"]
    assert all(s["sources"] and s["sources"][0]["url"].startswith("https://") for s in schemes)
    assert any("विश्वकर्मा" in s["name"] for s in schemes)


def test_statuses_endpoint(client):
    expected_keys = [
        "received",
        "under_review",
        "documents_requested",
        "sanctioned",
        "not_sanctioned",
    ]

    # The default language should be English.
    default_response = client.get("/v1/statuses")
    assert default_response.status_code == 200

    english_response = client.get("/v1/statuses", params={"lang": "en"})
    assert english_response.status_code == 200
    assert default_response.json() == english_response.json()

    # Both languages should return localized labels in the expected order.
    for lang in ("en", "hi"):
        response = client.get("/v1/statuses", params={"lang": lang})
        assert response.status_code == 200
        assert response.json() == [
            {"key": key, "label": store.STATUS_LABELS[lang][key]}
            for key in expected_keys
        ]

    # Unsupported languages should be rejected.
    assert client.get("/v1/statuses", params={"lang": "fr"}).status_code == 422


def test_eligibility_cites_every_criterion(client):
    body = client.post("/v1/eligibility", json={"applicant": SUNITA}).json()
    by_id = {r["scheme_id"]: r for r in body["results"]}
    assert by_id["pmmy_kishore"]["status"] == "eligible"
    assert by_id["stand_up_india"]["status"] == "not_fit"
    assert all(c["source_url"] for r in body["results"] for c in r["criteria"])
    assert sum(p["amount"] for p in body["plan"]) == 300000


def test_unknown_facts_mean_needs_info_not_a_guess(client):
    body = client.post("/v1/eligibility", json={"applicant": {"trade": "tailor", "loan_amount": 50000}}).json()
    assert {r["status"] for r in body["results"]} <= {"needs_info", "not_fit"}


def test_rejects_bad_input(client):
    assert client.post("/v1/eligibility", json={"applicant": {"gender": "x"}}).status_code == 422
    assert client.post("/v1/eligibility", json={"applicant": {"religion": "any"}}).status_code == 422


def test_analyze(client, txns):
    body = client.post("/v1/analyze", json={"applicant": SUNITA, "transactions": txns}).json()
    assert body["profile"]["months"] >= 12
    assert 0 <= body["score"]["total"] <= 100
    assert body["score"]["calibrated"] is False


def test_parse_statement_upload(client):
    r = client.post("/v1/statements/parse", files={"file": ("s.csv", SAMPLE.read_bytes(), "text/csv")})
    assert r.status_code == 200
    assert len(r.json()["transactions"]) > 500
    bad = client.post("/v1/statements/parse", files={"file": ("s.csv", b"hello,world\n1,2\n", "text/csv")})
    assert bad.status_code == 422


def test_submit_requires_owner_approval(client, txns):
    r = client.post("/v1/applications", json={"applicant": SUNITA, "transactions": txns, "owner_approved": False})
    assert r.status_code == 403
    r = client.post("/v1/applications", json={"applicant": SUNITA, "transactions": txns})
    assert r.status_code == 422


def test_submit_track_and_officer_flow(client, txns, monkeypatch):
    r = client.post("/v1/applications", json={"applicant": SUNITA, "transactions": txns,
                                              "documents_have": ["aadhaar", "pan"], "owner_approved": True})
    assert r.status_code == 201
    ref = r.json()["ref"]

    tracked = client.get(f"/v1/applications/{ref}").json()
    assert tracked["status"] == "received" and tracked["events"]
    assert "gender" not in str(tracked) and "owner_name" not in tracked
    assert client.get("/v1/applications/CB-0000-00000").status_code == 404

    # Officer endpoints are off until a token is configured.
    assert client.get("/v1/officer/applications").status_code == 503
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKEN", "s3cret")
    assert client.get("/v1/officer/applications").status_code == 401
    assert client.get("/v1/officer/applications", headers={"Authorization": "Bearer nope"}).status_code == 401

    auth = {"Authorization": "Bearer s3cret"}
    queue = client.get("/v1/officer/applications", headers=auth).json()["applications"]
    assert [a["ref"] for a in queue] == [ref]
    file_ = client.get(f"/v1/officer/applications/{ref}", headers=auth).json()
    assert '"gender"' not in file_["draft_md"] and file_["file"]["owner_approved"] is True
    assert file_["history_verified"] is True and all(e["hash"] for e in file_["events"])

    upd = client.patch(f"/v1/officer/applications/{ref}", headers=auth,
                       json={"status": "documents_requested", "note": "Please share your Udyam certificate."})
    assert upd.status_code == 200
    seen = client.get(f"/v1/applications/{ref}").json()
    assert seen["status"] == "documents_requested"
    assert seen["officer_note"].startswith("Please share")
    assert client.patch(f"/v1/officer/applications/{ref}", headers=auth, json={"status": "paid"}).status_code == 422


def test_submit_idempotency_replay_and_conflict(client, txns):
    payload = {"applicant": SUNITA, "transactions": txns, "documents_have": ["aadhaar"], "owner_approved": True}
    headers = {"Idempotency-Key": "req-replay-001"}

    first = client.post("/v1/applications", json=payload, headers=headers)
    assert first.status_code == 201

    replay = client.post("/v1/applications", json=payload, headers=headers)
    assert replay.status_code == 201
    assert replay.json() == first.json()
    assert store.count() == 1

    # Different body under the same key -> 422 with a clear message.
    other = {**payload, "applicant": {**SUNITA, "loan_amount": 250000}}
    conflict = client.post("/v1/applications", json=other, headers=headers)
    assert conflict.status_code == 422
    assert "Idempotency-Key" in conflict.json()["detail"]
    assert store.count() == 1


def test_submit_idempotency_scoped_per_caller(client, txns):
    payload = {"applicant": SUNITA, "transactions": txns, "owner_approved": True}
    r1 = client.post("/v1/applications", json=payload,
                     headers={"Idempotency-Key": "shared-key", "Authorization": "Bearer channel-a"})
    r2 = client.post("/v1/applications", json=payload,
                     headers={"Idempotency-Key": "shared-key", "Authorization": "Bearer channel-b"})
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()["ref"] != r2.json()["ref"]
    assert store.count() == 2


def test_submit_idempotency_expiry(client, txns):
    payload = {"applicant": SUNITA, "transactions": txns, "owner_approved": True}
    headers = {"Idempotency-Key": "expiring-key"}

    first = client.post("/v1/applications", json=payload, headers=headers)
    assert first.status_code == 201

    past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat(timespec="seconds")
    with store.connect() as con:
        con.execute("UPDATE idempotency SET expires_at=?", (past,))

    after_expiry = client.post("/v1/applications", json=payload, headers=headers)
    assert after_expiry.status_code == 201
    assert after_expiry.json()["ref"] != first.json()["ref"]
    assert store.count() == 2


def test_submit_idempotency_validation_and_unapproved_replay(client, txns):
    payload = {"applicant": SUNITA, "transactions": txns, "owner_approved": True}
    assert client.post("/v1/applications", json=payload, headers={"Idempotency-Key": "x" * 256}).status_code == 422
    assert client.post("/v1/applications", json=payload, headers={"Idempotency-Key": "   "}).status_code == 422

    unapproved = {**payload, "owner_approved": False}
    headers = {"Idempotency-Key": "unapproved-key"}
    r1 = client.post("/v1/applications", json=unapproved, headers=headers)
    r2 = client.post("/v1/applications", json=unapproved, headers=headers)
    assert r1.status_code == 403 and r2.status_code == 403
    assert r1.json() == r2.json()
    assert store.count() == 0

    changed = client.post("/v1/applications", json=payload, headers=headers)
    assert changed.status_code == 422


def test_submit_idempotency_concurrent(client, txns):
    payload = {"applicant": SUNITA, "transactions": txns, "owner_approved": True}
    headers = {"Idempotency-Key": "concurrent-key"}

    def _send(_):
        return client.post("/v1/applications", json=payload, headers=headers)

    with ThreadPoolExecutor(max_workers=4) as pool:
        responses = list(pool.map(_send, range(4)))

    assert all(r.status_code == 201 for r in responses)
    assert len({r.json()["ref"] for r in responses}) == 1
    assert store.count() == 1


def test_openapi_documents_idempotency_header(client):
    schema = client.get("/openapi.json").json()
    params = schema["paths"]["/v1/applications"]["post"]["parameters"]
    hdr = next(p for p in params if p["in"] == "header" and p["name"] == "Idempotency-Key")
    assert hdr["required"] is False
    header_schema = hdr["schema"]
    str_schema = next(
        (s for s in header_schema.get("anyOf", []) if s.get("type") == "string"),
        header_schema,
    )
    assert str_schema["maxLength"] == 255
    assert header_schema.get("examples") or hdr.get("example") or hdr.get("examples")
