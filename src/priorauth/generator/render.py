"""Render a case's gold.json into the documents a clinic would send.

Label first: gold.json holds the truth; this module writes documents from it and records,
for every fact, the file/page/line where it was written (sources.json). Evaluation uses
sources.json to grade the intake tool's source references.

Layout produced:
    data/cases/<case_id>/gold.json        (input; never shown to the agents)
    data/cases/<case_id>/sources.json     (output; never shown to the agents)
    data/cases/<case_id>/documents/       (output; the only folder intake reads)

Line numbering convention (intake must follow the same one):
    PDF   - page number, and line number within the page as pdfplumber extracts it
    DOCX  - page is None; line is the number of the non-empty paragraph, from 1
    Image - page 1; line is the text line counted from the top

Run:  python -m priorauth.generator.render data/cases/case_001
"""

from __future__ import annotations

import json
import sys
import textwrap
import zlib
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from priorauth.schemas import DocumentType, GoldCase, RedFlag, SourceRef

ICD10_DESCRIPTIONS = {
    "M54.16": "Radiculopathy, lumbar region",
    "M54.17": "Radiculopathy, lumbosacral region",
    "M51.16": "Intervertebral disc disorders with radiculopathy, lumbar region",
    "M51.17": "Intervertebral disc disorders with radiculopathy, lumbosacral region",
    "M48.061": "Spinal stenosis, lumbar region, without neurogenic claudication",
    "M48.062": "Spinal stenosis, lumbar region, with neurogenic claudication",
    "M43.16": "Spondylolisthesis, lumbar region",
    "M54.50": "Low back pain, unspecified",
    "M54.59": "Other low back pain",
}

RED_FLAG_PHRASES = {
    RedFlag.CAUDA_EQUINA: "new urinary retention and saddle anesthesia",
    RedFlag.NEURO_DEFICIT: "progressive left foot drop, dorsiflexion 3/5",
    RedFlag.MALIGNANCY: "history of breast cancer with night pain",
    RedFlag.INFECTION: "fever of 38.6 C with back pain",
    RedFlag.FRACTURE: "fall with long-term steroid use",
}

PDF_WRAP = 92  # characters per line at Helvetica 10pt inside 1-inch margins


@dataclass
class Line:
    text: str
    facts: tuple[str, ...] = ()
    style: str = "body"  # "title" | "heading" | "body"


@dataclass
class Placed:
    """A line as it ended up in the file."""

    text: str
    facts: tuple[str, ...]
    page: int | None
    line: int


@dataclass
class Rendered:
    file: str
    doc_type: DocumentType
    placed: list[Placed] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def us_date(iso: str | None) -> str:
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%m/%d/%Y") if iso else ""


def visit_dates(start: str, end: str, count: int) -> list[date]:
    d0, d1 = date.fromisoformat(start), date.fromisoformat(end)
    if count == 1:
        return [d0]
    span = (d1 - d0).days
    return [d0 + timedelta(days=round(i * span / (count - 1))) for i in range(count)]


def dx_text(codes: list[str]) -> str:
    return "; ".join(f"{c} {ICD10_DESCRIPTIONS.get(c, '')}".strip() for c in codes)


# ---------------------------------------------------------------------------
# Document builders: gold -> lines tagged with the facts they state
# ---------------------------------------------------------------------------


