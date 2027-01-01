"""Plain-language summaries in the owner's language.

Default: deterministic templates (no network, no data leaves the session).
Optional: if ANTHROPIC_API_KEY is set, the ``anthropic`` package is installed and the
owner opts in, Claude rephrases the SAME facts more naturally. It's told to add no
new facts and to keep every source link. Raw statements are never sent, only results.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict
from decimal import Decimal

from . import i18n
from .models import ReadinessScore, SchemeResult
from .score import _inr


def template_summary(results: list[SchemeResult], plan: list[dict], score: ReadinessScore, lang: str = "en") -> str:
    t = i18n.section(lang, "summary")
    words = t["status"]
    good = [r for r in results if r.kind == "loan" and r.status != "not_fit"]
    lines = [t["score"].format(total=score.total, band=score.band.lower())]
    if good:
        lines.append(t["schemes"].format(items=t["item_sep"].join(
            t["item"].format(name=r.name, status=words[r.status]) for r in good)))
    if plan:
        lines.append(t["plan"].format(items=" + ".join(t["plan_item"].format(name=p["name"], amount=_inr(p["amount"]))
                                                       for p in plan), emi=_inr(Decimal(score.emi) / Decimal(100))))
    fixes = sorted((f for f in score.factors if f.improve), key=lambda f: f.points - f.max_points)
    if fixes:
        lines.append(t["fix"].format(factor=fixes[0].name, improve=fixes[0].improve))
    lines.append(t["end"])
    return " ".join(lines)


def llm_available() -> bool:
    if not os.environ.get("ANTHROPIC_API_KEY"):
        return False
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


def llm_summary(results: list[SchemeResult], plan: list[dict], score: ReadinessScore, lang: str = "en") -> str:
    """Rephrase results with Claude. Falls back to the template on any error."""
    if not llm_available():
        return template_summary(results, plan, score, lang)
    import anthropic
    score_data = asdict(score)
    score_data["emi"] = score_data["emi"] / 100
    facts = {
        "scheme_results": [asdict(r) for r in results],
        "plan": plan,
        "score": score_data,
    }
    m = i18n.meta(lang)
    language = "simple English" if m["lang"] == "en" else f"simple {m['language']} ({m['native']}), in its own script"
    prompt = (
        "You are Credsbanking, helping a small business owner in India understand their loan options.\n"
        f"Write a short, warm explanation in {language}, under 150 words, for someone who is not used to banking terms.\n"
        "Rules: use ONLY the facts in the JSON below. Do not add schemes, numbers or rules that are not there. "
        "Mention each scheme's result and keep its source link. End by saying the owner decides and nothing is submitted without approval.\n\n"
        + json.dumps(facts, ensure_ascii=False, default=str)
    )
    try:
        client = anthropic.Anthropic()
        msg = client.messages.create(
            model=os.environ.get("CREDSBANKING_MODEL", "claude-sonnet-5-5"),
            max_tokens=600,
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(block.text for block in msg.content if getattr(block, "type", "") == "text")
    except Exception:  # network, auth or quota problems: never break the demo
        return template_summary(results, plan, score, lang)
