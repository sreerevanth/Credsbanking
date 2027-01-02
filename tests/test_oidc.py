"""Comprehensive tests for optional OIDC authentication, RBAC, branch isolation, and audit attribution.

Uses an in-process fake OpenID Connect provider with real RSA/EC signing keys, discovery metadata,
JWKS key rotation, and an authorization-code + PKCE S256 token endpoint. All accounts and data are synthetic.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import socket
import threading
import time
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("jwt")

import jwt  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import ec, rsa  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from jwt.algorithms import ECAlgorithm, RSAAlgorithm  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from credsbanking import audit, demo_seed, store  # noqa: E402
from credsbanking.api import create_app  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _rsa_keypair():
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return priv, json.loads(RSAAlgorithm.to_jwk(priv.public_key()))


def _ec_keypair():
    priv = ec.generate_private_key(ec.SECP256R1())
    return priv, json.loads(ECAlgorithm.to_jwk(priv.public_key()))


class FakeOIDCProvider:
    """In-process fake OIDC provider supporting discovery, JWKS rotation, and PKCE token exchange."""

    def __init__(self) -> None:
        self.rsa_priv_1, jwk_1 = _rsa_keypair()
        jwk_1.update({"kid": "key-1", "use": "sig", "alg": "RS256"})
        self.rsa_priv_2, jwk_2 = _rsa_keypair()
        jwk_2.update({"kid": "key-2", "use": "sig", "alg": "RS256"})
        self.ec_priv, ec_jwk = _ec_keypair()
        ec_jwk.update({"kid": "ec-1", "use": "sig", "alg": "ES256"})

        self._jwks: list[dict[str, Any]] = [jwk_1]
        self._jwk_1 = jwk_1
        self._jwk_2 = jwk_2
        self._ec_jwk = ec_jwk

        self.active_kid = "key-1"
        self.active_priv: Any = self.rsa_priv_1
        self.jwks_hits = 0
        self.discovery_hits = 0
        self.fail_discovery = False
        self.fail_jwks = False
        self.fail_token = False
        self.auth_codes: dict[str, dict[str, Any]] = {}

        # Bind to an ephemeral localhost port.
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        self.issuer = f"http://127.0.0.1:{port}"
        provider = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

            def _send_json(self, code: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path == "/.well-known/openid-configuration":
                    provider.discovery_hits += 1
                    if provider.fail_discovery:
                        self._send_json(503, {"error": "temporarily_unavailable"})
                        return
                    self._send_json(
                        200,
                        {
                            "issuer": provider.issuer,
                            "authorization_endpoint": f"{provider.issuer}/auth",
                            "token_endpoint": f"{provider.issuer}/token",
                            "jwks_uri": f"{provider.issuer}/jwks",
                            "end_session_endpoint": f"{provider.issuer}/logout",
                        },
                    )
                    return
                if path == "/jwks":
                    provider.jwks_hits += 1
                    if provider.fail_jwks:
                        self._send_json(500, {"error": "server_error"})
                        return
                    self._send_json(200, {"keys": list(provider._jwks)})
                    return
                self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:  # noqa: N802
                path = urlparse(self.path).path
                if path != "/token":
                    self._send_json(404, {"error": "not_found"})
                    return
                if provider.fail_token:
                    self._send_json(503, {"error": "temporarily_unavailable"})
                    return
                length = int(self.headers.get("Content-Length", "0"))
                form = parse_qs(self.rfile.read(length).decode("utf-8"))
                code = (form.get("code") or [""])[0]
                verifier = (form.get("code_verifier") or [""])[0]
                entry = provider.auth_codes.pop(code, None)
                if not entry:
                    self._send_json(400, {"error": "invalid_grant"})
                    return
                expected_challenge = _b64url(hashlib.sha256(verifier.encode("ascii")).digest())
                if expected_challenge != entry["code_challenge"]:
                    self._send_json(400, {"error": "invalid_grant", "error_description": "pkce mismatch"})
                    return
                self._send_json(
                    200,
                    {
                        "token_type": "Bearer",
                        "access_token": entry["access_token"],
                        "id_token": entry["id_token"],
                        "expires_in": 300,
                    },
                )

        self.server = HTTPServer(("127.0.0.1", port), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()

    def rotate_to_second_key(self) -> None:
        self._jwks = [self._jwk_2]
        self.active_kid = "key-2"
        self.active_priv = self.rsa_priv_2

    def enable_ec_key(self) -> None:
        if self._ec_jwk not in self._jwks:
            self._jwks.append(self._ec_jwk)

    def sign(
        self,
        *,
        sub: str = "sub-officer-bhilwara",
        role: Optional[str] = "officer",
        roles: Optional[list[str]] = None,
        branch_id: Optional[str] = "bhilwara",
        aud: str = "credsbanking-api",
        iss: Optional[str] = None,
        exp_offset: int = 300,
        iat_offset: int = 0,
        alg: str = "RS256",
        kid: Optional[str] = None,
        key: Any = None,
        nonce: Optional[str] = None,
        email: Optional[str] = None,
        preferred_username: str = "Synthetic User",
        include_exp: bool = True,
        include_sub: bool = True,
        azp: Optional[str] = None,
    ) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": self.issuer if iss is None else iss,
            "aud": aud,
            "iat": now + iat_offset,
            "preferred_username": preferred_username,
        }
        if include_sub:
            claims["sub"] = sub
        if include_exp:
            claims["exp"] = now + exp_offset
        if roles is not None:
            claims["realm_access"] = {"roles": roles}
        elif role is not None:
            claims["realm_access"] = {"roles": ["default-roles-credsbanking", role]}
        if branch_id is not None:
            claims["branch_id"] = branch_id
        if nonce is not None:
            claims["nonce"] = nonce
        if email is not None:
            claims["email"] = email
        if azp is not None:
            claims["azp"] = azp

        if alg == "none":
            header = _b64url(json.dumps({"alg": "none", "typ": "JWT"}).encode("utf-8"))
            payload = _b64url(json.dumps(claims).encode("utf-8"))
            return f"{header}.{payload}."

        if alg.startswith("HS"):
            return jwt.encode(claims, key or "symmetric-secret-for-test-only-32bytes!", algorithm=alg)

        signing_key = key or self.active_priv
        headers = {"kid": kid or self.active_kid}
        return jwt.encode(claims, signing_key, algorithm=alg, headers=headers)

    def register_code(
        self,
        *,
        code: str,
        code_challenge: str,
        id_token: str,
        access_token: str = "opaque-test-access-token",
    ) -> None:
        self.auth_codes[code] = {
            "code_challenge": code_challenge,
            "id_token": id_token,
            "access_token": access_token,
        }


@pytest.fixture
def idp():
    provider = FakeOIDCProvider()
    yield provider
    provider.close()


def _configure_oidc(monkeypatch, idp: FakeOIDCProvider, **overrides: str) -> None:
    env = {
        "CREDSBANKING_AUTH_MODE": "oidc",
        "CREDSBANKING_OIDC_ISSUER": idp.issuer,
        "CREDSBANKING_OIDC_CLIENT_ID": "credsbanking-ui",
        "CREDSBANKING_OIDC_AUDIENCE": "credsbanking-api",
        "CREDSBANKING_OIDC_REDIRECT_URI": "http://localhost:8501/bank",
        "CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP": "true",
        "CREDSBANKING_OIDC_JWKS_CACHE_SECONDS": "300",
        "CREDSBANKING_OIDC_JWKS_MIN_REFRESH_SECONDS": "0",
    }
    env.update(overrides)
    for k in (
        "CREDSBANKING_OFFICER_TOKEN",
        "CREDSBANKING_OFFICER_PIN",
        "CREDSBANKING_OIDC_CLIENT_SECRET",
        "CREDSBANKING_OIDC_ROLE_CLAIM",
        "CREDSBANKING_OIDC_BRANCH_CLAIM",
        "CREDSBANKING_OIDC_ALGORITHMS",
        "CREDSBANKING_OIDC_JWKS_URL",
    ):
        monkeypatch.delenv(k, raising=False)
    for k, v in env.items():
        if v == "":
            monkeypatch.delenv(k, raising=False)
        else:
            monkeypatch.setenv(k, v)
    from credsbanking import oidc

    oidc.clear_client_cache()


def _seed_branches(db_path: Path) -> tuple[str, str]:
    """Create two synthetic applications in separate branches."""
    ref_b = store.submit(
        business_name="Bhilwara Weavers",
        owner_name="Asha",
        trade="tailor",
        district="Bhilwara",
        state="Rajasthan",
        amount=250000,
        score=76,
        band="good",
        plan=[],
        file_json='{"owner_approved": true}',
        draft_md="Synthetic Bhilwara file",
        documents=[],
        branch_id="bhilwara",
        path=db_path,
    )
    ref_j = store.submit(
        business_name="Jaipur Pottery",
        owner_name="Ravi",
        trade="potter",
        district="Jaipur",
        state="Rajasthan",
        amount=180000,
        score=70,
        band="good",
        plan=[],
        file_json='{"owner_approved": true}',
        draft_md="Synthetic Jaipur file",
        documents=[],
        branch_id="jaipur",
        path=db_path,
    )
    return ref_b, ref_j


def _auth_header(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def env(tmp_path, monkeypatch, idp):
    db_path = tmp_path / "oidc.db"
    monkeypatch.setenv("CREDSBANKING_DB", str(db_path))
    ref_b, ref_j = _seed_branches(db_path)
    _configure_oidc(monkeypatch, idp)
    return TestClient(create_app()), db_path, ref_b, ref_j, idp


def test_valid_officer_authentication_and_branch_isolation(env):
    client, db_path, ref_b, ref_j, idp = env
    tok_b = idp.sign(sub="sub-off-1", role="officer", branch_id="bhilwara", email="off1@example.invalid")
    me = client.get("/v1/officer/me", headers=_auth_header(tok_b))
    assert me.status_code == 200
    body = me.json()
    assert body["subject"] == "sub-off-1"
    assert body["role"] == "officer"
    assert body["branch_id"] == "bhilwara"
    assert body["auth_mode"] == "oidc"
    assert body["can_update_status"] is True
    assert body["can_view_audit"] is False
    assert tok_b not in me.text

    # Own branch visible; foreign branch excluded from list and returns 404 on detail/patch.
    q = client.get("/v1/officer/applications", headers=_auth_header(tok_b))
    assert q.status_code == 200
    assert [a["ref"] for a in q.json()["applications"]] == [ref_b]
    assert client.get(f"/v1/officer/applications/{ref_b}", headers=_auth_header(tok_b)).status_code == 200
    assert client.get(f"/v1/officer/applications/{ref_j}", headers=_auth_header(tok_b)).status_code == 404
    assert (
        client.patch(
            f"/v1/officer/applications/{ref_j}",
            headers=_auth_header(tok_b),
            json={"status": "under_review", "note": "cross branch"},
        ).status_code
        == 404
    )
    # Explicit query parameter trying to switch branch is rejected with 403.
    assert client.get("/v1/officer/applications?branch_id=jaipur", headers=_auth_header(tok_b)).status_code == 403
    # Officer cannot read or export audit logs.
    assert client.get("/v1/officer/audit/verify", headers=_auth_header(tok_b)).status_code == 403
    assert client.get("/v1/officer/audit/export", headers=_auth_header(tok_b)).status_code == 403


def test_branch_admin_permissions(env):
    client, db_path, ref_b, ref_j, idp = env
    tok = idp.sign(sub="sub-admin-1", role="branch_admin", branch_id="bhilwara")
    assert client.get("/v1/officer/me", headers=_auth_header(tok)).json()["can_export_audit"] is True
    assert [a["ref"] for a in client.get("/v1/officer/applications", headers=_auth_header(tok)).json()["applications"]] == [ref_b]
    assert client.get(f"/v1/officer/applications/{ref_j}", headers=_auth_header(tok)).status_code == 404
    upd = client.patch(
        f"/v1/officer/applications/{ref_b}",
        headers=_auth_header(tok),
        json={"status": "under_review", "note": "Reviewed by branch admin."},
    )
    assert upd.status_code == 200
    assert client.patch(
        f"/v1/officer/applications/{ref_j}",
        headers=_auth_header(tok),
        json={"status": "under_review", "note": "nope"},
    ).status_code == 404
    ver = client.get("/v1/officer/audit/verify", headers=_auth_header(tok))
    assert ver.status_code == 200 and ver.json()["ok"] is True and ver.json()["branch_id"] == "bhilwara"
    exp = client.get("/v1/officer/audit/export", headers=_auth_header(tok))
    assert exp.status_code == 200
    assert ref_b in exp.text and ref_j not in exp.text


def test_auditor_is_read_only_and_branch_scoped(env):
    client, db_path, ref_b, ref_j, idp = env
    tok = idp.sign(sub="sub-aud-1", role="auditor", branch_id="bhilwara")
    assert [a["ref"] for a in client.get("/v1/officer/applications", headers=_auth_header(tok)).json()["applications"]] == [ref_b]
    assert client.get(f"/v1/officer/applications/{ref_b}", headers=_auth_header(tok)).status_code == 200
    assert client.get(f"/v1/officer/applications/{ref_j}", headers=_auth_header(tok)).status_code == 404
    assert client.get("/v1/officer/audit/verify", headers=_auth_header(tok)).status_code == 200
    exp = client.get("/v1/officer/audit/export", headers=_auth_header(tok))
    assert exp.status_code == 200 and ref_b in exp.text and ref_j not in exp.text
    # Direct API attempt to bypass read-only UI restriction MUST fail with 403.
    denied = client.patch(
        f"/v1/officer/applications/{ref_b}",
        headers=_auth_header(tok),
        json={"status": "sanctioned", "note": "unauthorized"},
    )
    assert denied.status_code == 403
    assert store.get(ref_b, path=db_path)["status"] == "received"


def test_invalid_signature_expired_issuer_audience_and_missing_claims(env):
    client, _, _, _, idp = env
    rogue_priv, _ = _rsa_keypair()
    bad_sig = idp.sign(key=rogue_priv)
    expired = idp.sign(exp_offset=-120, iat_offset=-600)
    wrong_iss = idp.sign(iss="https://evil.example.invalid/realms/fake")
    wrong_aud = idp.sign(aud="some-other-api")
    no_exp = idp.sign(include_exp=False)
    no_sub = idp.sign(include_sub=False)

    for label, tok in [
        ("bad_sig", bad_sig),
        ("expired", expired),
        ("wrong_iss", wrong_iss),
        ("wrong_aud", wrong_aud),
        ("no_exp", no_exp),
        ("no_sub", no_sub),
    ]:
        r = client.get("/v1/officer/applications", headers=_auth_header(tok))
        assert r.status_code == 401, f"{label} should return 401, got {r.status_code}"


def test_unsupported_algorithms_rejected(env, monkeypatch):
    client, _, _, _, idp = env
    none_tok = idp.sign(alg="none")
    hs256_tok = idp.sign(alg="HS256")
    assert client.get("/v1/officer/applications", headers=_auth_header(none_tok)).status_code == 401
    assert client.get("/v1/officer/applications", headers=_auth_header(hs256_tok)).status_code == 401

    # Even if an operator tries to configure HS256 or none, config validation fails closed.
    _configure_oidc(monkeypatch, idp, CREDSBANKING_OIDC_ALGORITHMS="HS256")
    assert client.get("/v1/officer/applications", headers=_auth_header(hs256_tok)).status_code == 503

    # Restricting to RS256 rejects valid ES256 even when EC key is published in JWKS.
    idp.enable_ec_key()
    _configure_oidc(monkeypatch, idp, CREDSBANKING_OIDC_ALGORITHMS="RS256")
    es_tok = idp.sign(alg="ES256", kid="ec-1", key=idp.ec_priv)
    assert client.get("/v1/officer/applications", headers=_auth_header(es_tok)).status_code == 401


def test_missing_unknown_ambiguous_roles_and_branch_denied(env):
    client, _, _, _, idp = env
    for label, tok in [
        ("no_role", idp.sign(role=None, roles=[])),
        ("default_only", idp.sign(roles=["default-roles-credsbanking", "offline_access"])),
        ("unknown_role", idp.sign(roles=["superuser"])),
        ("ambiguous_roles", idp.sign(roles=["officer", "branch_admin"])),
        ("missing_branch", idp.sign(role="officer", branch_id=None)),
        ("empty_branch", idp.sign(role="officer", branch_id="")),
        ("bad_branch_chars", idp.sign(role="officer", branch_id="../jaipur")),
    ]:
        r = client.get("/v1/officer/applications", headers=_auth_header(tok))
        assert r.status_code == 403, f"{label} should return 403, got {r.status_code}: {r.text}"


def test_spoofed_identity_rejected_and_audit_attributed_without_pii_or_tokens(env, caplog):
    client, db_path, ref_b, _, idp = env
    caplog.set_level(logging.DEBUG)
    tok = idp.sign(
        sub="opaque-sub-42",
        role="officer",
        branch_id="bhilwara",
        email="secret-officer@example.invalid",
        preferred_username="Officer Display Name",
    )
    # Extra spoofed fields in PATCH body MUST be rejected.
    spoof = client.patch(
        f"/v1/officer/applications/{ref_b}",
        headers=_auth_header(tok),
        json={"status": "under_review", "note": "check", "actor": "other-officer", "branch_id": "jaipur"},
    )
    assert spoof.status_code == 422

    # Valid update records stable verified actor and no PII/token.
    upd = client.patch(
        f"/v1/officer/applications/{ref_b}?actor=evil&officer_id=evil",
        headers=_auth_header(tok),
        json={"status": "under_review", "note": "Verified cash flow."},
    )
    assert upd.status_code == 200
    app_data = store.get(ref_b, path=db_path)
    last_event = app_data["events"][-1]
    assert last_event["actor"] == "oidc:opaque-sub-42 (officer@bhilwara)"
    assert "secret-officer@example.invalid" not in json.dumps(app_data["events"])
    assert "Officer Display Name" not in json.dumps(app_data["events"])
    assert tok not in json.dumps(app_data["events"])
    assert tok not in caplog.text
    with store.connect(db_path) as con:
        assert audit.verify(con).ok


def test_key_rotation_refreshes_jwks(env):
    client, _, ref_b, _, idp = env
    tok1 = idp.sign(sub="sub-1", role="officer", branch_id="bhilwara")
    assert client.get("/v1/officer/applications", headers=_auth_header(tok1)).status_code == 200
    hits_before = idp.jwks_hits

    idp.rotate_to_second_key()
    tok2 = idp.sign(sub="sub-1", role="officer", branch_id="bhilwara")
    res = client.get("/v1/officer/applications", headers=_auth_header(tok2))
    assert res.status_code == 200
    assert idp.jwks_hits == hits_before + 1
    assert [a["ref"] for a in res.json()["applications"]] == [ref_b]
    # Old removed key is no longer accepted.
    assert client.get("/v1/officer/applications", headers=_auth_header(tok1)).status_code == 401


def test_idp_unavailable_fails_closed(tmp_path, monkeypatch, idp):
    monkeypatch.setenv("CREDSBANKING_DB", str(tmp_path / "fail.db"))
    _configure_oidc(monkeypatch, idp)
    idp.fail_discovery = True
    client = TestClient(create_app())
    tok = idp.sign(sub="sub-1", role="officer", branch_id="bhilwara")
    assert client.get("/v1/officer/applications", headers=_auth_header(tok)).status_code == 503

    idp.fail_discovery = False
    idp.fail_jwks = True
    from credsbanking import oidc

    oidc.clear_client_cache()
    assert client.get("/v1/officer/applications", headers=_auth_header(tok)).status_code == 503


def test_no_authentication_downgrade_and_fail_closed_config(tmp_path, monkeypatch, idp):
    db_path = tmp_path / "downgrade.db"
    monkeypatch.setenv("CREDSBANKING_DB", str(db_path))
    _seed_branches(db_path)
    # Even if CREDSBANKING_OFFICER_TOKEN is also set, OIDC takes precedence and NEVER accepts the demo token.
    _configure_oidc(monkeypatch, idp, CREDSBANKING_OFFICER_TOKEN="demo-static-token")
    client = TestClient(create_app())
    assert client.get("/v1/officer/applications", headers=_auth_header("demo-static-token")).status_code == 401
    assert client.get("/v1/officer/applications", headers=_auth_header("bad.jwt.token")).status_code == 401

    # Explicit demo mode mixed with OIDC env vars fails closed.
    _configure_oidc(monkeypatch, idp, CREDSBANKING_AUTH_MODE="demo")
    assert client.get("/v1/officer/applications", headers=_auth_header("demo-static-token")).status_code == 503

    # Partial OIDC config fails closed (never falls back to demo).
    _configure_oidc(monkeypatch, idp, CREDSBANKING_OIDC_CLIENT_ID="", CREDSBANKING_OFFICER_TOKEN="demo-static-token")
    assert client.get("/v1/officer/applications", headers=_auth_header("demo-static-token")).status_code == 503

    # Unknown auth mode fails closed.
    _configure_oidc(monkeypatch, idp, CREDSBANKING_AUTH_MODE="bogus")
    assert client.get("/v1/officer/applications").status_code == 503


def test_oidc_authorization_code_pkce_state_and_nonce(monkeypatch, idp):
    _configure_oidc(monkeypatch, idp)
    from credsbanking import auth, oidc

    client = oidc.get_oidc_client("ui")
    auth_url, state = client.begin_login()
    params = parse_qs(urlparse(auth_url).query)
    assert params["response_type"] == ["code"]
    assert params["code_challenge_method"] == ["S256"]
    assert params["state"] == [state]
    nonce = params["nonce"][0]

    # Wrong state fails closed.
    with pytest.raises(auth.AuthenticationError):
        client.complete_login("any-code", "wrong-state")

    # Valid PKCE + state + nonce succeeds once and rejects replay.
    id_tok = idp.sign(sub="sub-ui-1", role="branch_admin", branch_id="bhilwara", aud="credsbanking-ui", nonce=nonce)
    idp.register_code(code="good-code", code_challenge=params["code_challenge"][0], id_token=id_tok)
    principal = client.complete_login("good-code", state)
    assert principal.subject == "sub-ui-1" and principal.role == "branch_admin" and principal.branch_id == "bhilwara"

    with pytest.raises(auth.AuthenticationError):
        client.complete_login("good-code", state)

    # Nonce mismatch fails closed.
    auth_url_2, state_2 = client.begin_login()
    params_2 = parse_qs(urlparse(auth_url_2).query)
    bad_nonce_tok = idp.sign(sub="sub-ui-2", role="officer", branch_id="bhilwara", aud="credsbanking-ui", nonce="wrong")
    idp.register_code(code="bad-nonce", code_challenge=params_2["code_challenge"][0], id_token=bad_nonce_tok)
    with pytest.raises(auth.AuthenticationError):
        client.complete_login("bad-nonce", state_2)


def test_streamlit_oidc_signin_auditor_readonly_and_admin_audit(tmp_path, monkeypatch, idp):
    db_path = tmp_path / "ui_oidc.db"
    monkeypatch.setenv("CREDSBANKING_DB", str(db_path))
    monkeypatch.chdir(ROOT)
    ref_b, ref_j = _seed_branches(db_path)
    _configure_oidc(monkeypatch, idp)

    # Also test that unauthenticated UI never exposes queue or PIN input.
    def script():
        import sys

        import streamlit as st

        sys.path.insert(0, ".")
        st.session_state.setdefault("lang", "en")
        from ui import officer

        officer.render()

    at = AppTest.from_function(script, default_timeout=60).run()
    assert not at.exception
    assert not at.dataframe
    assert not at.text_input, "PIN prompt must not appear in OIDC mode"

    # Simulate authenticated auditor session: branch-isolated, read-only (no status update form).
    def auditor_script():
        import sys

        import streamlit as st

        sys.path.insert(0, ".")
        from credsbanking import store
        from credsbanking.auth import Principal

        st.session_state["lang"] = "en"
        st.session_state["oidc_principal"] = Principal(
            subject="sub-aud",
            role="auditor",
            branch_id="bhilwara",
            auth_mode="oidc",
            display_name="Audit User",
        )
        st.session_state["officer_sel"] = store.list_all(branch_id="bhilwara")[0]["ref"]
        from ui import officer

        officer.render()

    at_aud = AppTest.from_function(auditor_script, default_timeout=60).run()
    assert not at_aud.exception
    assert list(at_aud.dataframe[0].value["Reference"]) == [ref_b]
    assert not any("Save and notify owner" in b.label for b in at_aud.button)
    assert not any("Reset demo queue" in b.label for b in at_aud.button)

    # Simulate authenticated branch_admin session: sees own branch, update form, and audit panel.
    def admin_script():
        import sys

        import streamlit as st

        sys.path.insert(0, ".")
        from credsbanking import store
        from credsbanking.auth import Principal

        st.session_state["lang"] = "en"
        st.session_state["oidc_principal"] = Principal(
            subject="sub-admin-ui",
            role="branch_admin",
            branch_id="bhilwara",
            auth_mode="oidc",
            display_name="Admin User",
        )
        st.session_state["officer_sel"] = store.list_all(branch_id="bhilwara")[0]["ref"]
        from ui import officer

        officer.render()

    at_adm = AppTest.from_function(admin_script, default_timeout=60).run()
    assert not at_adm.exception
    assert list(at_adm.dataframe[0].value["Reference"]) == [ref_b]
    assert any("Save and notify owner" in b.label for b in at_adm.button)
    assert not any("Reset demo queue" in b.label for b in at_adm.button)
    assert any("Branch audit integrity" in e.label for e in at_adm.expander)


def test_demo_seed_assigns_branches_and_preserves_demo_mode(tmp_path, monkeypatch):
    db_path = tmp_path / "demo_branches.db"
    monkeypatch.setenv("CREDSBANKING_DB", str(db_path))
    monkeypatch.delenv("CREDSBANKING_AUTH_MODE", raising=False)
    monkeypatch.delenv("CREDSBANKING_OIDC_ISSUER", raising=False)
    demo_seed.seed(db_path)
    all_apps = store.list_all(db_path)
    assert len(all_apps) == 6
    bhilwara = store.list_all(db_path, branch_id="bhilwara")
    jaipur = store.list_all(db_path, branch_id="jaipur")
    assert len(bhilwara) == 3 and len(jaipur) == 3
    assert {a["ref"] for a in bhilwara}.isdisjoint({a["ref"] for a in jaipur})


def test_oidc_submit_does_not_leak_cross_branch_in_api(env):
    client, db_path, ref_b, ref_j, idp = env
    start = date(2026, 1, 1)
    real_txns = [
        {
            "date": (start + timedelta(days=30 * m + 5 * i)).isoformat(),
            "description": f"Payment {m}-{i}",
            "amount": 9000 + i * 100,
            "direction": "CR",
            "mode": "UPI",
            "counterparty": f"Customer {i}",
        }
        for m in range(6)
        for i in range(4)
    ]
    res = client.post(
        "/v1/applications",
        json={
            "applicant": {
                "business_name": "Jaipur Looms",
                "owner_name": "Kiran",
                "trade": "tailor",
                "sector": "manufacturing",
                "is_new_unit": False,
                "loan_amount": 200000,
                "age": 35,
                "has_default": False,
            },
            "transactions": real_txns,
            "owner_approved": True,
            "statement_is_sample": False,
            "branch_id": "jaipur",
        },
    )
    assert res.status_code == 201
    new_ref = res.json()["ref"]
    tok_b = idp.sign(sub="sub-off-1", role="officer", branch_id="bhilwara")
    tok_j = idp.sign(sub="sub-off-2", role="officer", branch_id="jaipur")
    assert new_ref not in [a["ref"] for a in client.get("/v1/officer/applications", headers=_auth_header(tok_b)).json()["applications"]]
    assert new_ref in [a["ref"] for a in client.get("/v1/officer/applications", headers=_auth_header(tok_j)).json()["applications"]]
