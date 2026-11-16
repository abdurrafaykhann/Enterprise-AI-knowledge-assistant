"""Real LLM providers over plain HTTPS (httpx): Groq (OpenAI-compatible) and Gemini.

Status: unit-tested against mocked HTTP in each provider's documented format, AND exercised live
(Groq openai/gpt-oss-120b and Gemini gemini-3.1-flash-lite: answers, streaming, fallback). The automated
tests never call the live APIs. Live runs found real quirks, handled here: empty replies, odd citations.
API keys are only ever sent in request headers and are never logged.
"""

import json
from collections.abc import Iterator

import httpx

from app.ai.llm import ChatMessage, LLMClient, LLMError, LLMResult
from app.core.config import get_settings


def _raise_for(resp: httpx.Response, provider: str) -> None:
    if resp.status_code < 400:
        return
    kind = "rate limited" if resp.status_code == 429 else f"HTTP {resp.status_code}"
    raise LLMError(f"{provider} request failed ({kind})")


class _RetryEmpty:
    """Some hosted models intermittently return an EMPTY reply with a normal 'stop' (observed with
    Groq gpt-oss-120b on roughly half of planner calls). Retry, then fail so a fallback provider
    can take over, instead of passing an empty answer downstream."""

    attempts = 3
    model_name: str

    def complete(self, messages: list[ChatMessage]) -> LLMResult:
        for _ in range(self.attempts):
            result = self._complete_once(messages)  # type: ignore[attr-defined]
            if result.text.strip():
                return result
        raise LLMError(f"{self.model_name} returned an empty reply")

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        for _ in range(self.attempts):
            got = False
            for piece in self._stream_once(messages):  # type: ignore[attr-defined]
                got = True
                yield piece
            if got:
                return
        raise LLMError(f"{self.model_name} returned an empty reply")


class GroqClient(_RetryEmpty):
    URL = "https://api.groq.com/openai/v1/chat/completions"

    def __init__(self, api_key: str, model: str, timeout: float, transport=None):
        self.model_name = f"groq/{model}"
        self._model = model
        self._headers = {"Authorization": f"Bearer {api_key}"}
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def _body(self, messages: list[ChatMessage], stream: bool) -> dict:
        return {
            "model": self._model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "temperature": 0.1,
            "stream": stream,
        }

    def _complete_once(self, messages: list[ChatMessage]) -> LLMResult:
        try:
            resp = self._client.post(
                self.URL, headers=self._headers, json=self._body(messages, False)
            )
        except httpx.HTTPError as exc:
            raise LLMError(f"groq network error: {type(exc).__name__}") from None
        _raise_for(resp, "groq")
        data = resp.json()
        usage = data.get("usage", {})
        return LLMResult(
            text=data["choices"][0]["message"]["content"] or "",
            model=self.model_name,
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )

    def _stream_once(self, messages: list[ChatMessage]) -> Iterator[str]:
        try:
            with self._client.stream(
                "POST", self.URL, headers=self._headers, json=self._body(messages, True)
            ) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    _raise_for(resp, "groq")
                for line in resp.iter_lines():
                    if not line.startswith("data:"):
                        continue
                    payload = line[5:].strip()
                    if payload == "[DONE]":
                        return
                    delta = json.loads(payload)["choices"][0].get("delta", {}).get("content")
                    if delta:
                        yield delta
        except httpx.HTTPError as exc:
            raise LLMError(f"groq network error: {type(exc).__name__}") from None


class GeminiClient(_RetryEmpty):
    BASE = "https://generativelanguage.googleapis.com/v1beta/models"

    def __init__(self, api_key: str, model: str, timeout: float, transport=None):
        self.model_name = f"gemini/{model}"
        self._model = model
        self._headers = {"x-goog-api-key": api_key}
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def _body(self, messages: list[ChatMessage]) -> dict:
        system = "\n\n".join(m.content for m in messages if m.role == "system")
        contents = [
            {"role": "model" if m.role == "assistant" else "user", "parts": [{"text": m.content}]}
            for m in messages
            if m.role != "system"
        ]
        body: dict = {"contents": contents, "generationConfig": {"temperature": 0.1}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        return body

    @staticmethod
    def _text(data: dict) -> str:
        parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts", [])
        return "".join(p.get("text", "") for p in parts)

    def _complete_once(self, messages: list[ChatMessage]) -> LLMResult:
        url = f"{self.BASE}/{self._model}:generateContent"
        try:
            resp = self._client.post(url, headers=self._headers, json=self._body(messages))
        except httpx.HTTPError as exc:
            raise LLMError(f"gemini network error: {type(exc).__name__}") from None
        _raise_for(resp, "gemini")
        data = resp.json()
        usage = data.get("usageMetadata", {})
        return LLMResult(
            text=self._text(data),
            model=self.model_name,
            input_tokens=usage.get("promptTokenCount"),
            output_tokens=usage.get("candidatesTokenCount"),
        )

    def _stream_once(self, messages: list[ChatMessage]) -> Iterator[str]:
        url = f"{self.BASE}/{self._model}:streamGenerateContent?alt=sse"
        try:
            with self._client.stream(
                "POST", url, headers=self._headers, json=self._body(messages)
            ) as resp:
                if resp.status_code >= 400:
                    resp.read()
                    _raise_for(resp, "gemini")
                for line in resp.iter_lines():
                    if line.startswith("data:"):
                        piece = self._text(json.loads(line[5:].strip()))
                        if piece:
                            yield piece
        except httpx.HTTPError as exc:
            raise LLMError(f"gemini network error: {type(exc).__name__}") from None


class FallbackLLM:
    """Try providers in order. Fails over only if nothing has been streamed yet."""

    def __init__(self, clients: list[LLMClient]):
        self.clients = clients
        self.model_name = clients[0].model_name

    def complete(self, messages: list[ChatMessage]) -> LLMResult:
        last: LLMError | None = None
        for c in self.clients:
            try:
                return c.complete(messages)
            except LLMError as exc:
                last = exc
        raise last or LLMError("no LLM provider configured")

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        last: LLMError | None = None
        for c in self.clients:
            started = False
            try:
                for piece in c.stream(messages):
                    started = True
                    self.model_name = c.model_name
                    yield piece
                return
            except LLMError as exc:
                if started:
                    raise
                last = exc
        raise last or LLMError("no LLM provider configured")


def build_real_llm() -> LLMClient:
    s = get_settings()
    clients: list[LLMClient] = []
    order = ["groq", "gemini"] if s.llm_provider in ("groq", "auto") else ["gemini", "groq"]
    for name in order:
        if name == "groq" and s.groq_api_key:
            clients.append(GroqClient(s.groq_api_key, s.groq_model, s.llm_timeout_s))
        if name == "gemini" and s.google_api_key:
            clients.append(GeminiClient(s.google_api_key, s.gemini_model, s.llm_timeout_s))
    if not clients:
        raise LLMError("No LLM API key is configured (set GROQ_API_KEY and/or GOOGLE_API_KEY).")
    return clients[0] if len(clients) == 1 else FallbackLLM(clients)
