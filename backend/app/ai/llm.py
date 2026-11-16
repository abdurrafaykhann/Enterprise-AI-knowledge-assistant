"""LLM interface. Real providers are added in Phase 5; this phase ships the contract and the fake."""

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Protocol

from app.core.config import get_settings


@dataclass
class ChatMessage:
    role: str  # system | user | assistant
    content: str


@dataclass
class LLMResult:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None


class LLMError(Exception):
    """Raised for provider failures (rate limit, auth, network) so callers can fail over."""


class LLMClient(Protocol):
    model_name: str

    def complete(self, messages: list[ChatMessage]) -> LLMResult: ...
    def stream(self, messages: list[ChatMessage]) -> Iterator[str]: ...


@dataclass
class FakeLLM:
    """Scripted offline model for tests.

    Each reply may be a string, an Exception (raised), or a callable(messages) -> str so a test
    can build an answer from what the model was actually shown. Every call is recorded.
    """

    replies: list = field(default_factory=lambda: ["fake reply"])
    model_name: str = "fake-llm"
    calls: list[list[ChatMessage]] = field(default_factory=list)

    def _next(self, messages: list[ChatMessage]) -> str:
        item = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(item, Exception):
            raise item
        return item(messages) if callable(item) else item

    def complete(self, messages: list[ChatMessage]) -> LLMResult:
        self.calls.append(messages)
        return LLMResult(text=self._next(messages), model=self.model_name)

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        self.calls.append(messages)
        for word in self._next(messages).split(" "):
            yield word + " "


def build_llm() -> LLMClient:
    """fake: tests. groq/gemini/auto: real providers if their key is set.
    Without any key, auto falls back to the offline extractive answerer."""
    settings = get_settings()
    if settings.llm_provider == "fake":
        return FakeLLM()
    if settings.llm_provider == "extractive" or not (
        settings.groq_api_key or settings.google_api_key
    ):
        from app.ai.extractive import ExtractiveLLM

        return ExtractiveLLM()
    from app.ai.providers import build_real_llm  # lazy: keeps httpx out of the offline path

    return build_real_llm()


def llm_mode() -> str:
    settings = get_settings()
    if settings.llm_provider == "fake":
        return "fake"
    if settings.llm_provider == "extractive" or not (
        settings.groq_api_key or settings.google_api_key
    ):
        return "extractive"
    return "live"
