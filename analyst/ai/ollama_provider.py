"""Ollama: a local model over HTTP (POST /api/chat, stream false). Free, nothing leaves the computer."""

from __future__ import annotations

import httpx

from analyst.ai.base import AIError, AIResult, AIUsage

DEFAULT_URL = "http://127.0.0.1:11434"


class OllamaProvider:
    name = "ollama"

    def __init__(self, url: str = DEFAULT_URL, client: httpx.Client | None = None):
        self.url = url.rstrip("/")
        self.http = client or httpx.Client(timeout=httpx.Timeout(600, connect=5))

    def _post(self, path: str, body: dict) -> dict:
        try:
            r = self.http.post(f"{self.url}{path}", json=body)
        except httpx.ConnectError:
            raise AIError(f"Ollama is not running at {self.url}. Start the Ollama app first.") from None
        if r.status_code == 404:
            raise AIError(f"Ollama does not have model {body.get('model')!r}. Run: ollama pull {body.get('model')}")
        if r.is_error:
            raise AIError(f"Ollama error {r.status_code}: {r.text[:300]}")
        return r.json()

    def complete(self, *, system: str, messages: list[dict], model: str, effort: str,
                 max_tokens: int, json_schema: dict | None = None) -> AIResult:
        body: dict = {
            "model": model,
            "messages": [{"role": "system", "content": system}, *messages],
            "stream": False,
            "options": {"num_predict": max_tokens},
        }
        if json_schema:
            body["format"] = json_schema
        data = self._post("/api/chat", body)
        usage = AIUsage(input_tokens=data.get("prompt_eval_count") or 0, output_tokens=data.get("eval_count") or 0)
        return AIResult(text=(data.get("message") or {}).get("content", "").strip(), usage=usage,
                        provider=self.name, model=data.get("model") or model,
                        truncated=data.get("done_reason") == "length")

    def list_models(self) -> list[str]:
        try:
            r = self.http.get(f"{self.url}/api/tags")
            r.raise_for_status()
        except httpx.HTTPError:
            return []
        return sorted(m["name"] for m in r.json().get("models", []))

    def test(self) -> str:
        models = self.list_models()
        if not models:
            raise AIError(f"No Ollama models found at {self.url}. Start Ollama and run: ollama pull <model>")
        return f"Ollama is running with {len(models)} model(s)."
