"""LLM access behind a tiny interface so tests can use a fake and the provider can be swapped."""
import json
import os
import time
from typing import Protocol


class LLMError(Exception):
    pass


class LLMClient(Protocol):
    def complete_json(self, system: str, prompt: str) -> dict: ...


class GeminiClient:
    def __init__(self, api_key: str = None, model: str = None, retries: int = 3):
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
            except Exception as e:  # rate limit, timeout, bad JSON: back off and retry
                last = e
                time.sleep(2 ** attempt)
        raise LLMError(f"LLM call failed after {self.retries} attempts: {last}")