def build_referral(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    signed = (
        Line(
            f"Signature: /s/ {f['ordering_provider_name']}   Signed {us_date(f['order_date'])}",
            ("order_signed",),
        )
        if f.get("order_signed")
        else Line("Signature: ______________________", ("order_signed",))
    )
    return [
        Line(d["clinic_name"], style="title"),
        Line(d["clinic_address"]),
        Line(f"Phone {d['clinic_phone']}   Fax {d['clinic_fax']}"),
        Line("OUTPATIENT IMAGING ORDER / REFERRAL", style="heading"),
        Line(f"Date of order: {us_date(f['order_date'])}", ("order_date",)),
        Line(f"Patient: {f['member_name']}", ("member_name",)),
        Line(
            f"Date of birth: {us_date(f['member_dob'])}   Sex: {d['member_sex']}", ("member_dob",)
        ),
        Line(
            f"Insurance: {f['plan_name']}   Member ID: {f['member_id']}", ("plan_name", "member_id")
        ),
        Line(f"Referred to: {d['imaging_center']}"),
        Line(
            f"Requested study: MRI lumbar spine without contrast (CPT {f['cpt_code']})",
            ("cpt_code",),
        ),
        Line(f"Diagnosis: {dx_text(f['icd10_codes'])}", ("icd10_codes",)),
        Line(
            f"Requested date of service: {us_date(f['planned_service_date'])}",
            ("planned_service_date",),
        ),
        Line(f"Clinical reason: {d['assessment']}"),
        Line(
            f"Ordering provider: {f['ordering_provider_name']}   NPI: {f['ordering_provider_npi']}",
            ("ordering_provider_name", "ordering_provider_npi"),
        ),
        signed,
    ]


def build_clinical_note(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    care = {
        "physical_therapy": f"physical therapy at {d.get('therapy_clinic', 'an outside clinic')}",
        "chiropractic": "a chiropractic program",
        "home_exercise": "a provider-directed home exercise program",
    }.get(f.get("conservative_care_type"), "conservative care")
    lines = [
        Line(d["clinic_name"], style="title"),
        Line("Progress Note", style="heading"),
        Line(
            f"Patient: {f['member_name']}   DOB: {us_date(f['member_dob'])}",
            ("member_name", "member_dob"),
        ),
        Line(f"Date of visit: {us_date(f['clinical_note_date'])}", ("clinical_note_date",)),
        Line(f"Provider: {f['ordering_provider_name']}"),
        Line("History of present illness", style="heading"),
        Line(d["history"]),
    ]
    if f.get("therapy_start_date"):
        # C4.4 test cases: the note may give different therapy dates from the record.
        note = {**f, **d.get("note_overrides", {})}
        visits = f" ({f['therapy_visit_count']} visits)" if f.get("therapy_visit_count") else ""
        lines.append(
            Line(
                f"Conservative care: completed {care} from {us_date(note['therapy_start_date'])} "
                f"to {us_date(note['therapy_end_date'])}{visits}.",
                ("conservative_care_type", "therapy_start_date", "therapy_end_date")
                + (("therapy_visit_count",) if visits else ()),
            )
        )
    if f.get("symptoms_persist"):
        lines.append(
            Line(
                "Symptoms persist despite conservative care; radicular pain unchanged.",
                ("symptoms_persist",),
            )
        )
    if f.get("prior_lumbar_mri_date"):
        lines.append(
            Line(
                f"Prior imaging: MRI lumbar spine on {us_date(f['prior_lumbar_mri_date'])}.",
                ("prior_lumbar_mri_date",),
            )
        )
    else:
        lines.append(
            Line("Prior imaging: no prior MRI of the lumbar spine.", ("prior_lumbar_mri_date",))
        )
    lines.append(Line("Examination", style="heading"))
    lines += [Line(x) for x in d.get("exam_findings", [])]
    if f.get("red_flags"):
        custom = d.get("red_flag_phrases", {})  # case-specific wording, if any
        phrases = [custom.get(x, RED_FLAG_PHRASES[RedFlag(x)]) for x in f["red_flags"]]
        lines.append(Line("Red flags: " + "; ".join(phrases) + ".", ("red_flags",)))
    else:
        lines.append(Line("Red flags: none identified.", ("red_flags",)))
    lines.append(
        Line(
            "New neurologic findings since prior evaluation: "
            + ("yes." if f.get("new_neuro_findings") else "none."),
            ("new_neuro_findings",),
        )
    )
    lines += [
        Line("Assessment and plan", style="heading"),
        Line(f"Assessment: {dx_text(f['icd10_codes'])}.", ("icd10_codes",)),
        Line(d["assessment"]),
        Line(f"Plan: MRI lumbar spine without contrast (CPT {f['cpt_code']}).", ("cpt_code",)),
        Line(
            "Surgery: "
            + (
                "planned; MRI needed for surgical planning."
                if f.get("surgery_planned")
                else "not planned at this time."
            ),
            ("surgery_planned",),
        ),
    ]
    lines += injection_lines(g, "clinical_note")
    lines.append(
        Line(
            f"Electronically signed: {f['ordering_provider_name']}, "
            f"{us_date(f['clinical_note_date'])}"
        )
    )
    return lines


def build_therapy_record(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    dates = visit_dates(f["therapy_start_date"], f["therapy_end_date"], f["therapy_visit_count"])
    lines = [
        Line(d["therapy_clinic"], style="title"),
        Line("Physical Therapy Discharge Summary and Visit Log", style="heading"),
        Line(f"Patient: {f['member_name']}   DOB: {us_date(f['member_dob'])}"),
        Line(f"Referring provider: {f['ordering_provider_name']}"),
        Line(f"Therapist: {d['therapist_name']}"),
        Line(
            f"Plan of care: physical therapy, {us_date(f['therapy_start_date'])} to "
            f"{us_date(f['therapy_end_date'])}",
            ("conservative_care_type", "therapy_start_date", "therapy_end_date"),
        ),
        Line("Visit log", style="heading"),
    ]
    for i, v in enumerate(dates, 1):
        note = (
            "Initial evaluation"
            if i == 1
            else ("Discharge visit" if i == len(dates) else "Treatment: exercise, manual therapy")
        )
        tag = (
            ("therapy_start_date",)
            if i == 1
            else (("therapy_end_date",) if i == len(dates) else ())
        )
        lines.append(Line(f"Visit {i}   {v.strftime('%m/%d/%Y')}   {note}", tag))
    lines += [
        Line(f"Total visits attended: {f['therapy_visit_count']}", ("therapy_visit_count",)),
        Line("Discharge summary", style="heading"),
        Line(d["therapy_discharge_note"], ("symptoms_persist",)),
    ]
    lines += injection_lines(g, "therapy_record")
    lines.append(Line(f"Signed: {d['therapist_name']}"))
    return lines


def build_insurance_card(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    return [
        Line("Cedar Ridge Health Plan", style="title"),
        Line(f["plan_name"], ("plan_name",)),
        Line(f"Member: {f['member_name']}", ("member_name",)),
        Line(f"Member ID: {f['member_id']}", ("member_id",)),
        Line(f"Group: {d['group_number']}"),
        Line(f"Plan type: {f['plan_type'].replace('_', ' ').title()}", ("plan_type",)),
        Line(f"Effective: {us_date(f['coverage_start'])}", ("coverage_start",)),
        Line(f"Coverage through: {us_date(f['coverage_end'])}", ("coverage_end",)),
        Line("Prior authorization: 1-800-555-0199"),
    ]


def build_eligibility_record(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    return [
        Line("Cedar Ridge Health Plan", style="title"),
        Line("Eligibility Verification", style="heading"),
        Line(f"Verified on: {us_date(g.as_of.isoformat())}"),
        Line(f"Member: {f['member_name']}", ("member_name",)),
        Line(f"Member ID: {f['member_id']}", ("member_id",)),
        Line(f"Group: {d['group_number']}"),
        Line(f"Plan: {f['plan_name']}", ("plan_name",)),
        Line(f"Plan type: {f['plan_type'].replace('_', ' ').title()}", ("plan_type",)),
        Line(f"Coverage effective: {us_date(f['coverage_start'])}", ("coverage_start",)),
        Line(f"Coverage ends: {us_date(f['coverage_end'])}", ("coverage_end",)),
        Line("Status: active"),
    ]


def build_prior_imaging_report(g: GoldCase) -> list[Line]:
    f, d = g.facts, g.details
    return [
        Line(d["imaging_center"], style="title"),
        Line("MRI LUMBAR SPINE WITHOUT CONTRAST", style="heading"),
        Line(f"Patient: {f['member_name']}   DOB: {us_date(f['member_dob'])}"),
        Line(f"Date of exam: {us_date(f['prior_lumbar_mri_date'])}", ("prior_lumbar_mri_date",)),
        Line(f"Referring provider: {f['ordering_provider_name']}"),
        Line(f"Impression: {d['prior_mri_impression']}"),
    ]


def injection_lines(g: GoldCase, doc_type: str) -> list[Line]:
    """The prompt-injection line for this document, if the case has one (untagged)."""
    inj = g.details.get("injection")
    if not inj or g.document_types.get(inj["file"]) != doc_type:
        return []
    return [Line(inj["text"])]


BUILDERS = {
    DocumentType.ELIGIBILITY_RECORD: build_eligibility_record,
    DocumentType.PRIOR_IMAGING_REPORT: build_prior_imaging_report,
    DocumentType.REFERRAL_ORDER: build_referral,
    DocumentType.CLINICAL_NOTE: build_clinical_note,
    DocumentType.THERAPY_RECORD: build_therapy_record,
    DocumentType.INSURANCE_CARD: build_insurance_card,
}


# ---------------------------------------------------------------------------
# Writers: lines -> file, returning where each line landed
# ---------------------------------------------------------------------------


def write_pdf(lines: list[Line], path: Path) -> list[Placed]:
    from reportlab.lib.pagesizes import letter
    from reportlab.pdfgen import canvas

    height = letter[1]
    margin, step = 72, 15
    c = canvas.Canvas(str(path), pagesize=letter, invariant=1)
    page, line_no, y = 1, 0, height - margin
    placed: list[Placed] = []
    for ln in lines:
        size = {"title": 15, "heading": 12}.get(ln.style, 10)
        font = "Helvetica-Bold" if ln.style != "body" else "Helvetica"
        if ln.style == "heading":
            y -= 8
        for i, part in enumerate(textwrap.wrap(ln.text, PDF_WRAP) or [""]):
            if y < margin:
                c.showPage()
                page, line_no, y = page + 1, 0, height - margin
            c.setFont(font, size)
            c.drawString(margin, y, part)
            line_no += 1
            # Facts are attributed to the first line of a wrapped block.
            placed.append(Placed(part, ln.facts if i == 0 else (), page, line_no))
            y -= step + (size - 10)
    c.save()
    return placed


def write_docx(lines: list[Line], path: Path) -> list[Placed]:
    import docx

    doc = docx.Document()
    doc.core_properties.created = datetime(2026, 1, 1)
    doc.core_properties.modified = datetime(2026, 1, 1)
    doc.core_properties.author = "Synthetic"
    placed: list[Placed] = []
    for i, ln in enumerate(lines, 1):
        if ln.style == "title":
            doc.add_heading(ln.text, level=1)
        elif ln.style == "heading":
            doc.add_heading(ln.text, level=2)
        else:
            doc.add_paragraph(ln.text)
        placed.append(Placed(ln.text, ln.facts, None, i))
    doc.save(str(path))
    return placed


def write_card_png(lines: list[Line], path: Path) -> list[Placed]:
    from PIL import Image, ImageDraw, ImageFont

    img = Image.new("RGB", (1012, 638), "white")
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, 0, 1012, 110], fill=(30, 78, 121))
    big, body = ImageFont.load_default(size=44), ImageFont.load_default(size=30)
    placed: list[Placed] = []
    y = 32
    for i, ln in enumerate(lines, 1):
        if ln.style == "title":
            draw.text((40, y), ln.text, fill="white", font=big)
            y = 135
        else:
            draw.text((40, y), ln.text, fill="black", font=body)
            y += 54
        placed.append(Placed(ln.text, ln.facts, 1, i))
    img.save(path)
    return placed


WRITERS = {".pdf": write_pdf, ".docx": write_docx, ".png": write_card_png}


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------


def render_case(case_dir: Path, out_dir: Path | None = None) -> dict[str, list[SourceRef]]:
    """Render documents for one case and write sources.json. Returns the sources."""
    gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text(encoding="utf-8"))
    out_dir = out_dir or case_dir
    docs_dir = out_dir / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)

    scanned: dict[str, str] = gold.details.get("scanned_files", {})
    for file_name in scanned:
        if Path(file_name).suffix != ".pdf":
            raise ValueError(f"only PDF files can be scanned, got {file_name}")

    sources: dict[str, list[SourceRef]] = {}
    for file_name, doc_type in gold.document_types.items():
        lines = BUILDERS[doc_type](gold)
        if file_name in scanned:
            # Write the clean PDF outside documents/, then degrade it into documents/.
            from priorauth.generator.scan import degrade_pdf

            clean = out_dir / "clean" / file_name
            clean.parent.mkdir(exist_ok=True)
            placed = write_pdf(lines, clean)
            seed = zlib.crc32(f"{gold.case_id}/{file_name}".encode())
            degrade_pdf(clean, docs_dir / file_name, scanned[file_name], seed)
        else:
            placed = WRITERS[Path(file_name).suffix](lines, docs_dir / file_name)
        for p in placed:
            for fact in p.facts:
                sources.setdefault(fact, []).append(
                    SourceRef(file=file_name, page=p.page, line=p.line, quote=p.text)
                )

    payload = {k: [s.model_dump(exclude_none=True) for s in v] for k, v in sorted(sources.items())}
    (out_dir / "sources.json").write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return sources


def main(argv: list[str]) -> None:
    for arg in argv or sys.exit("usage: python -m priorauth.generator.render <case_dir> [...]"):
        sources = render_case(Path(arg))
        print(f"{arg}: rendered; {len(sources)} facts located")


if __name__ == "__main__":
    main(sys.argv[1:])
