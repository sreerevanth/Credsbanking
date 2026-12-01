"""The named assistants: one per language, configured in ``data/assistants.json``.

Credsbanking talks to owners through a named assistant in their language: Maya in English,
Asha in Hindi and Hinglish, and one more for each of 13 other Indian languages. The names
live in one file so the app, the agent prompts and the docs never disagree::

    from credsbanking.assistants import assistant_name
    assistant_name("hi")   # "Asha"
    assistant_name("hi", native=True)   # "आशा"

Only languages with ``app_text: true`` can be used in the app today; the others are planned.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

ASSISTANTS_FILE = Path(__file__).resolve().parent.parent / "data" / "assistants.json"
DEFAULT_LANG = "en"


@lru_cache(maxsize=1)
def load_assistants() -> tuple[dict, ...]:
    with open(ASSISTANTS_FILE, encoding="utf-8") as f:
        return tuple(json.load(f)["assistants"])


def assistant_for(lang: str) -> dict:
    """The assistant for a language code, falling back to English for unknown codes."""
    by_lang = {a["lang"]: a for a in load_assistants()}
    return by_lang.get(lang) or by_lang[DEFAULT_LANG]


def assistant_name(lang: str, *, native: bool = False) -> str:
    a = assistant_for(lang)
    return a["name_native"] if native else a["name"]


def app_languages() -> list[str]:
    """Language codes the app can already write in."""
    return [a["lang"] for a in load_assistants() if a.get("app_text")]


def roster() -> str:
    """'Maya (English), Asha (Hindi), ...' for docs and prompts."""
    return ", ".join(f"{a['name']} ({a['language']})" for a in load_assistants())
