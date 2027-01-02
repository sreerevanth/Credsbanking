"""Authentication principals, mode selection, and role-based authorization rules.

This module is pure Python (no Streamlit or FastAPI imports) so both the REST API
and the Streamlit officer workspace enforce the exact same security boundaries.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import Any, Literal, Optional

VALID_ROLES = ("officer", "branch_admin", "auditor")
BRANCH_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")

_OIDC_INDICATOR_VARS = (
    "CREDSBANKING_OIDC_ISSUER",
    "CREDSBANKING_OIDC_CLIENT_ID",
    "CREDSBANKING_OIDC_AUDIENCE",
    "CREDSBANKING_OIDC_JWKS_URL",
)

AuthMode = Literal["oidc", "demo_token", "demo_pin", "demo_open", "disabled"]
Surface = Literal["api", "ui"]


class AuthError(Exception):
    """Base error for authentication and authorization failures."""


class AuthConfigError(AuthError):
    """Authentication configuration is missing, conflicting, or unsafe (fail closed)."""


class AuthenticationError(AuthError):
    """Credentials are missing, malformed, expired, or failed cryptographic verification."""


class AuthorizationError(AuthError):
    """Caller is authenticated but lacks the required role or branch permission."""


class IdPUnavailableError(AuthError):
    """The configured OpenID Connect identity provider could not be reached or returned invalid metadata."""


def validate_branch_id(value: Optional[str]) -> str:
    """Validate and return a normalized branch identifier string."""
    if not isinstance(value, str):
        raise AuthorizationError("Missing or invalid branch assignment.")
    branch = value.strip()
    if not branch or not BRANCH_ID_RE.match(branch):
        raise AuthorizationError("Missing or invalid branch assignment.")
    return branch


def _get_dotted(data: dict[str, Any], path: str) -> Any:
    cur: Any = data
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _extract_roles(claims: dict[str, Any], *, role_claim: str = "", client_id: str = "") -> list[str]:
    """Extract raw role strings from verified token claims."""
    raw: Any = None
    if role_claim:
        raw = _get_dotted(claims, role_claim)
    else:
        if client_id:
            raw = _get_dotted(claims, f"resource_access.{client_id}.roles")
        if raw is None:
            raw = _get_dotted(claims, "realm_access.roles")
        if raw is None:
            raw = claims.get("roles")
    if isinstance(raw, list):
        return [r for r in raw if isinstance(r, str)]
    if isinstance(raw, str) and raw.strip():
        return [raw.strip()]
    return []


@dataclass(frozen=True)
class Principal:
    """Verified identity representing an authenticated officer, admin, auditor, or demo session."""

    subject: str
    role: str
    branch_id: Optional[str]
    auth_mode: AuthMode
    display_name: str = ""

    @property
    def is_demo(self) -> bool:
        return self.auth_mode != "oidc"

    @property
    def actor_id(self) -> str:
        """Stable, non-PII, non-token identifier recorded in the tamper-evident audit log."""
        if self.auth_mode == "oidc":
            return f"oidc:{self.subject} ({self.role}@{self.branch_id})"
        if self.auth_mode == "demo_token":
            return "officer-api"
        if self.auth_mode == "demo_pin":
            return "officer-pin"
        return "officer"

    @property
    def can_update_status(self) -> bool:
        return self.role in ("officer", "branch_admin") or self.is_demo

    @property
    def can_view_audit(self) -> bool:
        return self.role in ("branch_admin", "auditor") or self.is_demo

    @property
    def can_export_audit(self) -> bool:
        return self.role in ("branch_admin", "auditor") or self.is_demo

    @property
    def can_reset_demo(self) -> bool:
        # Never allow a single-branch OIDC session to wipe applications across branches.
        return self.is_demo

    def require_update_status(self) -> None:
        if not self.can_update_status:
            raise AuthorizationError("Read-only role cannot modify application status.")

    def require_view_audit(self) -> None:
        if not self.can_view_audit:
            raise AuthorizationError("Role is not authorized to view audit logs.")

    def require_export_audit(self) -> None:
        if not self.can_export_audit:
            raise AuthorizationError("Role is not authorized to export audit logs.")

    def enforce_branch(self, requested_branch: Optional[str]) -> Optional[str]:
        """Return the effective branch filter, failing closed on unauthorized cross-branch access."""
        if self.is_demo:
            if requested_branch is None:
                return None
            return validate_branch_id(requested_branch)
        own_branch = validate_branch_id(self.branch_id)
        if requested_branch is not None:
            wanted = validate_branch_id(requested_branch)
            if wanted != own_branch:
                raise AuthorizationError("Cross-branch access is not allowed.")
        return own_branch

    def public_dict(self) -> dict[str, Any]:
        """Safe summary for API responses (never contains tokens or unnecessary PII)."""
        return {
            "subject": self.subject,
            "role": self.role,
            "branch_id": self.branch_id,
            "auth_mode": self.auth_mode,
            "is_demo": self.is_demo,
            "can_update_status": self.can_update_status,
            "can_view_audit": self.can_view_audit,
            "can_export_audit": self.can_export_audit,
        }


@dataclass(frozen=True)
class AuthenticatedSession:
    """Bounded authenticated UI session holding only verified metadata (never raw tokens)."""

    principal: Principal
    authenticated_at: int
    expires_at: int

    def is_expired(self, now: Optional[float] = None) -> bool:
        """Return True when the session has reached its bounded expiry or has invalid timestamps."""
        if self.principal.auth_mode != "oidc":
            return True
        if self.expires_at <= self.authenticated_at:
            return True
        current = time.time() if now is None else now
        return current >= self.expires_at


def demo_principal(mode: Literal["demo_token", "demo_pin", "demo_open"]) -> Principal:
    """Construct a clearly labelled demo principal (used only when OIDC is not configured)."""
    return Principal(
        subject=mode.replace("_", "-"),
        role="demo",
        branch_id=None,
        auth_mode=mode,
        display_name="Demo",
    )


def principal_from_claims(
    claims: dict[str, Any],
    *,
    role_claim: str = "",
    branch_claim: str = "branch_id",
    client_id: str = "",
) -> Principal:
    """Derive a ``Principal`` strictly from cryptographically verified OIDC token claims.

    Rejects missing/unknown/ambiguous roles and missing/invalid branch assignments.
    """
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject.strip() or len(subject.strip()) > 255:
        raise AuthenticationError("Token is missing a valid subject claim.")
    subject = subject.strip()

    raw_roles = _extract_roles(claims, role_claim=role_claim, client_id=client_id)
    matched = sorted({r for r in raw_roles if r in VALID_ROLES})
    if not matched:
        raise AuthorizationError("Account has no recognized Credsbanking role.")
    if len(matched) > 1:
        raise AuthorizationError("Account has ambiguous multiple Credsbanking roles.")
    role = matched[0]

    raw_branch = _get_dotted(claims, branch_claim) if branch_claim else claims.get("branch_id")
    branch_id = validate_branch_id(raw_branch)

    # Display name is for UI greeting only; it is never written to audit events.
    raw_display = claims.get("preferred_username") or claims.get("name") or ""
    display_name = raw_display.strip()[:100] if isinstance(raw_display, str) and raw_display.strip() else subject

    return Principal(
        subject=subject,
        role=role,
        branch_id=branch_id,
        auth_mode="oidc",
        display_name=display_name,
    )


def _any_oidc_env_set() -> bool:
    return any(os.environ.get(name, "").strip() for name in _OIDC_INDICATOR_VARS)


def resolve_auth_mode(surface: Surface) -> AuthMode:
    """Determine the active authentication mode without ever silently downgrading OIDC.

    Rules:
    - ``CREDSBANKING_AUTH_MODE=oidc`` forces OIDC mode (fails closed if misconfigured).
    - ``CREDSBANKING_AUTH_MODE=demo`` selects demo mode, but fails closed if OIDC env vars
      are also present so operators cannot run an ambiguous dual configuration.
    - Unknown ``CREDSBANKING_AUTH_MODE`` values fail closed.
    - When unset, any ``CREDSBANKING_OIDC_*`` configuration activates OIDC mode and completely
      ignores legacy PIN / bearer-token credentials.
    """
    explicit = os.environ.get("CREDSBANKING_AUTH_MODE", "").strip().lower()
    oidc_configured = _any_oidc_env_set()

    if explicit == "oidc":
        return "oidc"
    if explicit == "demo":
        if oidc_configured:
            raise AuthConfigError(
                "CREDSBANKING_AUTH_MODE=demo cannot be combined with CREDSBANKING_OIDC_* settings."
            )
    elif explicit:
        raise AuthConfigError(
            "Unknown CREDSBANKING_AUTH_MODE value. Use 'oidc', 'demo', or leave empty."
        )
    elif oidc_configured:
        return "oidc"

    if surface == "api":
        return "demo_token" if os.environ.get("CREDSBANKING_OFFICER_TOKEN", "").strip() else "disabled"
    return "demo_pin" if os.environ.get("CREDSBANKING_OFFICER_PIN", "").strip() else "demo_open"
