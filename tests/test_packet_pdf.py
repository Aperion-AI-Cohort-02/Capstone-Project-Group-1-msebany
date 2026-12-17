"""The packet PDF (agents/packet_pdf.py): readable, disclaimer on every page, all sections."""

import io
import re
from datetime import datetime

import pytest

pytest.importorskip("reportlab")
pypdf = pytest.importorskip("pypdf")
pytest.importorskip("langgraph")

from conftest import AS_OF, CASE_001

from priorauth.agents.graph import build_graph
from priorauth.agents.packet_pdf import DISCLAIMER, place_footnotes, render_packet_pdf
from priorauth.intake.oracle import oracle_intake
from priorauth.run import start
from priorauth.schemas import Approval, ApprovalDecision, LetterClaim, SourceRef

APPROVAL = Approval(
    decision=ApprovalDecision.APPROVED,
    reviewer="Dana Reviewer",
    note="Looks complete.",
    decided_at=datetime(2026, 12, 15, 14, 2),
)


@pytest.fixture
def state(tmp_path):
    g = build_graph(intake_fn=oracle_intake, output_dir=tmp_path / "runs", use_gemini=False)
    _, s = start(g, CASE_001, AS_OF)
    return s


def pages_text(pdf: bytes) -> list[str]:
    reader = pypdf.PdfReader(io.BytesIO(pdf))
    return [" ".join((pg.extract_text() or "").split()) for pg in reader.pages]


def test_pdf_is_readable_with_disclaimer_on_every_page(state):
    pdf = render_packet_pdf("case_001", state.packet, state.readiness, APPROVAL)
    assert pdf.startswith(b"%PDF")
    pages = pages_text(pdf)
    assert len(pages) >= 2
    for text in pages:
        assert DISCLAIMER in text


def test_pdf_has_every_section(state):
    text = " ".join(
        pages_text(render_packet_pdf("case_001", state.packet, state.readiness, APPROVAL))
    )
    for heading in (
        "Letter",
        "Citations",
        "Readiness checklist",
        "Source index",
        "Approval record",
    ):
        assert heading in text
    for c in state.readiness.criteria:
        assert c.criterion.value in text
    assert "Dana Reviewer" in text and "Looks complete." in text
    assert "15 Dec 2026 14:02" in text
    first = state.packet.claims[0]
    assert first.fact_sources[0].file in text  # cited in a footnote and the source index


def test_original_names_replace_stored_names(state):
    stored = state.packet.claims[0].fact_sources[0].file
    pdf = render_packet_pdf(
        "case_001", state.packet, state.readiness, APPROVAL, doc_names={stored: "Referral-Q4.pdf"}
    )
    assert "Referral-Q4.pdf" in " ".join(pages_text(pdf))


def test_markup_in_case_text_stays_text(state):
    hostile = "Note <b>bold</b> & <font size=40>x</font> <super>9</super>"
    packet = state.packet.model_copy(
        update={
            "letter_text": state.packet.letter_text + "\n\n" + hostile + "\n",
            "claims": [
                *state.packet.claims,
                LetterClaim(text=hostile, fact_sources=[SourceRef(file="a&b<c>.pdf", line=3)]),
            ],
        }
    )
    text = " ".join(pages_text(render_packet_pdf("case_001", packet, state.readiness, APPROVAL)))
    assert "<b>bold</b> &" in text and "a&b<c>.pdf" in text


def test_place_footnotes_marks_each_claim_once():
    letter = "Hello.\n\nA is met. B is met. A is met.\n"
    marked, unplaced = place_footnotes(letter, ["A is met.", "A is met.", "C?", "B is met."])
    nums = [int(n) for n in re.findall("\x00(\\d+)\x01", marked)]
    assert nums == [1, 4, 2]  # order in the text; the second "A" finds the second occurrence
    assert unplaced == [3]
    assert re.sub("\x00\\d+\x01", "", marked) == letter
