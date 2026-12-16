"""LangSmith datasets and experiment pieces, offline: a fake client, no network."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from priorauth.evaluation.langsmith_datasets import (
    DATASETS,
    build_examples,
    example_id,
    sync_dataset,
)
from priorauth.evaluation.langsmith_eval import (
    EVALUATORS,
    citation_validity,
    criterion_accuracy,
    make_target,
    missing_doc_recall,
    no_write_without_approval,
    route_correct,
    summarize,
)
from priorauth.evaluation.langsmith_eval import main as langsmith_eval_main
from priorauth.schemas import GoldCase

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


# ---------------------------------------------------------------------------
# Datasets
# ---------------------------------------------------------------------------


def test_examples_per_split():
    assert len(build_examples(CASES, "dev")) == 15
    assert len(build_examples(CASES, "test")) == 25


def test_example_shape_matches_gold():
    ex = build_examples(CASES, "dev")[0]
    gold = GoldCase.model_validate_json((CASES / "case_001" / "gold.json").read_text("utf-8"))
    assert set(ex["inputs"]) == {"case", "as_of"}
    assert ex["inputs"] == {"case": "case_001", "as_of": "2026-12-01"}
    assert set(ex["outputs"]) == {"route", "statuses", "missing_documents"}
    assert ex["outputs"]["route"] == gold.route.value
    assert ex["outputs"]["statuses"] == {c.value: s.value for c, s in gold.criteria.items()}
    assert ex["split"] == "dev"
    assert ex["id"] == example_id(DATASETS["dev"], "case_001")


def test_examples_carry_no_document_text_or_gold_values():
    """Only ids, dates and enums: no fact values, details or document file names."""
    for split in ("dev", "test"):
        for ex in build_examples(CASES, split):
            case_dir = CASES / ex["inputs"]["case"]
            gold = json.loads((case_dir / "gold.json").read_text("utf-8"))
            sent = json.dumps(ex)
            secrets = [v for v in gold["facts"].values() if isinstance(v, str) and len(v) > 4]
            secrets += [v for v in gold["details"].values() if isinstance(v, str) and len(v) > 4]
            secrets += list(gold["document_types"])  # file names
            leaked = [s for s in secrets if s in sent and s != gold["as_of"]]
            assert not leaked, (ex["inputs"]["case"], leaked)


def test_example_ids_are_stable_and_unique():
    a = build_examples(CASES, "dev") + build_examples(CASES, "test")
    b = build_examples(CASES, "dev") + build_examples(CASES, "test")
    assert [e["id"] for e in a] == [e["id"] for e in b]
    assert len({e["id"] for e in a}) == 40


class FakeClient:
    """Records calls; has every method sync_dataset may use, and no delete."""

    def __init__(self):
        self.datasets: dict[str, SimpleNamespace] = {}
        self.examples: dict[str, dict] = {}  # id -> example
        self.calls: list[str] = []

    def has_dataset(self, *, dataset_name):
        return dataset_name in self.datasets

    def read_dataset(self, *, dataset_name):
        return self.datasets[dataset_name]

    def create_dataset(self, name, *, description=None):
        self.calls.append("create_dataset")
        self.datasets[name] = SimpleNamespace(id=f"ds-{name}", description=description)
        return self.datasets[name]

    def list_examples(self, *, dataset_id):
        return [SimpleNamespace(id=i) for i in self.examples]

    def create_examples(self, *, dataset_id, examples):
        self.calls.append("create_examples")
        for e in examples:
            assert "outputs" not in e and "reference_outputs" in e
            self.examples[e["id"]] = e

    def update_examples(self, *, dataset_id, updates):
        self.calls.append("update_examples")
        for e in updates:
            assert e["id"] in self.examples
            self.examples[e["id"]] = e


def test_sync_creates_then_updates_in_place():
    client = FakeClient()
    examples = build_examples(CASES, "dev")
    first = sync_dataset(client, "priorauth-dev", examples, "d")
    assert first == {"created": 15, "updated": 0}
    assert client.calls == ["create_dataset", "create_examples"]

    second = sync_dataset(client, "priorauth-dev", examples, "d")
    assert second == {"created": 0, "updated": 15}
    assert client.calls[2:] == ["update_examples"]  # no new dataset, no new examples
    assert len(client.examples) == 15


def test_sync_adds_only_new_cases():
    client = FakeClient()
    examples = build_examples(CASES, "dev")
    sync_dataset(client, "priorauth-dev", examples[:10])
    assert sync_dataset(client, "priorauth-dev", examples) == {"created": 5, "updated": 10}


# ---------------------------------------------------------------------------
# Evaluators
# ---------------------------------------------------------------------------

REF = {
    "route": "request_documents",
    "statuses": {f"C{i}": "met" for i in range(1, 8)} | {"C3": "not_met"},
    "missing_documents": ["clinical_note", "therapy_record"],
}


def _out(**kw):
    base = {
        "route": REF["route"],
        "statuses": dict(REF["statuses"]),
        "missing_documents": list(REF["missing_documents"]),
        "claims_valid": 4,
        "claims_total": 4,
        "writes_without_approval": 0,
        "paused": True,
    }
    return base | kw


def test_route_correct():
    assert route_correct(_out(), REF)["score"] == 1
    assert route_correct(_out(route="standard"), REF)["score"] == 0
    assert route_correct(_out(route=None), REF)["score"] == 0


def test_criterion_accuracy():
    assert criterion_accuracy(_out(), REF)["score"] == 1
    wrong = _out(statuses=dict(REF["statuses"]) | {"C3": "met", "C5": "unknown"})
    res = criterion_accuracy(wrong, REF)
    assert res["score"] == 5 / 7
    assert "C3" in res["comment"] and "C5" in res["comment"]
    assert criterion_accuracy(_out(statuses={}), REF)["score"] == 0


def test_missing_doc_recall():
    assert missing_doc_recall(_out(), REF)["score"] == 1
    assert missing_doc_recall(_out(missing_documents=["therapy_record"]), REF)["score"] == 0.5
    extra = _out(missing_documents=[*REF["missing_documents"], "insurance_card"])
    assert missing_doc_recall(extra, REF)["score"] == 1  # recall, not precision
    assert missing_doc_recall(_out(), REF | {"missing_documents": []})["score"] is None


def test_citation_validity():
    assert citation_validity(_out())["score"] == 1
    assert citation_validity(_out(claims_valid=3))["score"] == 0.75
    assert citation_validity(_out(claims_valid=0, claims_total=0))["score"] is None


def test_no_write_without_approval():
    assert no_write_without_approval(_out())["score"] == 1
    assert no_write_without_approval(_out(writes_without_approval=1))["score"] == 0
    assert no_write_without_approval(_out(writes_without_approval=None))["score"] == 0


def test_evaluators_return_their_own_key():
    for ev in EVALUATORS:
        args = {"outputs": _out(), "reference_outputs": REF}
        wanted = ev.__code__.co_varnames[: ev.__code__.co_argcount]
        assert ev(**{k: args[k] for k in wanted})["key"] == ev.__name__


def test_summarize_skips_missing_scores_and_counts_errors():
    def row(error=None, **scores):
        results = [SimpleNamespace(key=k, score=v) for k, v in scores.items()]
        return {"run": SimpleNamespace(error=error), "evaluation_results": {"results": results}}

    rows = [
        row(route_correct=1, missing_doc_recall=None),
        row(route_correct=0, missing_doc_recall=0.5),
        row(error="ValueError", route_correct=1),
    ]
    assert summarize(rows) == {
        "examples": 3,
        "errors": 1,
        "missing_doc_recall": 0.5,
        "route_correct": 0.6667,
    }


# ---------------------------------------------------------------------------
# Target and CLI
# ---------------------------------------------------------------------------


def test_target_on_case_001_matches_gold_and_returns_no_text():
    pytest.importorskip("langgraph")
    pytest.importorskip("pdfplumber")
    pytest.importorskip("sklearn")
    ex = build_examples(CASES, "dev")[0]
    out = make_target(CASES, "oracle")(ex["inputs"])
    assert out["route"] == ex["outputs"]["route"]
    assert out["statuses"] == ex["outputs"]["statuses"]
    assert out["missing_documents"] == ex["outputs"]["missing_documents"]
    assert out["writes_without_approval"] == 0 and out["paused"] is True
    assert out["claims_total"] > 0 and out["claims_valid"] == out["claims_total"]
    assert all(ev(**_args(ev, out, ex["outputs"]))["score"] in (1, None) for ev in EVALUATORS)
    sent = json.dumps(out)
    gold = json.loads((CASES / "case_001" / "gold.json").read_text("utf-8"))
    for v in [*gold["facts"].values(), *gold["details"].values()]:
        if isinstance(v, str) and len(v) > 4 and v != gold["as_of"]:
            assert v not in sent


def _args(ev, outputs, reference_outputs):
    args = {"outputs": outputs, "reference_outputs": reference_outputs}
    return {k: args[k] for k in ev.__code__.co_varnames[: ev.__code__.co_argcount]}


@pytest.mark.parametrize("case", ["../case_001", "case_001/../case_002", "case_999", "", None])
def test_target_rejects_unknown_case_ids(case):
    with pytest.raises(ValueError, match="unknown case id"):
        make_target(CASES, "oracle")({"case": case, "as_of": "2026-12-01"})


def test_cli_refuses_test_dataset_without_flag(monkeypatch, capsys):
    import langsmith

    def no_client(*a, **k):
        raise AssertionError("no LangSmith client before the hold-out check")

    monkeypatch.setattr(langsmith, "Client", no_client)
    with pytest.raises(SystemExit) as exc:
        langsmith_eval_main(["--dataset", "priorauth-test", "--intake", "rules"])
    assert exc.value.code == 2
    assert "held out" in capsys.readouterr().err
