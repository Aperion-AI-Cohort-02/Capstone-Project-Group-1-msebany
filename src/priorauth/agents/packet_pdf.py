"""The approved packet as a PDF (GAP-20): letter with cited claims as footnotes, readiness
checklist, source index and approval record, with the disclaimer on every page.

Why here and not in the API: the graph's save_packet node renders it once, right after an
approved decision, and stores it with the other packet files (the only place packet files are
written). GET /cases/{id}/packet.pdf then serves the stored copy; for a packet saved before
this existed it renders one in memory from the database and writes nothing.

The disclaimer is drawn by the page callback, not as a flowable, so no page can lack it.
Letter and rationale text come from case documents (untrusted): every string is escaped
before it becomes reportlab Paragraph markup, so a "<b>" or "&" in a document stays text.
"""

from __future__ import annotations

import io
import re
from collections.abc import Iterable
from datetime import datetime
from xml.sax.saxutils import escape

from priorauth.schemas import (
    POLICY_ID,
    Approval,
    ApprovalDecision,
    CriterionStatus,
    Packet,
    Readiness,
    SourceRef,
)

DISCLAIMER = (
    "Administrative support only. This packet supports a prior-authorization request. "
    "It is not a medical decision and was not sent to any payer."
)
_DISCLAIMER_LINES = (
    "Administrative support only. This packet supports a prior-authorization request.",
    "It is not a medical decision and was not sent to any payer.",
)
STATUS_WORDS = {
    CriterionStatus.MET: "Met",
    CriterionStatus.NOT_MET: "Not met",
    CriterionStatus.UNKNOWN: "Unknown",
    CriterionStatus.EXCEPTION_APPLIES: "Exception applies",
    CriterionStatus.NOT_APPLICABLE: "Not applicable",
}
DECISION_WORDS = {
    ApprovalDecision.APPROVED: "Approved",
    ApprovalDecision.REJECTED: "Rejected",
    ApprovalDecision.CHANGES_REQUESTED: "Changes requested",
    ApprovalDecision.PENDING: "Pending",
}

# Footnote markers are placed in the raw letter as these control characters, then turned
# into <super> tags after escaping (the letter itself never keeps such characters).
_MARK = re.compile("\x00(\\d+)\x01")
_CONTROL = re.compile("[\x00\x01]")


def place_footnotes(letter: str, claims: Iterable[str]) -> tuple[str, list[int]]:
    """Insert a marker after each claim's first unused occurrence in the letter.

    Returns the marked letter and the 1-based numbers of claims not found in it (they are
    still listed as footnotes). Numbering follows the claims list, as in the packet."""
    text = _CONTROL.sub("", letter)
    taken: list[tuple[int, int]] = []
    inserts: list[tuple[int, int]] = []
    unplaced: list[int] = []
    for n, claim in enumerate(claims, start=1):
        start, end = -1, -1
        pos = 0
        while claim:
            i = text.find(claim, pos)
            if i < 0:
                break
            if not any(a < i + len(claim) and i < b for a, b in taken):
                start, end = i, i + len(claim)
                break
            pos = i + 1
        if start < 0:
            unplaced.append(n)
            continue
        taken.append((start, end))
        inserts.append((end, n))
    for end, n in sorted(inserts, key=lambda x: (x[0], x[1]), reverse=True):
        text = text[:end] + f"\x00{n}\x01" + text[end:]
    return text, unplaced


def doc_names(rows: Iterable[dict]) -> dict[str, str]:
    """Stored name -> the uploader's original name, from Database.list_documents rows."""
    return {r["name"]: r["original_name"] for r in rows if r.get("original_name")}


def _label(ref: SourceRef, doc_names: dict[str, str]) -> str:
    name = doc_names.get(ref.file, ref.file)
    return SourceRef(file=name, page=ref.page, line=ref.line).label()


def _clauses(ids: Iterable[str]) -> str:
    return ", ".join(f"{POLICY_ID} §{c}" for c in ids)


def _when(value: datetime | None) -> str:
    return value.strftime("%d %b %Y %H:%M") if value else "not recorded"


