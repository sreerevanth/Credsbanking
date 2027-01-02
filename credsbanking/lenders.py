"""Demo lender registry and branch-scoped officer credentials.

IDs identify a branch, not a bank. All built-in names are fictional. Credentials
remain in environment variables and are never included in lender records.
"""
from __future__ import annotations

import hmac
import json
import os

DEMO_LENDER = "demo-bhilwara"
MUDRA = ("pmmy_shishu", "pmmy_kishore", "pmmy_tarun", "pmmy_tarun_plus")
DEFAULT_LENDERS = (
    (DEMO_LENDER, "Demo Co-operative Bank", "Bhilwara", "Bhilwara",
     (*MUDRA, "pm_vishwakarma_t1", "pmegp", "stand_up_india", "cgfmu", "cgtmse")),
    ("demo-jaipur", "Demo Regional Bank", "Jaipur", "Jaipur", MUDRA),
    ("demo-ajmer", "Demo Enterprise Bank", "Ajmer", "Ajmer", (*MUDRA, "pm_vishwakarma_t1")),
)


def accepts(lender: dict, plan: list) -> bool:
    """Every planned scheme must be accepted by the selected branch."""
    if not plan:
        return lender["id"] == DEMO_LENDER
    scheme_ids = {item.get("scheme_id") for item in plan}
    return None not in scheme_ids and scheme_ids <= set(lender["schemes"])


def label(lender: dict) -> str:
    return f"{lender['bank']} · {lender['branch']} ({lender['district']})"


def credentials(kind: str, lender_ids: set[str]) -> dict[str, str]:
    """Read a branch->secret map, with the old single credential scoped to demo.

    Malformed registries fail closed rather than enabling anonymous access.
    """
    raw = os.environ.get(f"CREDSBANKING_OFFICER_{kind}S", "").strip()
    mapping = json.loads(raw) if raw else {}
    if not isinstance(mapping, dict) or any(
        key not in lender_ids or not isinstance(value, str) or not value.strip()
        for key, value in mapping.items()
    ):
        raise ValueError("Invalid officer credential mapping")
    legacy = os.environ.get(f"CREDSBANKING_OFFICER_{kind}", "").strip()
    if legacy and DEMO_LENDER not in mapping:
        mapping[DEMO_LENDER] = legacy
    return {key: value.strip() for key, value in mapping.items()}


def authenticate(given: str, mapping: dict[str, str]) -> str | None:
    """A credential must identify exactly one branch."""
    matches = [key for key, secret in mapping.items()
               if hmac.compare_digest(given.strip().encode(), secret.encode())]
    return matches[0] if len(matches) == 1 else None
