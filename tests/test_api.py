"""REST API: same engine, same guarantees (citations, owner approval, officer auth)."""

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
    monkeypatch.delenv("CREDSBANKING_OFFICER_TOKENS", raising=False)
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
                                              "documents_have": ["aadhaar", "pan"], "owner_approved": True,
                                              "lender_id": "demo-bhilwara"})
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


def test_lender_selection_and_officer_isolation(client, txns, monkeypatch):
    data = {"applicant": SUNITA, "transactions": txns, "owner_approved": True}
    eligible = client.post("/v1/analyze", json=data).json()["eligible_lenders"]
    assert {l["id"] for l in eligible} == {"demo-bhilwara", "demo-ajmer"}
    for invalid in (None, "unknown", "demo-jaipur"):
        assert client.post("/v1/applications", json={**data, "lender_id": invalid}).status_code == 422
    assert store.count() == 0
    ref_a = client.post("/v1/applications", json={**data, "lender_id": "demo-ajmer"}).json()["ref"]
    ref_b = client.post("/v1/applications", json={**data, "lender_id": "demo-bhilwara"}).json()["ref"]
    assert store.get(ref_a)["file"]["lender"]["id"] == "demo-ajmer"
    assert "Ajmer" in store.get(ref_a)["draft_md"]
    assert "Ajmer" in store.get(ref_a)["events"][0]["note"]
    assert client.get(f"/v1/applications/{ref_a}").json()["lender_id"] == "demo-ajmer"

    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKENS", '{"demo-ajmer":"token-a","demo-bhilwara":"token-b"}')
    for token, own, foreign in (("token-a", ref_a, ref_b), ("token-b", ref_b, ref_a)):
        auth = {"Authorization": f"Bearer {token}"}
        queue = client.get("/v1/officer/applications", headers=auth).json()["applications"]
        assert [r["ref"] for r in queue] == [own]
        assert client.get(f"/v1/officer/applications/{own}", headers=auth).status_code == 200
        assert client.get(f"/v1/officer/applications/{foreign}", headers=auth).status_code == 404
        assert client.patch(f"/v1/officer/applications/{foreign}", headers=auth,
                            json={"status": "sanctioned"}).status_code == 404
        assert store.get(foreign)["status"] == "received"

    assert client.patch(f"/v1/officer/applications/{ref_a}", headers={"Authorization": "Bearer token-a"},
                        json={"status": "under_review"}).status_code == 200
    assert store.get(ref_a)["status"] == "under_review"
    assert store.get(ref_b)["status"] == "received"
    monkeypatch.delenv("CREDSBANKING_OFFICER_TOKENS")
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKEN", "old-token")
    legacy = {"Authorization": "Bearer old-token"}
    assert client.get(f"/v1/officer/applications/{ref_a}", headers=legacy).status_code == 404
    assert client.get(f"/v1/officer/applications/{ref_b}", headers=legacy).status_code == 200


@pytest.mark.parametrize("config, expected", [
    ("not-json", 503), ('{"invalid":"token"}', 503),
    ('{"demo-ajmer":"token","demo-bhilwara":"token"}', 401),
])
def test_branch_credentials_fail_closed(client, monkeypatch, config, expected):
    monkeypatch.setenv("CREDSBANKING_OFFICER_TOKENS", config)
    assert client.get("/v1/officer/applications",
                      headers={"Authorization": "Bearer token"}).status_code == expected
