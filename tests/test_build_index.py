"""build_index writes the committed policy embedding index that search reads first."""

import json

import pytest

pytest.importorskip("rank_bm25")  # agents extra

from fakes import FakeGemini

from priorauth.policy import build_index, search
from priorauth.policy.loader import load_policy

QUERY = "therapy weeks"
C42 = next(c for c in load_policy() if c.clause_id == "C4.2")


def _vectors(text: str) -> list[float]:
    return [1.0, 0.0] if text in (C42.text, QUERY) else [0.0, 1.0]


@pytest.fixture
def out(tmp_path, monkeypatch):
    path = tmp_path / "embeddings.json"
    monkeypatch.setattr(search, "CACHE_PATH", tmp_path / "cache.json")
    return path


def test_build_then_search_needs_no_clause_embedding(out, monkeypatch):
    assert build_index.main(["--out", str(out)], client=FakeGemini(vectors=_vectors)) == 0
    index = json.loads(out.read_text("utf-8"))
    assert list(index) == [search._cache_key(load_policy())]
    assert index[search._cache_key(load_policy())]["clause_ids"] == [
        c.clause_id for c in load_policy()
    ]

    monkeypatch.setattr(search, "INDEX_PATH", out)
    fake = FakeGemini(vectors=_vectors)
    top, _ = search.search_policy(QUERY, client=fake, use_embeddings=True)
    assert top[0].clause_id == "C4.2"
    assert [c["contents"] for c in fake.calls] == [[QUERY]]


def test_failure_exits_1_and_leaves_the_file(out, capsys):
    out.write_text('{"keep": 1}', encoding="utf-8")
    assert build_index.main(["--out", str(out)], client=FakeGemini(vectors=None)) == 1
    assert out.read_text("utf-8") == '{"keep": 1}'
    assert "build_index:" in capsys.readouterr().err


def test_no_key_exits_1(out):
    # conftest sets PRIORAUTH_OFFLINE=1, so no key is available without an explicit client.
    assert build_index.main(["--out", str(out)]) == 1
    assert not out.exists()


def test_committed_index_matches_the_policy(monkeypatch):
    """Fails when the policy text or default embedding model changes without a rebuild:
    run `python -m priorauth.policy.build_index` and commit policy/embeddings.json."""
    from pathlib import Path

    committed = Path(search.__file__).with_name("embeddings.json")  # not conftest's stand-in
    monkeypatch.delenv("PRIORAUTH_GEMINI_EMBED_MODEL", raising=False)
    assert committed.exists()
    monkeypatch.setattr(search, "INDEX_PATH", committed)
    clauses = load_policy()
    vectors = search._index_vectors(search._cache_key(clauses), clauses)
    assert vectors is not None, "rebuild: python -m priorauth.policy.build_index"
    assert len(vectors) == len(clauses) and len({len(v) for v in vectors}) == 1


def test_replaces_same_model_entries_and_keeps_others(out):
    model = search._embed_model()
    out.write_text(
        json.dumps({f"{model}:old-policy-hash": {}, "other-model:abc": {"x": 1}}),
        encoding="utf-8",
    )
    build_index.main(["--out", str(out)], client=FakeGemini(vectors=_vectors))
    index = json.loads(out.read_text("utf-8"))
    assert set(index) == {search._cache_key(load_policy()), "other-model:abc"}
    assert index["other-model:abc"] == {"x": 1}
