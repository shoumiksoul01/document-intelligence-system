"""LLM access behind a tiny interface so tests can use a fake and the provider can be swapped."""
import json
import os
import random
import time
from typing import Protocol


class LLMError(Exception):
    pass


class LLMClient(Protocol):
    def complete_json(self, system: str, prompt: str) -> dict: ...


# Errors that will not fix themselves: a wrong key, a rejected request. Retrying only wastes the time budget.
PERMANENT_CODES = {400, 401, 403, 404}


def _status(exc: Exception):
    """HTTP status carried by a google-genai error, if any."""
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    return code if isinstance(code, int) else None


def retry_delay(attempt: int, exc: Exception, base: float = 2.0, cap: float = 30.0) -> float:
    """Seconds to wait before the next try. Overload and rate limits (429, 5xx) get a longer, jittered wait than a
    one-off bad answer, because the service needs time to recover."""
    status = _status(exc)
    if status in (429, 500, 502, 503, 504):
        return min(cap, base * (2 ** attempt)) * random.uniform(0.75, 1.25)
    return min(cap, 1.0 * (2 ** attempt))


class GeminiClient:
    def __init__(self, api_key: str = None, model: str = None, retries: int = 5):
        from google import genai  # imported lazily so tests do not need the package
        self._genai = genai
        self.client = genai.Client(api_key=api_key or os.getenv("GEMINI_API_KEY"))
        self.model = model or os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
        self.retries = retries

    def complete_json(self, system: str, prompt: str) -> dict:
        from google.genai import types
        last = None
        for attempt in range(self.retries):
            try:
                resp = self.client.models.generate_content(
                    model=self.model,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        system_instruction=system,
                        response_mime_type="application/json",
                        temperature=0,
                    ),
                )
                return json.loads(resp.text)
            except Exception as e:  # rate limit, overload, timeout, bad JSON
                last = e
                if _status(e) in PERMANENT_CODES:
                    raise LLMError(f"LLM request rejected ({_status(e)}): {e}") from e
                if attempt < self.retries - 1:
                    time.sleep(retry_delay(attempt, e))
        raise LLMError(f"LLM call failed after {self.retries} attempts: {last}")
