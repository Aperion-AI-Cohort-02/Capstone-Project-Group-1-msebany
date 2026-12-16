"""Build the committed policy embedding index: python -m priorauth.policy.build_index

Production filesystems are read-only except /tmp (Vercel), so the clause vectors that
policy search needs are embedded once, here, and committed as policy/embeddings.json
(package data). search.py reads that file first; the runtime cache and BM25 are fallbacks.

Run it again after changing the policy text or the embedding model
(PRIORAUTH_GEMINI_EMBED_MODEL): entries are keyed "<model>:<sha256 of the clause texts>",
so a stale entry is simply never used. Needs a Gemini key; only the public policy text is
sent. An entry for another model is kept; an older entry for the same model is replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from priorauth.gemini import available, embed, embed_model
from priorauth.policy import search
from priorauth.policy.loader import load_policy

log = logging.getLogger(__name__)


def build(out: Path, *, client=None) -> str:
    """Embed the clauses and write their entry into out. Returns the entry's key.
    Raises RuntimeError (and leaves out untouched) when embedding is impossible or fails."""
    if client is None and not available():
        raise RuntimeError("no Gemini key (GEMINI_API_KEY) or PRIORAUTH_OFFLINE is set")
    clauses = load_policy()
    vectors, _ = embed([c.text for c in clauses], client=client)
    if not vectors or len(vectors) != len(clauses) or len({len(v) for v in vectors}) != 1:
        raise RuntimeError("the embedding request failed or returned unusable vectors")
    key = search._cache_key(clauses)
    model = embed_model()
    try:
        index = json.loads(out.read_text(encoding="utf-8"))
        if not isinstance(index, dict):
            index = {}
    except (OSError, ValueError):
        index = {}
    index = {k: v for k, v in index.items() if not k.startswith(f"{model}:")}
    index[key] = search.index_entry(clauses, vectors)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(index, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return key


def main(argv: list[str] | None = None, *, client=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--out", type=Path, default=search.INDEX_PATH, help="index file (default: %(default)s)"
    )
    args = ap.parse_args(argv)
    try:
        key = build(args.out, client=client)
    except RuntimeError as e:
        print(f"build_index: {e}", file=sys.stderr)
        return 1
    print(f"wrote {args.out} [{key}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
