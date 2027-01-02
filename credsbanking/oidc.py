"""Optional OpenID Connect client and token verifier for Credsbanking.

Security guarantees:
- Strictly asymmetric signing algorithms only (``RS256``, ``ES256`` by default). ``none`` and
  symmetric algorithms (``HS*``) are refused both in configuration and during verification.
- HTTPS is required for issuer, discovery metadata, JWKS, and token endpoints unless
  ``CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP=true`` is set for local development or tests.
- Issuer, audience, expiration, issued-at, and subject claims are strictly validated; unverified
  payload claims are never trusted.
- Unknown ``kid`` values trigger a cooldown-gated JWKS refresh to handle key rotation safely
  without enabling JWKS flooding.
- Unavailable identity providers or failed validation always fail closed.
- Authorization code flow uses CSPRNG ``state``, ``nonce``, and PKCE ``S256``.
- Tokens, secrets, authorization codes, and PKCE verifiers are never logged or returned in URLs.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlencode, urlparse

import httpx
import jwt
from jwt.algorithms import ECAlgorithm, RSAAlgorithm

from .auth import (
    AuthConfigError,
    AuthenticatedSession,
    AuthenticationError,
    IdPUnavailableError,
    Principal,
    principal_from_claims,
)

logger = logging.getLogger(__name__)

DEFAULT_ALGORITHMS = ("RS256", "ES256")
ALLOWED_ASYMMETRIC_ALGORITHMS = frozenset(
    {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", "ES256", "ES384", "ES512"}
)
_RSA_ALGS = frozenset({"RS256", "RS384", "RS512", "PS256", "PS384", "PS512"})
_EC_ALGS = frozenset({"ES256", "ES384", "ES512"})
_PENDING_TTL_SECONDS = 300.0
_PENDING_MAX_ENTRIES = 512
_DEFAULT_SESSION_MAX_SECONDS = 1800
_MIN_BINDING_BYTES = 16


def extract_browser_binding(raw_xsrf_cookie: Optional[str]) -> Optional[str]:
    """Derive a stable browser-binding secret from a Streamlit/Tornado V2 ``_streamlit_xsrf`` cookie.

    Streamlit masks the underlying 16-byte random token with a fresh 4-byte random mask whenever
    it re-issues the cookie (`2|<mask_hex>|<masked_hex>|<timestamp>`). Unmasking extracts the
    stable browser secret so rotation of the mask does not break an in-flight OIDC redirect.
    Returns ``None`` when the cookie is absent or malformed.
    """
    if not isinstance(raw_xsrf_cookie, str):
        return None
    value = raw_xsrf_cookie.strip().strip("\"'")
    if not value.startswith("2|"):
        return None
    parts = value.split("|")
    if len(parts) != 4:
        return None
    _, mask_hex, masked_hex, ts_str = parts
    try:
        mask = binascii.a2b_hex(mask_hex.encode("ascii"))
        masked = binascii.a2b_hex(masked_hex.encode("ascii"))
        int(ts_str)
    except (binascii.Error, ValueError, UnicodeEncodeError):
        return None
    if not mask or len(masked) < _MIN_BINDING_BYTES:
        return None
    token_bytes = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(masked))
    return base64.urlsafe_b64encode(token_bytes).rstrip(b"=").decode("ascii")


def _parse_bool(raw: str) -> bool:
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _parse_int(name: str, raw: str, default: int, *, minimum: int = 0) -> int:
    if not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError as exc:
        raise AuthConfigError(f"{name} must be an integer.") from exc
    if value < minimum:
        raise AuthConfigError(f"{name} must be >= {minimum}.")
    return value


def _validate_url(url: str, *, allow_insecure_http: bool, label: str) -> str:
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("https", "http") or not parsed.netloc:
        raise AuthConfigError(f"Invalid {label} URL.")
    if parsed.query or parsed.fragment:
        raise AuthConfigError(f"{label} URL must not include query parameters or fragments.")
    if parsed.scheme != "https" and not allow_insecure_http:
        raise AuthConfigError(
            f"{label} must use HTTPS (set CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP=true only for local dev)."
        )
    return cleaned


def _pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class OIDCConfig:
    """Validated OIDC provider configuration."""

    issuer: str
    client_id: str
    audience: str
    client_secret: str = ""
    redirect_uri: str = ""
    post_logout_redirect_uri: str = ""
    scopes: str = "openid profile"
    role_claim: str = ""
    branch_claim: str = "branch_id"
    algorithms: tuple[str, ...] = DEFAULT_ALGORITHMS
    jwks_url: str = ""
    jwks_cache_seconds: int = 300
    jwks_min_refresh_seconds: int = 5
    clock_skew_seconds: int = 30
    timeout_seconds: int = 5
    session_max_seconds: int = _DEFAULT_SESSION_MAX_SECONDS
    allow_insecure_http: bool = False

    def __post_init__(self) -> None:
        if not self.issuer:
            raise AuthConfigError("CREDSBANKING_OIDC_ISSUER is required in OIDC mode.")
        if not self.client_id:
            raise AuthConfigError("CREDSBANKING_OIDC_CLIENT_ID is required in OIDC mode.")
        if not self.audience:
            raise AuthConfigError("CREDSBANKING_OIDC_AUDIENCE or client ID is required in OIDC mode.")
        object.__setattr__(
            self,
            "issuer",
            _validate_url(self.issuer, allow_insecure_http=self.allow_insecure_http, label="OIDC issuer"),
        )
        if self.jwks_url:
            object.__setattr__(
                self,
                "jwks_url",
                _validate_url(self.jwks_url, allow_insecure_http=self.allow_insecure_http, label="OIDC JWKS"),
            )
        if self.redirect_uri:
            _validate_url(
                self.redirect_uri,
                allow_insecure_http=self.allow_insecure_http,
                label="OIDC redirect URI",
            )
        if self.post_logout_redirect_uri:
            _validate_url(
                self.post_logout_redirect_uri,
                allow_insecure_http=self.allow_insecure_http,
                label="OIDC post-logout redirect URI",
            )
        if not self.algorithms:
            raise AuthConfigError("CREDSBANKING_OIDC_ALGORITHMS must list at least one algorithm.")
        bad = [a for a in self.algorithms if a not in ALLOWED_ASYMMETRIC_ALGORITHMS]
        if bad:
            raise AuthConfigError(
                f"Unsupported OIDC signing algorithm(s): {', '.join(bad)}. "
                "Only asymmetric algorithms (RS*/PS*/ES*) are allowed."
            )

    @classmethod
    def from_env(cls, *, require_redirect_uri: bool = False) -> OIDCConfig:
        allow_http = _parse_bool(os.environ.get("CREDSBANKING_OIDC_ALLOW_INSECURE_HTTP", ""))
        issuer = os.environ.get("CREDSBANKING_OIDC_ISSUER", "").strip()
        client_id = os.environ.get("CREDSBANKING_OIDC_CLIENT_ID", "").strip()
        audience = os.environ.get("CREDSBANKING_OIDC_AUDIENCE", "").strip() or client_id
        redirect_uri = os.environ.get("CREDSBANKING_OIDC_REDIRECT_URI", "").strip()
        if require_redirect_uri and not redirect_uri:
            raise AuthConfigError("CREDSBANKING_OIDC_REDIRECT_URI is required for the UI OIDC flow.")
        raw_algs = os.environ.get("CREDSBANKING_OIDC_ALGORITHMS", "").strip()
        algs = (
            tuple(a.strip().upper() for a in raw_algs.split(",") if a.strip())
            if raw_algs
            else DEFAULT_ALGORITHMS
        )
        return cls(
            issuer=issuer,
            client_id=client_id,
            audience=audience,
            client_secret=os.environ.get("CREDSBANKING_OIDC_CLIENT_SECRET", "").strip(),
            redirect_uri=redirect_uri,
            post_logout_redirect_uri=os.environ.get("CREDSBANKING_OIDC_POST_LOGOUT_REDIRECT_URI", "").strip(),
            scopes=os.environ.get("CREDSBANKING_OIDC_SCOPES", "openid profile").strip() or "openid profile",
            role_claim=os.environ.get("CREDSBANKING_OIDC_ROLE_CLAIM", "").strip(),
            branch_claim=os.environ.get("CREDSBANKING_OIDC_BRANCH_CLAIM", "branch_id").strip() or "branch_id",
            algorithms=algs,
            jwks_url=os.environ.get("CREDSBANKING_OIDC_JWKS_URL", "").strip(),
            jwks_cache_seconds=_parse_int(
                "CREDSBANKING_OIDC_JWKS_CACHE_SECONDS",
                os.environ.get("CREDSBANKING_OIDC_JWKS_CACHE_SECONDS", ""),
                300,
                minimum=1,
            ),
            jwks_min_refresh_seconds=_parse_int(
                "CREDSBANKING_OIDC_JWKS_MIN_REFRESH_SECONDS",
                os.environ.get("CREDSBANKING_OIDC_JWKS_MIN_REFRESH_SECONDS", ""),
                5,
                minimum=0,
            ),
            clock_skew_seconds=_parse_int(
                "CREDSBANKING_OIDC_CLOCK_SKEW_SECONDS",
                os.environ.get("CREDSBANKING_OIDC_CLOCK_SKEW_SECONDS", ""),
                30,
                minimum=0,
            ),
            timeout_seconds=_parse_int(
                "CREDSBANKING_OIDC_TIMEOUT_SECONDS",
                os.environ.get("CREDSBANKING_OIDC_TIMEOUT_SECONDS", ""),
                5,
                minimum=1,
            ),
            session_max_seconds=_parse_int(
                "CREDSBANKING_OIDC_SESSION_MAX_SECONDS",
                os.environ.get("CREDSBANKING_OIDC_SESSION_MAX_SECONDS", ""),
                _DEFAULT_SESSION_MAX_SECONDS,
                minimum=1,
            ),
            allow_insecure_http=allow_http,
        )


@dataclass(frozen=True)
class _PendingAuth:
    nonce: str
    code_verifier: str
    redirect_uri: str
    browser_binding_hash: str
    created_at: float


class PendingAuthStore:
    """Thread-safe, TTL-bound, single-use store for OIDC state, nonce, PKCE, and browser binding.

    Note: In-memory storage fits single-process deployments. Multi-worker deployments should
    back this flow with shared storage or terminate OIDC at a reverse proxy (see SECURITY.md).
    """

    def __init__(self, ttl_seconds: float = _PENDING_TTL_SECONDS, max_entries: int = _PENDING_MAX_ENTRIES) -> None:
        self._ttl = ttl_seconds
        self._max = max_entries
        self._lock = threading.Lock()
        self._items: dict[str, _PendingAuth] = {}

    def _prune(self, now: float) -> None:
        expired = [k for k, v in self._items.items() if now - v.created_at > self._ttl]
        for k in expired:
            self._items.pop(k, None)

    def put(self, state: str, entry: _PendingAuth) -> None:
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            if len(self._items) >= self._max:
                oldest = min(self._items, key=lambda k: self._items[k].created_at)
                self._items.pop(oldest, None)
            self._items[state] = entry

    def active(self, state: str, binding_hash: str) -> bool:
        with self._lock:
            self._prune(time.monotonic())
            entry = self._items.get(state)
            return entry is not None and hmac.compare_digest(entry.browser_binding_hash, binding_hash)

    def pop(self, state: str, *, browser_binding_hash: str) -> Optional[_PendingAuth]:
        if not state or not browser_binding_hash:
            return None
        now = time.monotonic()
        with self._lock:
            self._prune(now)
            # Constant-time scan avoids leaking state prefix timing while guaranteeing single-use removal.
            match_key: Optional[str] = None
            for k in list(self._items):
                if hmac.compare_digest(k, state):
                    match_key = k
            if match_key is None:
                return None
            # Consume the transaction on lookup even if binding verification fails to prevent replay/probing.
            entry = self._items.pop(match_key, None)
            if entry is None or now - entry.created_at > self._ttl:
                return None
            if not hmac.compare_digest(entry.browser_binding_hash, browser_binding_hash):
                return None
            return entry


def _jwk_to_key(jwk_dict: dict[str, Any]) -> tuple[str, Any]:
    kty = jwk_dict.get("kty")
    try:
        if kty == "RSA":
            return "RSA", RSAAlgorithm.from_jwk(json.dumps(jwk_dict))
        if kty == "EC":
            return "EC", ECAlgorithm.from_jwk(json.dumps(jwk_dict))
    except (jwt.exceptions.PyJWTError, ValueError, TypeError, KeyError, OverflowError) as exc:
        raise IdPUnavailableError("Invalid signing key from identity provider.") from exc
    raise IdPUnavailableError("Unsupported signing key type.")


class OIDCClient:
    """OpenID Connect discovery, JWKS key-rotation verifier, and PKCE auth-code client."""

    def __init__(self, config: OIDCConfig) -> None:
        self.config = config
        self._lock = threading.Lock()
        self._metadata: Optional[dict[str, Any]] = None
        self._metadata_at: float = 0.0
        self._jwks: list[dict[str, Any]] = []
        self._jwks_at: float = 0.0
        self._last_refresh_attempt: float = 0.0
        self._binding_key: bytes = secrets.token_bytes(32)
        self._pending = PendingAuthStore()

    def _hash_binding(self, browser_binding: Optional[str]) -> str:
        if not isinstance(browser_binding, str) or not browser_binding.strip():
            raise AuthenticationError("Missing browser binding for login transaction.")
        return hmac.new(self._binding_key, browser_binding.strip().encode("utf-8"), hashlib.sha256).hexdigest()

    def _http_get_json(self, url: str, label: str) -> dict[str, Any]:
        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False) as http:
                resp = http.get(url, headers={"Accept": "application/json"})
        except httpx.HTTPError as exc:
            logger.warning("OIDC %s request failed: %s", label, type(exc).__name__)
            raise IdPUnavailableError(f"Identity provider {label} endpoint is unavailable.") from exc
        if resp.status_code != 200:
            logger.warning("OIDC %s request returned status %s", label, resp.status_code)
            raise IdPUnavailableError(f"Identity provider {label} endpoint returned HTTP {resp.status_code}.")
        try:
            data = resp.json()
        except ValueError as exc:
            raise IdPUnavailableError(f"Identity provider {label} returned invalid JSON.") from exc
        if not isinstance(data, dict):
            raise IdPUnavailableError(f"Identity provider {label} returned unexpected payload.")
        return data

    def discover(self, *, force_refresh: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if (
                not force_refresh
                and self._metadata is not None
                and now - self._metadata_at < self.config.jwks_cache_seconds
            ):
                return self._metadata
        url = f"{self.config.issuer.rstrip('/')}/.well-known/openid-configuration"
        doc = self._http_get_json(url, "discovery")
        doc_issuer = doc.get("issuer")
        if doc_issuer != self.config.issuer:
            raise IdPUnavailableError("Identity provider discovery issuer does not match configured issuer.")
        for key in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            ep = doc.get(key)
            if not isinstance(ep, str) or not ep.strip():
                raise IdPUnavailableError(f"Identity provider discovery metadata is missing {key}.")
            _validate_url(ep, allow_insecure_http=self.config.allow_insecure_http, label=f"OIDC {key}")
        if doc.get("end_session_endpoint"):
            _validate_url(
                str(doc["end_session_endpoint"]),
                allow_insecure_http=self.config.allow_insecure_http,
                label="OIDC end_session_endpoint",
            )
        with self._lock:
            self._metadata = doc
            self._metadata_at = time.monotonic()
        return doc

    def _jwks_uri(self) -> str:
        if self.config.jwks_url:
            return self.config.jwks_url
        return str(self.discover()["jwks_uri"])

    def _fetch_jwks(self, *, force_refresh: bool = False) -> list[dict[str, Any]]:
        now = time.monotonic()
        with self._lock:
            cache_valid = self._jwks and (now - self._jwks_at < self.config.jwks_cache_seconds)
            if not force_refresh and cache_valid:
                return list(self._jwks)
            if (
                force_refresh
                and self._jwks
                and self.config.jwks_min_refresh_seconds > 0
                and (now - self._last_refresh_attempt < self.config.jwks_min_refresh_seconds)
            ):
                # Cooldown prevents unauthenticated callers from hammering JWKS with bogus kid values.
                return list(self._jwks)
            self._last_refresh_attempt = now

        doc = self._http_get_json(self._jwks_uri(), "JWKS")
        raw_keys = doc.get("keys")
        if not isinstance(raw_keys, list):
            raise IdPUnavailableError("Identity provider JWKS response is missing keys list.")
        usable = [
            k
            for k in raw_keys
            if isinstance(k, dict) and k.get("use", "sig") == "sig" and k.get("kty") in ("RSA", "EC")
        ]
        if not usable:
            raise IdPUnavailableError("Identity provider JWKS contains no supported signing keys.")
        with self._lock:
            self._jwks = usable
            self._jwks_at = time.monotonic()
        return list(usable)

    def _select_key(self, *, alg: str, kid: Optional[str]) -> Any:
        expected_kty = "RSA" if alg in _RSA_ALGS else "EC" if alg in _EC_ALGS else None
        if expected_kty is None:
            raise AuthenticationError("Unsupported token signing algorithm.")

        for attempt in range(2):
            jwks = self._fetch_jwks(force_refresh=(attempt == 1))
            candidates = [k for k in jwks if k.get("kty") == expected_kty]
            if kid is not None:
                candidates = [k for k in candidates if k.get("kid") == kid]
                if len(candidates) == 1:
                    _, key = _jwk_to_key(candidates[0])
                    return key
                if len(candidates) > 1:
                    raise AuthenticationError("Ambiguous signing key identifier in JWKS.")
                # Unknown kid: retry once after forcing JWKS refresh (handles key rotation).
                continue
            if len(candidates) == 1:
                _, key = _jwk_to_key(candidates[0])
                return key
            if attempt == 0:
                continue
        raise AuthenticationError("No matching trusted signing key found for token.")

    def verify_token(
        self,
        token: str,
        *,
        expected_audience: Optional[str] = None,
        expected_nonce: Optional[str] = None,
    ) -> dict[str, Any]:
        """Cryptographically verify a JWT using trusted JWKS keys and strict claim checks."""
        if not isinstance(token, str) or not token.strip() or token.count(".") != 2:
            raise AuthenticationError("Malformed bearer token.")
        token = token.strip()

        # Inspect ONLY the protected header to enforce the algorithm allowlist and select the JWKS key.
        # Payload claims are never read until jwt.decode() verifies the signature.
        try:
            header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise AuthenticationError("Malformed token header.") from exc

        alg = header.get("alg")
        if not isinstance(alg, str) or alg not in self.config.algorithms:
            raise AuthenticationError("Token signing algorithm is not allowed.")

        kid = header.get("kid")
        if kid is not None and not isinstance(kid, str):
            raise AuthenticationError("Invalid token key identifier.")

        key = self._select_key(alg=alg, kid=kid)
        audience = expected_audience or self.config.audience
        required = ["iss", "aud", "exp", "iat", "sub"]
        if expected_nonce is not None:
            required.append("nonce")

        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[alg],
                issuer=self.config.issuer,
                audience=audience,
                leeway=self.config.clock_skew_seconds,
                options={
                    "require": required,
                    "verify_signature": True,
                    "verify_iss": True,
                    "verify_aud": True,
                    "verify_exp": True,
                    "verify_iat": True,
                    "verify_nbf": True,
                },
            )
        except jwt.PyJWTError as exc:
            raise AuthenticationError("Token verification failed.") from exc

        if expected_nonce is not None:
            token_nonce = claims.get("nonce")
            if not isinstance(token_nonce, str) or not hmac.compare_digest(token_nonce, expected_nonce):
                raise AuthenticationError("ID token nonce mismatch.")
            aud = claims.get("aud")
            if isinstance(aud, list) and len(aud) > 1:
                azp = claims.get("azp")
                if not isinstance(azp, str) or not hmac.compare_digest(azp, self.config.client_id):
                    raise AuthenticationError("ID token authorized party (azp) mismatch.")

        return claims

    def authenticate_bearer(self, token: str) -> Principal:
        """Verify an OIDC access token and derive a branch-scoped ``Principal``."""
        claims = self.verify_token(token, expected_audience=self.config.audience)
        return principal_from_claims(
            claims,
            role_claim=self.config.role_claim,
            branch_claim=self.config.branch_claim,
            client_id=self.config.client_id,
        )

    def login_pending(self, state: str, browser_binding: str) -> bool:
        return self._pending.active(state, self._hash_binding(browser_binding))

    def begin_login(
        self,
        redirect_uri: Optional[str] = None,
        *,
        browser_binding: Optional[str] = None,
    ) -> tuple[str, str]:
        """Start a browser-bound Authorization Code + PKCE S256 login transaction.

        Returns ``(authorization_url, state)``. The secret ``nonce``, ``code_verifier``, and
        HMAC-hashed ``browser_binding`` stay strictly server-side.
        """
        binding_hash = self._hash_binding(browser_binding)
        meta = self.discover()
        effective_redirect = (redirect_uri or self.config.redirect_uri).strip()
        if not effective_redirect:
            raise AuthConfigError("CREDSBANKING_OIDC_REDIRECT_URI is required to initiate sign-in.")
        _validate_url(
            effective_redirect,
            allow_insecure_http=self.config.allow_insecure_http,
            label="OIDC redirect URI",
        )
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        challenge = _pkce_challenge(verifier)
        self._pending.put(
            state,
            _PendingAuth(
                nonce=nonce,
                code_verifier=verifier,
                redirect_uri=effective_redirect,
                browser_binding_hash=binding_hash,
                created_at=time.monotonic(),
            ),
        )
        query = urlencode(
            {
                "response_type": "code",
                "client_id": self.config.client_id,
                "redirect_uri": effective_redirect,
                "scope": self.config.scopes,
                "state": state,
                "nonce": nonce,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"{meta['authorization_endpoint']}?{query}", state

    def complete_login_session(
        self,
        code: str,
        state: str,
        *,
        browser_binding: Optional[str] = None,
    ) -> AuthenticatedSession:
        """Validate ``state`` and browser binding, exchange ``code`` with PKCE, verify ``id_token``,
        and return a bounded ``AuthenticatedSession``.

        Raw tokens are discarded after verification and are never returned or stored.
        """
        if not code or not state:
            raise AuthenticationError("Missing authorization code or state.")
        binding_hash = self._hash_binding(browser_binding)
        tx = self._pending.pop(state, browser_binding_hash=binding_hash)
        if tx is None:
            raise AuthenticationError("Invalid, expired, or mismatched login state.")

        meta = self.discover()
        form: dict[str, str] = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": tx.redirect_uri,
            "client_id": self.config.client_id,
            "code_verifier": tx.code_verifier,
        }
        if self.config.client_secret:
            form["client_secret"] = self.config.client_secret

        try:
            with httpx.Client(timeout=self.config.timeout_seconds, follow_redirects=False) as http:
                resp = http.post(
                    str(meta["token_endpoint"]),
                    data=form,
                    headers={"Accept": "application/json"},
                )
        except httpx.HTTPError as exc:
            logger.warning("OIDC token exchange failed: %s", type(exc).__name__)
            raise IdPUnavailableError("Identity provider token endpoint is unavailable.") from exc

        if resp.status_code >= 500:
            raise IdPUnavailableError(f"Identity provider token endpoint returned HTTP {resp.status_code}.")
        if resp.status_code != 200:
            raise AuthenticationError("Authorization code exchange failed.")
        try:
            tokens = resp.json()
        except ValueError as exc:
            raise IdPUnavailableError("Identity provider token endpoint returned invalid JSON.") from exc

        id_token = tokens.get("id_token") if isinstance(tokens, dict) else None
        if not isinstance(id_token, str) or not id_token.strip():
            raise AuthenticationError("Identity provider did not return an ID token.")

        claims = self.verify_token(
            id_token,
            expected_audience=self.config.client_id,
            expected_nonce=tx.nonce,
        )
        principal = principal_from_claims(
            claims,
            role_claim=self.config.role_claim,
            branch_claim=self.config.branch_claim,
            client_id=self.config.client_id,
        )
        now = int(time.time())
        try:
            token_exp = int(claims["exp"])
        except (KeyError, TypeError, ValueError) as exc:
            raise AuthenticationError("ID token is missing a valid expiration claim.") from exc
        expires_at = min(token_exp, now + self.config.session_max_seconds)
        if expires_at <= now:
            raise AuthenticationError("ID token is already expired.")
        return AuthenticatedSession(
            principal=principal,
            authenticated_at=now,
            expires_at=expires_at,
        )

    def complete_login(
        self,
        code: str,
        state: str,
        *,
        browser_binding: Optional[str] = None,
    ) -> Principal:
        """Complete a browser-bound login and return the verified ``Principal``."""
        return self.complete_login_session(code, state, browser_binding=browser_binding).principal

    def logout_url(self) -> Optional[str]:
        """Optional RP-initiated logout URL containing no tokens."""
        try:
            meta = self.discover()
        except (AuthConfigError, IdPUnavailableError):
            return None
        endpoint = meta.get("end_session_endpoint")
        if not endpoint:
            return None
        params = {"client_id": self.config.client_id}
        if self.config.post_logout_redirect_uri:
            params["post_logout_redirect_uri"] = self.config.post_logout_redirect_uri
        return f"{endpoint}?{urlencode(params)}"


_CLIENT_LOCK = threading.Lock()
_CLIENT_CACHE: dict[tuple[Any, ...], OIDCClient] = {}


def get_oidc_client(surface: str = "api") -> OIDCClient:
    """Return a cached ``OIDCClient`` keyed by validated configuration."""
    config = OIDCConfig.from_env(require_redirect_uri=(surface == "ui"))
    cache_key = (surface, config)
    with _CLIENT_LOCK:
        client = _CLIENT_CACHE.get(cache_key)
        if client is None:
            client = OIDCClient(config)
            _CLIENT_CACHE[cache_key] = client
        return client


def clear_client_cache() -> None:
    """Clear cached OIDC clients (used by tests and config reloads)."""
    with _CLIENT_LOCK:
        _CLIENT_CACHE.clear()
