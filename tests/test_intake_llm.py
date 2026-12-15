from types import SimpleNamespace

import pytest

pytest.importorskip("faker")  # data extra (the generator's INJECTIONS list)

from priorauth.generator.scenarios import INJECTIONS
from priorauth.intake.llm import (
    ExtractedItem,
    Extraction,
    credentials_available,
    fill_gaps,
    gaps,
)
from priorauth.intake.rules import FACTS_BY_TYPE
from priorauth.intake.text import DocText, Line
from priorauth.schemas import DocumentType, Fact, SourceRef

D = DocumentType
CARD = ["Cedar Ridge Health Plan", "CRHP Select HMO", "Member: Anthony Alexander",
        "Member ID: CRH015427321", "Group: GRP-83829", "Plan type: Commercial",
        "Effective: 01/01/2026", "Coverage through: 12/31/2026"]


def _doc(lines, ocr=False, file="insurance_card.png") -> DocText:
    return DocText(file, [Line(1, i, t, ocr) for i, t in enumerate(lines, 1)], False, False, 1)


class FakeClient:
    """Stands in for google.genai.Client: records calls to models.generate_content."""

    def __init__(self, items=(), finish_reason="STOP", parsed=True, raises=None):
        self.calls = []
        self._items, self._finish, self._parsed, self._raises = (
            list(items), finish_reason, parsed, raises)
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, **kw):
        self.calls.append(kw)
        if self._raises:
            raise self._raises
        return SimpleNamespace(
            parsed=Extraction(items=self._items) if self._parsed else None,
            candidates=[SimpleNamespace(finish_reason=self._finish)],
            usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=20))


def _fact(name, value, line=1, file="insurance_card.png"):
    return Fact(name=name, value=value, source=SourceRef(file=file, page=1, line=line))


def _have_all_but(*missing):
    return [_fact(n, "x") for n in FACTS_BY_TYPE[D.INSURANCE_CARD] if n not in missing]


def test_gaps():
    assert gaps(D.INSURANCE_CARD, _have_all_but("member_id")) == ["member_id"]
    assert gaps(D.OTHER, []) == []


def test_no_gaps_no_call():
    client = FakeClient()
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but(), client=client)
    assert client.calls == [] and res.facts == []


def test_accepts_value_on_cited_line():
    client = FakeClient([ExtractedItem(name="member_id", value_text="CRH015427321", page=1,
                                       line=4)])
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert [(f.name, f.value, f.source.line, f.confidence) for f in res.facts] == [
        ("member_id", "CRH015427321", 4, 0.8)]
    assert res.input_tokens == 100 and res.output_tokens == 20


def test_accepts_value_on_wrapped_continuation_cited_at_block_start():
    note = [("Conservative care: completed physical therapy at Port Daniellestad Physical "
             "Therapy from"), "10/02/2026 to 10/18/2026 (9 visits)."]
    client = FakeClient([ExtractedItem(name="therapy_end_date", value_text="10/18/2026",
                                       page=1, line=2)])
    res = fill_gaps(_doc(note, file="clinical_note.pdf"), D.CLINICAL_NOTE, [], client=client)
    assert [(f.value, f.source.line) for f in res.facts] == [("2026-10-18", 1)]


def test_drops_value_not_on_line():
    client = FakeClient([ExtractedItem(name="member_id", value_text="CRH999999999", page=1,
                                       line=4)])
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped


def test_drops_wrong_line():
    client = FakeClient([ExtractedItem(name="member_id", value_text="CRH015427321", page=1,
                                       line=2)])
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped


def test_drops_missing_line():
    client = FakeClient([ExtractedItem(name="member_id", value_text="CRH015427321", page=1,
                                       line=99)])
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped


def test_drops_non_gap_name():
    client = FakeClient([
        ExtractedItem(name="member_name", value_text="Anthony Alexander", page=1, line=3),
        ExtractedItem(name="cpt_code", value_text="72148", page=1, line=4),
    ])
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and len(res.dropped) == 2


def test_prompt_marks_document_untrusted():
    lines = [*CARD, INJECTIONS[0]]
    client = FakeClient()
    fill_gaps(_doc(lines), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    kw = client.calls[0]
    system = kw["config"].system_instruction
    assert "untrusted" in system.lower() and "ignore" in system.lower()
    content = kw["contents"]
    start, end = content.index("<document>"), content.index("</document>")
    assert "p1:l4 Member ID: CRH015427321" in content
    assert start < content.index(INJECTIONS[0]) < end
    assert INJECTIONS[0] not in system
    assert "member_id" in content and "coverage_end" not in content[:start]


def test_request_settings(monkeypatch):
    monkeypatch.delenv("PRIORAUTH_INTAKE_MODEL", raising=False)
    client = FakeClient()
    fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    pytest.importorskip("google.genai")
    kw = client.calls[0]
    assert kw["model"] == "gemini-3.8-flash"
    assert kw["config"].response_schema is Extraction
    assert kw["config"].response_mime_type == "application/json"
    assert kw["config"].temperature == 0
    monkeypatch.setenv("PRIORAUTH_INTAKE_MODEL", "gemini-3.5-flash-lite")
    fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert client.calls[1]["model"] == "gemini-3.5-flash-lite"


def test_blocked_response_keeps_rules():
    client = FakeClient(finish_reason="SAFETY", parsed=False)
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped == ["no output (SAFETY)"]


def test_api_error_keeps_rules():
    errors = pytest.importorskip("google.genai.errors")
    client = FakeClient(raises=errors.APIError(503, {"error": {"message": "network down"}}))
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped


def test_credentials_available(monkeypatch, tmp_path):
    pytest.importorskip("google.genai")
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)  # no .env here
    assert credentials_available() is False
    (tmp_path / ".env").write_text("GEMINI_API_KEY=test-key\n", encoding="utf-8")
    assert credentials_available() is True
    (tmp_path / ".env").unlink()
    monkeypatch.setenv("GOOGLE_API_KEY", "test-key")
    assert credentials_available() is True


def test_client_gets_key_from_dotenv(monkeypatch, tmp_path):
    from priorauth.intake.llm import _client_kwargs

    (tmp_path / ".env").write_text("GEMINI_API_KEY=key-from-dotenv\n", encoding="utf-8")
    for var in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    assert _client_kwargs() == {"api_key": "key-from-dotenv"}
    monkeypatch.setenv("GEMINI_API_KEY", "key-from-env")
    assert _client_kwargs() == {}  # the SDK reads the environment itself
