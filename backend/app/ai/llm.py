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
    """Scripted offline model for tests. Returns queued replies, records every call."""

    replies: list[str] = field(default_factory=lambda: ["fake reply"])
    model_name: str = "fake-llm"
    calls: list[list[ChatMessage]] = field(default_factory=list)

    def _next(self) -> str:
        return self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]

    def complete(self, messages: list[ChatMessage]) -> LLMResult:
        self.calls.append(messages)
        return LLMResult(text=self._next(), model=self.model_name)

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        self.calls.append(messages)
        for word in self._next().split(" "):
            yield word + " "


def build_llm() -> LLMClient:
    provider = get_settings().llm_provider
    if provider == "fake":
        return FakeLLM()
    raise NotImplementedError(f"LLM provider '{provider}' arrives in Phase 5 (needs an API key)")
