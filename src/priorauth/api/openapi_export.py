"""Write the API's OpenAPI document for the frontend's typed client.

WHY: frontend/lib/api/schema.d.ts is generated from this file (npm run gen:api), and CI checks
that the committed types match it (npm run gen:api:check). Exporting from the app object
(not a running server) needs no API key, database or network, so it is deterministic: the
same code always gives byte-identical JSON (sorted keys, LF newlines) on every OS.

Run (from frontend/): npm run gen:openapi, or
    uv run python -m priorauth.api.openapi_export --out frontend/openapi.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from priorauth.api.main import create_app
from priorauth.config import Settings


def openapi_document() -> dict[str, Any]:
    """The OpenAPI schema of create_app(). Settings ignore .env: no local value can leak
    into, or change, the committed file."""
    return create_app(Settings(_env_file=None)).openapi()


def render(document: dict[str, Any]) -> str:
    return json.dumps(document, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="output file (default: stdout)")
    args = parser.parse_args(argv)
    text = render(openapi_document())
    if args.out is None:
        sys.stdout.write(text)
    else:
        args.out.write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
