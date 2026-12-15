from types import SimpleNamespace

import pytest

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
    def __init__(self, items=(), stop_reason="end_turn", raises=None):
        self.calls = []
        self._items, self._stop, self._raises = list(items), stop_reason, raises
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))

    def _parse(self, **kw):
        self.calls.append(kw)
        if self._raises:
            raise self._raises
        return SimpleNamespace(parsed_output=Extraction(items=self._items),
                               stop_reason=self._stop,
                               usage=SimpleNamespace(input_tokens=100, output_tokens=20))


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
    system = kw["system"].lower()
    assert "untrusted" in system and "ignore" in system
    content = kw["messages"][0]["content"]
    start, end = content.index("<document>"), content.index("</document>")
    assert "p1:l4 Member ID: CRH015427321" in content
    assert start < content.index(INJECTIONS[0]) < end
    assert INJECTIONS[0] not in kw["system"]
    assert "member_id" in content and "coverage_end" not in content[:start]


def test_request_settings(monkeypatch):
    monkeypatch.delenv("PRIORAUTH_INTAKE_MODEL", raising=False)
    client = FakeClient()
    fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    kw = client.calls[0]
    assert kw["model"] == "claude-opus-5-5"
    assert kw["output_config"] == {"effort": "low"}
    assert kw["output_format"] is Extraction
    assert kw["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in kw["betas"]
    monkeypatch.setenv("PRIORAUTH_INTAKE_MODEL", "claude-haiku-5-5")
    fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert client.calls[1]["model"] == "claude-haiku-5-5"


def test_refusal_keeps_rules():
    client = FakeClient([ExtractedItem(name="member_id", value_text="CRH015427321", page=1,
                                       line=4)], stop_reason="refusal")
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == []


def test_api_error_keeps_rules():
    anthropic = pytest.importorskip("anthropic")
    client = FakeClient(raises=anthropic.AnthropicError("network down"))
    res = fill_gaps(_doc(CARD), D.INSURANCE_CARD, _have_all_but("member_id"), client=client)
    assert res.facts == [] and res.dropped


def test_credentials_available(monkeypatch, tmp_path):
    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)  # no .env here
    assert credentials_available() is False
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    assert credentials_available() is True


def test_client_gets_key_from_dotenv(monkeypatch, tmp_path):
    from priorauth.intake.llm import _client_kwargs

    (tmp_path / ".env").write_text("ANTHROPIC_API_KEY=sk-from-dotenv\n", encoding="utf-8")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "")
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    monkeypatch.chdir(tmp_path)
    assert _client_kwargs() == {"api_key": "sk-from-dotenv"}
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-env")
    assert _client_kwargs() == {}
