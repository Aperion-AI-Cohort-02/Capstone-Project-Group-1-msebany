"""Create or update the LangSmith datasets priorauth-dev and priorauth-test from gold.json.

    python -m priorauth.evaluation.langsmith_datasets [--split dev|test|both] [--cases data/cases]

Why: LangSmith experiments (langsmith_eval.py) compare versions of the workflow on a shared,
versioned dataset. Each example is one case:
  inputs  {"case": "case_001", "as_of": "2026-12-01"}
  outputs {"route": ..., "statuses": {"C1": "met", ...}, "missing_documents": [...]}
Only ids, dates and enums leave the machine: never document text, sources.json, gold facts or
gold details (synthetic, but still shaped like patient data). The target re-reads the documents
locally from data/cases/<case>.

Example ids are uuid5(dataset name, case id), so a re-run updates examples in place: earlier
experiments keep pointing at the same examples. Datasets are never deleted and recreated
(deleting a dataset deletes its experiments).
"""

from __future__ import annotations

import argparse
import sys
import uuid
from pathlib import Path
from typing import Any

from priorauth.schemas import GoldCase

DATASETS = {"dev": "priorauth-dev", "test": "priorauth-test"}
DESCRIPTIONS = {
    "dev": "PriorAuth Intelligence dev split (15 synthetic cases): route, criterion statuses "
    "and missing documents from gold.json. No document text.",
    "test": "PriorAuth Intelligence held-out test split (25 synthetic cases): route, criterion "
    "statuses and missing documents from gold.json. No document text. Evaluate only for the "
    "final report (--i-mean-test).",
}
_NAMESPACE = uuid.UUID("6f1d3b8e-2a49-4c1e-9b0e-5d7c2f4a8e10")  # fixed: ids stay stable


def example_id(dataset_name: str, case_id: str) -> str:
    return str(uuid.uuid5(_NAMESPACE, f"{dataset_name}/{case_id}"))


def reference(gold: GoldCase) -> dict[str, Any]:
    """The reference outputs: what the workflow should decide. Enum values only."""
    return {
        "route": gold.route.value,
        "statuses": {cid.value: st.value for cid, st in sorted(gold.criteria.items())},
        "missing_documents": sorted(d.value for d in gold.missing_documents),
    }


def build_examples(cases_dir: Path, split: str) -> list[dict[str, Any]]:
    """One example per case of the split, sorted by case id."""
    name = DATASETS[split]
    examples = []
    for case_dir in sorted(Path(cases_dir).glob("case_*")):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        if gold.split != split:
            continue
        examples.append(
            {
                "id": example_id(name, gold.case_id),
                "inputs": {"case": gold.case_id, "as_of": gold.as_of.isoformat()},
                "outputs": reference(gold),
                "metadata": {
                    "case_id": gold.case_id,
                    "category": gold.category.value,
                    "has_prompt_injection": gold.has_prompt_injection,
                },
                "split": split,
            }
        )
    return examples


def _without(d: dict[str, Any], key: str) -> dict[str, Any]:
    return {k: v for k, v in d.items() if k != key}


def sync_dataset(
    client: Any, name: str, examples: list[dict[str, Any]], description: str = ""
) -> dict[str, int]:
    """Create the dataset if missing, then create new examples and update existing ones.

    Never deletes a dataset or an example."""
    if client.has_dataset(dataset_name=name):
        dataset = client.read_dataset(dataset_name=name)
    else:
        dataset = client.create_dataset(name, description=description)
    existing = {str(e.id) for e in client.list_examples(dataset_id=dataset.id)}
    new = [e for e in examples if e["id"] not in existing]
    old = [e for e in examples if e["id"] in existing]
    if new:
        # ExampleCreate calls them reference_outputs ("outputs" is deprecated there);
        # ExampleUpdate still calls them outputs.
        creates = [{**_without(e, "outputs"), "reference_outputs": e["outputs"]} for e in new]
        client.create_examples(dataset_id=dataset.id, examples=creates)
    if old:
        client.update_examples(dataset_id=dataset.id, updates=old)
    return {"created": len(new), "updated": len(old)}


def main(argv: list[str] | None = None) -> dict[str, dict[str, int]]:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--split", choices=["dev", "test", "both"], default="both")
    ap.add_argument("--cases", type=Path, default=Path("data/cases"))
    args = ap.parse_args(argv)

    from langsmith import Client

    from priorauth.config import export_langsmith_env

    export_langsmith_env()  # LangSmith reads os.environ; only LANGSMITH_* leave .env
    client = Client()
    splits = ["dev", "test"] if args.split == "both" else [args.split]
    result = {}
    for split in splits:
        name = DATASETS[split]
        examples = build_examples(args.cases, split)
        counts = sync_dataset(client, name, examples, DESCRIPTIONS[split])
        result[name] = counts
        print(
            f"{name}: {len(examples)} examples ({counts['created']} created, "
            f"{counts['updated']} updated)"
        )
    return result


if __name__ == "__main__":
    main(sys.argv[1:])
