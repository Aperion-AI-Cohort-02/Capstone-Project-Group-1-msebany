"""A stand-in for google.genai.Client, so no test ever calls the network or needs a key."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from types import SimpleNamespace


class _Models:
    def __init__(self, owner: FakeGemini):
        self._owner = owner

    def generate_content(self, **kw):
        o = self._owner
        o.calls.append(kw)
        if not o.answers:
            raise AssertionError("FakeGemini: no scripted answer left")
        answer = o.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return SimpleNamespace(
            text=answer,
            usage_metadata=SimpleNamespace(prompt_token_count=100, candidates_token_count=20),
        )

    def embed_content(self, *, model, contents, config=None):
        o = self._owner
        o.calls.append({"model": model, "contents": contents, "config": config})
        if o.vectors is None:
            raise AssertionError("FakeGemini: no vectors function given")
        texts = [contents] if isinstance(contents, str) else list(contents)
        return SimpleNamespace(embeddings=[SimpleNamespace(values=o.vectors(t)) for t in texts])


class FakeGemini:
    """Scripted answers in call order; an Exception in the list is raised instead."""

    def __init__(
        self,
        answers: Iterable[str | Exception] = (),
        vectors: Callable[[str], list[float]] | None = None,
    ):
        self.answers: list[str | Exception] = list(answers)
        self.vectors = vectors
        self.calls: list[dict] = []
        self.models = _Models(self)
