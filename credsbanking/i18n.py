"""Locale files: every piece of text the owner sees, in every language.

Text lives in ``credsbanking/locales/<lang>.json``, one file per language, with the same keys as
``credsbanking/locales/en.json``. A key missing from a locale falls back to English, so a half-done
translation never breaks the app (``tests/test_i18n.py`` still fails until it is complete).

    from credsbanking.i18n import text, section
    text("bn", "agent.hello")          # "নমস্কার! আমি **আর্য**। ..."
    section("ta", "status")["received"]

``{assistant}`` in any string is filled with that language's assistant name
(``data/assistants.json``), so renaming an assistant never means editing a locale.
"""

from __future__ import annotations

import json
import re
import string
from functools import cache
from pathlib import Path
from typing import Any

from .assistants import assistant_name, load_assistants

LOCALES = Path(__file__).resolve().parent / "locales"
DEFAULT = "en"


@cache
def _raw(lang: str) -> dict:
    path = LOCALES / f"{lang}.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def languages() -> list[str]:
    """Every language with a locale file, English first, then in the assistants' order."""
    order = [a["lang"] for a in load_assistants()]
    have = {p.stem for p in LOCALES.glob("*.json")}
    return [code for code in order if code in have] + sorted(have - set(order))


def supported(lang: str | None) -> str:
    """``lang`` if it has a locale file, else English."""
    return lang if lang and (LOCALES / f"{lang}.json").exists() else DEFAULT


def _merge(base: Any, over: Any) -> Any:
    if isinstance(base, dict) and isinstance(over, dict):
        out = dict(base)
        for k, v in over.items():
            out[k] = _merge(base.get(k), v) if k in base else v
        return out
    return base if over in (None, "", [], {}) else over


def _fill(value: Any, lang: str) -> Any:
    if isinstance(value, str):
        return value.replace("{assistant}", assistant_name(lang, native=True)) if "{assistant}" in value else value
    if isinstance(value, dict):
        return {k: _fill(v, lang) for k, v in value.items()}
    if isinstance(value, list):
        return [_fill(v, lang) for v in value]
    return value


@cache
def bundle(lang: str) -> dict:
    """The whole locale for ``lang`` with English filling any gaps and assistant names filled in."""
    lang = supported(lang)
    merged = _raw(DEFAULT) if lang == DEFAULT else _merge(_raw(DEFAULT), _raw(lang))
    return _fill(merged, lang)


def section(lang: str, name: str) -> dict:
    return bundle(lang).get(name, {})


def text(lang: str, key: str, **fmt) -> Any:
    """Look up a dotted key (``"agent.hello"``) and format it with ``fmt`` if it is a string."""
    node: Any = bundle(lang)
    for part in key.split("."):
        node = node[part]
    return node.format(**fmt) if fmt and isinstance(node, str) else node


def meta(lang: str) -> dict:
    return section(lang, "meta")


def is_rtl(lang: str) -> bool:
    return meta(lang).get("dir") == "rtl"


def months(lang: str, names: list[str]) -> str:
    table = section(lang, "months")
    sep = "، " if is_rtl(lang) else ", "
    return sep.join(table.get(n, n) for n in names)


# ---------------------------------------------------------------- checks used by the tests
def key_paths(node: Any, prefix: str = "") -> set[str]:
    """Every leaf path in a locale. Lists count as one leaf (their length is checked separately)."""
    if isinstance(node, dict):
        out: set[str] = set()
        for k, v in node.items():
            out |= key_paths(v, f"{prefix}.{k}" if prefix else k)
        return out
    return {prefix}


def placeholders(value: str) -> set[str]:
    return {f for _, f, _, _ in string.Formatter().parse(value) if f}


def raw(lang: str) -> dict:
    """The locale exactly as written (no English fallback), for checks and tools."""
    return _raw(lang)


def nlu_words(kind: str) -> list[str]:
    """One NLU word list (``"yes"``, ``"intents.demo"``, ``"trades.tailor"``) merged across every locale."""
    words: list[str] = []
    for lang in languages():
        node: Any = _raw(lang).get("nlu", {})
        for part in kind.split("."):
            node = node.get(part, {}) if isinstance(node, dict) else {}
        if isinstance(node, list):
            words.extend(w for w in node if w and w not in words)
    return words


def nlu_table(kind: str) -> dict:
    """A mapping in the NLU section (``"numbers"``) merged across every locale."""
    out: dict = {}
    for lang in languages():
        out.update(_raw(lang).get("nlu", {}).get(kind, {}))
    return out


def words_pattern(words: list[str]) -> str:
    """A regex alternation that matches any of ``words`` as written (longest first). Empty matches nothing."""
    if not words:
        return r"(?!x)x"
    return "|".join(re.escape(w.lower()) for w in sorted(words, key=len, reverse=True))


def clear_cache() -> None:
    _raw.cache_clear()
    bundle.cache_clear()