def render_packet_pdf(
    case_id: str,
    packet: Packet,
    readiness: Readiness,
    approval: Approval,
    *,
    doc_names: dict[str, str] | None = None,
) -> bytes:
    """The packet as PDF bytes. Pure: reads nothing, writes nothing."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import (
        KeepTogether,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    names = doc_names or {}
    ss = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=ss["BodyText"], fontName="Helvetica", leading=14)
    small = ParagraphStyle("small", parent=body, fontSize=8.5, leading=11)
    h1 = ParagraphStyle("h1", parent=ss["Heading1"], fontName="Helvetica-Bold", fontSize=16)
    h2 = ParagraphStyle("h2", parent=ss["Heading2"], fontName="Helvetica-Bold", fontSize=12.5)

    def p(text: str, style=body) -> Paragraph:
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    story: list = [
        Paragraph(f"Prior-authorization packet · {escape(case_id)}", h1),
        p(
            f"Route: {packet.route.value.replace('_', ' ')} · "
            f"{DECISION_WORDS[approval.decision]} by {approval.reviewer or 'unknown reviewer'} "
            f"· {_when(approval.decided_at)}",
            small,
        ),
        Spacer(1, 4 * mm),
        Paragraph("Letter", h2),
    ]

    # --- Letter with footnote markers -------------------------------------------------
    marked, unplaced = place_footnotes(packet.letter_text, [c.text for c in packet.claims])
    for block in marked.strip().split("\n\n"):
        html = _MARK.sub(r"<super>\1</super>", escape(block)).replace("\n", "<br/>")
        story += [Paragraph(html, body), Spacer(1, 2 * mm)]

    story.append(Paragraph("Citations", h2))
    for n, claim in enumerate(packet.claims, start=1):
        cites = list(dict.fromkeys(_label(s, names) for s in claim.fact_sources))
        if claim.policy_clauses:
            cites.append(_clauses(claim.policy_clauses))
        note = "; ".join(cites) or "no source cited"
        where = " (not quoted in the letter text)" if n in unplaced else ""
        story.append(
            Paragraph(f"<super>{n}</super> {escape(note)}{escape(where)}", small),
        )

    # --- Readiness checklist ----------------------------------------------------------
    story += [Spacer(1, 4 * mm), Paragraph("Readiness checklist", h2)]
    rows = [[p("Criterion", small), p("Status", small), p("Rationale", small)]]
    for c in sorted(readiness.criteria, key=lambda c: c.criterion.value):
        why = c.rationale + (f"\nPolicy: {_clauses(c.policy_clauses)}" if c.policy_clauses else "")
        rows.append([p(c.criterion.value, small), p(STATUS_WORDS[c.status], small), p(why, small)])
    table = Table(rows, colWidths=[22 * mm, 32 * mm, None], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d1d3")),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef3f3")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(table)
    story.append(Spacer(1, 2 * mm))
    story.append(p(f"Route: {readiness.route.value.replace('_', ' ')}", small))
    if readiness.risk is not None:
        story.append(
            p(
                f"Return risk: {readiness.risk.label} ({readiness.risk.probability:.0%}, "
                f"{readiness.risk.model_name})",
                small,
            )
        )
    if readiness.missing_documents:
        story.append(p("Missing documents:", small))
        for m in readiness.missing_documents:
            story.append(
                p(
                    f"- {m.doc_type.value.replace('_', ' ')}: {m.reason} "
                    f"({_clauses([m.policy_clause])})",
                    small,
                )
            )

    # --- Source index -----------------------------------------------------------------
    refs = [s for c in packet.claims for s in c.fact_sources]
    refs += [s for c in readiness.criteria for s in c.evidence]
    by_file: dict[str, set[str]] = {}
    for r in refs:
        spot = ", ".join(
            x
            for x in (
                f"p.{r.page}" if r.page is not None else "",
                f"line {r.line}" if r.line is not None else "",
            )
            if x
        )
        by_file.setdefault(names.get(r.file, r.file), set()).add(spot or "whole document")
    story += [Spacer(1, 4 * mm), Paragraph("Source index", h2)]
    if by_file:
        for file in sorted(by_file):
            spots = sorted(by_file[file], key=lambda s: [int(x) for x in re.findall(r"\d+", s)])
            story.append(p(f"{file}: {'; '.join(spots)}", small))
    else:
        story.append(p("No sources cited.", small))
    if packet.attachments:
        listed = ", ".join(names.get(a, a) for a in packet.attachments)
        story.append(p(f"Attachments: {listed}", small))

    # --- Approval record --------------------------------------------------------------
    record = [
        p(f"Decision: {DECISION_WORDS[approval.decision]}", small),
        p(f"Reviewer: {approval.reviewer or 'not recorded'}", small),
        p(f"Decided at: {_when(approval.decided_at)}", small),
        p(f"Note: {approval.note or 'none'}", small),
        p("Not submitted: this packet was prepared for staff review only.", small),
    ]
    story += [Spacer(1, 4 * mm), KeepTogether([Paragraph("Approval record", h2), *record])]

    def on_page(canvas, doc) -> None:
        width, height = A4
        canvas.saveState()
        canvas.setFillColor(colors.HexColor("#0f5e5c"))
        canvas.setFont("Helvetica-Bold", 8)
        canvas.drawString(18 * mm, height - 12 * mm, _DISCLAIMER_LINES[0])
        canvas.setFont("Helvetica", 8)
        canvas.drawString(18 * mm, height - 16 * mm, _DISCLAIMER_LINES[1])
        canvas.setFillColor(colors.HexColor("#5b6b6d"))
        canvas.drawString(18 * mm, 10 * mm, f"Case {case_id} · synthetic data")
        canvas.drawRightString(width - 18 * mm, 10 * mm, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=24 * mm,
        bottomMargin=18 * mm,
        title=f"Prior-authorization packet {case_id}",
        author="PriorAuth Intelligence",
        subject=DISCLAIMER,
    )
    doc.build(story, onFirstPage=on_page, onLaterPages=on_page)
    return buf.getvalue()
