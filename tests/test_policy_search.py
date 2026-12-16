"""Hybrid policy search: BM25 alone is the baseline and the no-key fallback."""

import json

import pytest

pytest.importorskip("rank_bm25")  # agents extra

from fakes import FakeGemini

from priorauth.policy import search
from priorauth.policy.loader import load_policy
from priorauth.policy.search import (
    CRITERION_QUERIES,
    clauses_for_case,
    policy_recall_at_3,
    search_policy,
)
from priorauth.schemas import CaseState, CriterionId

C42 = next(c for c in load_policy() if c.clause_id == "C4.2")
QUERY = "therapy weeks"


def _c42_vectors(text: str) -> list[float]:
    """C4.2 and the query point the same way; every other clause is orthogonal."""
    return [1.0, 0.0] if text in (C42.text, QUERY) else [0.0, 1.0]


@pytest.fixture(autouse=True)
def cache_in_tmp(tmp_path, monkeypatch):
    path = tmp_path / "policy_embeddings.json"
    monkeypatch.setattr(search, "CACHE_PATH", path)
    return path


def test_queries_cover_every_criterion():
    assert set(CRITERION_QUERIES) == set(CriterionId)


def test_bm25_recall_at_3():
    for cid, query in CRITERION_QUERIES.items():
        top, usage = search_policy(query, use_embeddings=False)
        assert len(top) == 3
        assert any(c.criterion is cid for c in top), (cid, [c.clause_id for c in top])
        assert usage.calls == 0


def test_hybrid_uses_embeddings():
    bm25, _ = search_policy(QUERY, use_embeddings=False)
    assert bm25[0].clause_id != "C4.2"  # so the embeddings are what moves it up
    fake = FakeGemini(vectors=_c42_vectors)
    top, usage = search_policy(QUERY, client=fake, use_embeddings=True)
    assert top[0].clause_id == "C4.2"
    assert usage.calls >= 1


def test_embeddings_cached(cache_in_tmp):
    first = FakeGemini(vectors=_c42_vectors)
    search_policy(QUERY, client=first, use_embeddings=True)
    assert cache_in_tmp.exists()
    assert len(json.loads(cache_in_tmp.read_text("utf-8"))) == 1
    assert sum(len(c["contents"]) for c in first.calls) == len(load_policy()) + 1

    second = FakeGemini(vectors=_c42_vectors)
    top, usage = search_policy(QUERY, client=second, use_embeddings=True)
    assert [c["contents"] for c in second.calls] == [[QUERY]]  # clause vectors from cache
    assert usage.calls == 1
    assert top[0].clause_id == "C4.2"


def test_embedding_failure_falls_back_to_bm25(cache_in_tmp):
    broken = FakeGemini(vectors=None)  # every embed request raises
    for query in CRITERION_QUERIES.values():
        got, _ = search_policy(query, client=broken, use_embeddings=True)
        want, _ = search_policy(query, use_embeddings=False)
        assert [c.clause_id for c in got] == [c.clause_id for c in want]
    assert not cache_in_tmp.exists()  # a failure is never cached


def test_no_key_means_bm25_and_no_calls(monkeypatch):
    monkeypatch.setattr(search, "available", lambda: False)
    fake = FakeGemini(vectors=_c42_vectors)
    got, usage = search_policy(QUERY, client=fake)
    want, _ = search_policy(QUERY, use_embeddings=False)
    assert got == want
    assert fake.calls == [] and usage.calls == 0


def test_clauses_for_case_covers_every_criterion():
    s = CaseState(case_id="x", case_dir="x")
    clauses, usage = clauses_for_case(s, use_embeddings=False)
    assert {c.criterion for c in clauses} == set(CriterionId)
    order = [c.clause_id for c in load_policy()]
    ids = [c.clause_id for c in clauses]
    assert ids == sorted(ids, key=order.index) and len(set(ids)) == len(ids)
    assert usage.calls == 0


def test_clauses_for_case_embeds_queries_in_one_request():
    fake = FakeGemini(vectors=_c42_vectors)
    _, usage = clauses_for_case(
        CaseState(case_id="x", case_dir="x"), client=fake, use_embeddings=True
    )
    assert usage.calls == 2  # the clauses once (then cached), the seven queries once
    assert len(fake.calls[-1]["contents"]) == len(CRITERION_QUERIES)


def test_policy_recall_bm25():
    r = policy_recall_at_3(False)
    assert 0 < r <= 1


def test_policy_recall_better_with_good_embeddings():
    """Vectors that point each query at its own criterion lift recall above BM25 alone."""

    def by_criterion(text: str) -> list[float]:
        cid = next((c.criterion for c in load_policy() if c.text == text), None)
        if cid is None:
            cid = next(k for k, q in CRITERION_QUERIES.items() if q == text)
        return [1.0 if c is cid else 0.0 for c in CriterionId]

    r = policy_recall_at_3(True, client=FakeGemini(vectors=by_criterion))
    assert policy_recall_at_3(False) < r <= 1


def test_default_cache_is_under_settings_cache_dir(tmp_path, monkeypatch):
    from priorauth.config import Settings

    monkeypatch.setattr(search, "CACHE_PATH", None)
    monkeypatch.setattr(
        search, "get_settings", lambda: Settings(_env_file=None, cache_dir=tmp_path / "c")
    )
    search_policy(QUERY, client=FakeGemini(vectors=_c42_vectors), use_embeddings=True)
    cached = json.loads((tmp_path / "c" / "policy_embeddings.json").read_text("utf-8"))
    assert list(cached)[0].startswith("gemini-embedding-001:")


def test_cache_key_uses_the_model_embed_uses(tmp_path, monkeypatch, cache_in_tmp):
    """A model set only in .env must key the cache too (gemini.embed reads .env)."""
    monkeypatch.delenv("PRIORAUTH_GEMINI_EMBED_MODEL", raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / ".env").write_text("PRIORAUTH_GEMINI_EMBED_MODEL=e-dotenv\n", encoding="utf-8")
    fake = FakeGemini(vectors=_c42_vectors)
    search_policy(QUERY, client=fake, use_embeddings=True)
    assert {c["model"] for c in fake.calls} == {"e-dotenv"}
    assert list(json.loads(cache_in_tmp.read_text("utf-8")))[0].startswith("e-dotenv:")
