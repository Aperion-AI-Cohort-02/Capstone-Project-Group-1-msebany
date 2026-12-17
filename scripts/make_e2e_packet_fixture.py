"""Write frontend/e2e/fixtures/packet_case_001.json: case_001's approved packet, as
GET /cases/{id}/packet returns it, for the packet page's e2e test (frontend/e2e/packet.spec.ts).

Why: the test mocks the backend in the browser, but the letter preview's footnote placement
is only worth checking against a letter and claims the real drafter produced. So they come
from the real rules-only graph (real intake, rules engine, template letter and QA; never
gold.json), stopped at the approval gate. Nothing is approved or saved by this script.

Run after a letter, intake or rules change (offline, no key needed; the PNG needs Tesseract):
    python -m uv run --no-sync python scripts/make_e2e_packet_fixture.py
    cd frontend && npx prettier --write e2e/fixtures/packet_case_001.json   # CI runs format:check
Synthetic data only.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import date
from pathlib import Path

os.environ.setdefault("PRIORAUTH_OFFLINE", "1")
os.environ.setdefault("LANGSMITH_TRACING", "false")

from priorauth.agents.graph import build_graph, make_checkpointer  # noqa: E402
from priorauth.run import start  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "data" / "cases" / "case_001"
OUT = ROOT / "frontend" / "e2e" / "fixtures" / "packet_case_001.json"
AS_OF = date(2026, 12, 1)


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        graph = build_graph(
            output_dir=Path(tmp), use_gemini=False, checkpointer=make_checkpointer("memory")
        )
        _, state = start(graph, CASE, AS_OF)
    if state.packet is None or state.readiness is None:
        raise SystemExit("the run did not reach the approval gate")
    body = {
        "case_id": "case_001",
        "route": state.packet.route.value,
        "packet": state.packet.model_dump(mode="json"),
        "readiness": state.readiness.model_dump(mode="json"),
        "saved_at": "2026-12-15T14:02:00",
    }
    OUT.write_text(json.dumps(body, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(state.packet.claims)} claims")


if __name__ == "__main__":
    main()
