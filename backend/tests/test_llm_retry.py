"""Retry behaviour of GeminiClient, tested with a fake google.genai so no network or package is needed."""
import sys
import types

import pytest

from app.extraction import llm


class FakeError(Exception):
    def __init__(self, code):
        super().__init__(f"error {code}")
        self.code = code


def make_client(monkeypatch, outcomes, retries=5):
    """Build a GeminiClient whose generate_content yields the given outcomes in order (exception or text)."""
    calls = []

    class Models:
        def generate_content(self, **kw):
            calls.append(kw)
            o = outcomes[len(calls) - 1]
            if isinstance(o, Exception):
                raise o
            return types.SimpleNamespace(text=o)

    class Client:
        def __init__(self, api_key=None):
            self.models = Models()

    genai = types.ModuleType("google.genai")
    genai.Client = Client
    genai.types = types.SimpleNamespace(GenerateContentConfig=lambda **kw: kw)
    google = types.ModuleType("google")
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    sleeps = []
    monkeypatch.setattr(llm.time, "sleep", lambda s: sleeps.append(s))
    return llm.GeminiClient(api_key="k", retries=retries), calls, sleeps


def test_recovers_after_503s(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [FakeError(503), FakeError(503), '{"ok": 1}'])
    assert c.complete_json("s", "p") == {"ok": 1}
    assert len(calls) == 3 and len(sleeps) == 2
    assert all(s >= 1.5 for s in sleeps)  # overload waits are not the short default


def test_permanent_error_is_not_retried(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [FakeError(401), '{"ok": 1}'])
    with pytest.raises(llm.LLMError, match="rejected"):
        c.complete_json("s", "p")
    assert len(calls) == 1 and sleeps == []


def test_gives_up_after_all_attempts_without_a_final_sleep(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, [FakeError(503)] * 3, retries=3)
    with pytest.raises(llm.LLMError, match="after 3 attempts"):
        c.complete_json("s", "p")
    assert len(calls) == 3 and len(sleeps) == 2


def test_bad_json_is_retried_with_short_wait(monkeypatch):
    c, calls, sleeps = make_client(monkeypatch, ["not json", '{"ok": 2}'])
    assert c.complete_json("s", "p") == {"ok": 2}
    assert sleeps == [1.0]


def test_delay_grows_and_is_capped():
    d = [llm.retry_delay(a, FakeError(503)) for a in range(8)]
    assert max(d) <= 30 * 1.25 and d[3] > d[0]
