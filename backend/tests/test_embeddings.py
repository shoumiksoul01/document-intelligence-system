"""Embedding provider: Gemini request shape, batching, normalisation, retries. A fake client stands in for the API."""
import math
import sys
import types
from dataclasses import replace

import pytest

import app.extraction.embeddings as emb


class FakeModels:
    def __init__(self, fail_first=0, dim=4):
        self.calls, self.fail_first, self.dim = [], fail_first, dim

    def embed_content(self, model, contents, config):
        self.calls.append((model, list(contents), config))
        if self.fail_first > 0:
            self.fail_first -= 1
            raise RuntimeError("503 UNAVAILABLE")
        return types.SimpleNamespace(embeddings=[types.SimpleNamespace(values=[3.0] + [0.0] * (self.dim - 2) + [4.0]) for _ in contents])


@pytest.fixture
def fake_gemini(monkeypatch):
    class Config:
        def __init__(self, task_type=None, output_dimensionality=None):
            self.task_type, self.output_dimensionality = task_type, output_dimensionality

    genai = types.ModuleType("google.genai")
    genai.types = types.SimpleNamespace(EmbedContentConfig=Config)
    google = types.ModuleType("google")
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", genai.types)
    models = FakeModels()
    monkeypatch.setattr(emb, "_gemini_client", lambda: types.SimpleNamespace(models=models))
    monkeypatch.setattr(emb, "settings", replace(emb.settings, embeddings_provider="gemini", embedding_dim=4))
    monkeypatch.setattr(emb.time, "sleep", lambda s: None)
    return models


def test_documents_use_document_task_and_requested_size(fake_gemini):
    out = emb.embed(["a", "b"])
    model, texts, cfg = fake_gemini.calls[0]
    assert texts == ["a", "b"] and cfg.task_type == "RETRIEVAL_DOCUMENT" and cfg.output_dimensionality == 4
    assert len(out) == 2 and len(out[0]) == 4


def test_vectors_are_unit_length(fake_gemini):
    v = emb.embed(["a"])[0]
    assert math.isclose(math.sqrt(sum(x * x for x in v)), 1.0, rel_tol=1e-9)


def test_query_uses_query_task(fake_gemini):
    emb.embed_query("beer")
    assert fake_gemini.calls[0][2].task_type == "RETRIEVAL_QUERY"


def test_large_inputs_are_sent_in_batches(fake_gemini):
    emb.embed([str(i) for i in range(emb.BATCH * 2 + 1)])
    assert [len(c[1]) for c in fake_gemini.calls] == [emb.BATCH, emb.BATCH, 1]


def test_temporary_failure_is_retried(fake_gemini):
    fake_gemini.fail_first = 2
    assert len(emb.embed(["a"])) == 1
    assert len(fake_gemini.calls) == 3


def test_gives_up_with_a_clear_error(fake_gemini):
    fake_gemini.fail_first = 99
    with pytest.raises(RuntimeError, match="after 4 attempts"):
        emb.embed(["a"])


def test_empty_input_makes_no_call(fake_gemini):
    assert emb.embed([]) == [] and fake_gemini.calls == []
