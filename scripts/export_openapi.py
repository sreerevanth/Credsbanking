"""Export the FastAPI OpenAPI schema to docs/openapi.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from credsbanking.api import create_app


def main() -> None:
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("docs/openapi.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    spec = create_app().openapi()
    out.write_text(json.dumps(spec, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Exported OpenAPI schema ({len(spec['paths'])} paths) to {out}")


if __name__ == "__main__":
    main()
