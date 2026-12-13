"""Build the evaluation cases case_002..case_040.

    python -m priorauth.generator.build [--seed 2026] [--out data/cases] [--force] [--no-scan]

Writes gold.json from the scenario recipes, renders the documents and sources.json, and
turns about 40% of document files into scanned or faxed image-only PDFs (clean copies go
in <case>/clean/, which the intake tool never reads). case_001 is hand-written and is
never touched.
"""

from __future__ import annotations

import argparse
import json
import platform
import random
import shutil
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from priorauth.generator.render import render_case
from priorauth.generator.scenarios import make_cases
from priorauth.schemas import GoldCase

CASE_001_FILES = 4  # case_001's documents count toward the 40% share
SCAN_STYLES = ("scan", "fax")


def choose_scans(cases: list[GoldCase], seed: int, share: float = 0.40) -> list[GoldCase]:
    """Return copies of `cases` with details['scanned_files'] set for ~`share` of all files.

    PNG cards are never scanned. A scanned clinical note is renamed clinical_note.pdf.
    """
    total = CASE_001_FILES + sum(len(c.document_types) for c in cases)
    candidates = [(i, f) for i, c in enumerate(cases) for f in c.document_types
                  if not f.endswith(".png")]
    rng = random.Random(seed)
    chosen = sorted(rng.sample(candidates, round(share * total)))

    out = [c.model_copy(deep=True) for c in cases]
    for k, (i, name) in enumerate(chosen):
        case = out[i]
        if name.endswith(".docx"):
            new = name.removesuffix(".docx") + ".pdf"
            case.document_types = {(new if f == name else f): t
                                   for f, t in case.document_types.items()}
            inj = case.details.get("injection")
            if inj and inj["file"] == name:
                inj["file"] = new
            name = new
        case.details.setdefault("scanned_files", {})[name] = SCAN_STYLES[k % 2]
    return out


# Rebuilds are identical only with the same library versions (Faker names, Augraphy
# noise), so each build records them in BUILD_INFO.json.
VERSIONED = {"faker": ["faker"], "augraphy": ["augraphy"], "numpy": ["numpy"],
             "opencv-python": ["opencv-python", "opencv-python-headless"],
             "pillow": ["pillow"], "reportlab": ["reportlab"],
             "python-docx": ["python-docx"], "pypdfium2": ["pypdfium2"]}


def build_info(seed: int, scan: bool) -> dict:
    versions = {"python": platform.python_version()}
    for key, dists in VERSIONED.items():
        for dist in dists:
            try:
                versions[key] = version(dist)
                break
            except PackageNotFoundError:
                continue
        else:
            versions[key] = None
    return {"seed": seed, "scan": scan, "versions": versions}


def build_all(seed: int, out_dir: Path, force: bool = False, scan: bool = True) -> list[Path]:
    """Write case_002..case_040 under out_dir. Returns the case folders written."""
    cases = make_cases(seed)
    if scan:
        cases = choose_scans(cases, seed)
    existing = [out_dir / c.case_id for c in cases if (out_dir / c.case_id).exists()]
    if existing and not force:
        raise FileExistsError(f"{existing[0]} already exists; pass --force to rebuild")

    written = []
    for case in cases:
        assert case.case_id != "case_001"
        case_dir = out_dir / case.case_id
        if case_dir.exists():
            shutil.rmtree(case_dir)
        case_dir.mkdir(parents=True)
        (case_dir / "gold.json").write_text(case.model_dump_json(indent=2) + "\n",
                                            encoding="utf-8")
        render_case(case_dir)
        written.append(case_dir)
    info = build_info(seed, scan)
    (out_dir / "BUILD_INFO.json").write_text(json.dumps(info, indent=2) + "\n",
                                         encoding="utf-8")
    return written


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--out", type=Path, default=Path("data/cases"))
    ap.add_argument("--force", action="store_true", help="rebuild existing case folders")
    ap.add_argument("--no-scan", action="store_true", help="skip scanned/faxed copies")
    args = ap.parse_args(argv)
    for case_dir in build_all(args.seed, args.out, args.force, not args.no_scan):
        gold = GoldCase.model_validate_json((case_dir / "gold.json").read_text("utf-8"))
        scans = len(gold.details.get("scanned_files", {}))
        print(f"{case_dir.name}: {gold.category.value:<18} {gold.split:<4} "
              f"{len(gold.document_types)} files, {scans} scanned")


if __name__ == "__main__":
    main()
