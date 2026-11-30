"""Fill the assistant grid in site/index.html from data/assistants.json.

    python site/build_assistants.py          # rewrite index.html in place
    python site/build_assistants.py --check  # exit 1 if index.html is out of date (the tests run this)
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAGE = ROOT / "site" / "index.html"
REPO = "https://github.com/sreerevanth/Credsbanking"
RTL = {"ur", "sd"}
START, END = "<!-- assistants:grid:start -->", "<!-- assistants:grid:end -->"


def grid(assistants: list[dict]) -> str:
    items = []
    for a in assistants:
        dir_ = ' dir="rtl"' if a["lang"] in RTL else ""
        language = (html.escape(a["language"]) if a["lang"] == "en" else
                    f'<span class="lang__language-native">{html.escape(a["language_native"])} · </span>{html.escape(a["language"])}')
        state = "Live" if a["app_text"] else f'#{a["issue"]}'
        cls = "lang lang--live" if a["app_text"] else "lang"
        items.append(
            f'        <li class="{cls}"><span class="lang__state">{state}</span>'
            f'<span class="lang__native" lang="{a["lang"]}"{dir_}>{html.escape(a["name_native"])}</span>'
            f'<span class="lang__name">{html.escape(a["name"])}</span>'
            f'<span class="lang__language">{language}</span></li>'
        )
    return '      <ul class="langs">\n' + "\n".join(items) + "\n      </ul>"


def render(page: str) -> str:
    assistants = json.loads((ROOT / "data" / "assistants.json").read_text(encoding="utf-8"))["assistants"]
    return re.sub(re.escape(START) + r".*?" + re.escape(END), f"{START}\n{grid(assistants)}\n      {END}", page, flags=re.S)


if __name__ == "__main__":
    current = PAGE.read_text(encoding="utf-8")
    fresh = render(current)
    if "--check" in sys.argv:
        sys.exit(0 if fresh == current else 1)
    PAGE.write_text(fresh, encoding="utf-8")
    print("site/index.html updated")
