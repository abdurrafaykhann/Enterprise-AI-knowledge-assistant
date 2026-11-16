"""Offline extractive "LLM": answers by quoting the best-matching sentences from the sources.

Used when no Groq/Gemini key is configured so the whole product still runs end to end. It is NOT
generative: it cannot paraphrase, compare or reason, and it never says anything that is not a
verbatim sentence from a retrieved source. The UI labels this mode clearly.
"""

import re
from collections.abc import Iterator

from app.ai.llm import ChatMessage, LLMResult
from app.retrieval.prompts import NOT_FOUND_TOKEN, REWRITE_PROMPT

STOP = set(
    "a an the and or of to in on for with is are was were be been do does did can could should "
    "would will i we you my our your what which who whom how many much when where why this that "
    "these those at by from as it its if about any there their them they me us not no yes get got "
    "have has had need needs".split()
)
_SOURCE = re.compile(r'<source id="(\d+)"[^>]*>\n(.*?)\n</source>', re.S)
_WORD = re.compile(r"[a-z0-9]+")


def _stem(word: str) -> str:
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def _terms(text: str) -> set[str]:
    return {_stem(w) for w in _WORD.findall(text.lower()) if w not in STOP and len(w) > 1}


def _unescape(text: str) -> str:
    return text.replace("&quot;", '"').replace("&lt;", "<")


def _looks_like_heading(line: str, nxt: str | None) -> bool:
    return len(line) <= 40 and line[-1] not in ".!?:;," and (nxt is None or nxt[:1].isupper())


def _sentences(text: str) -> list[str]:
    """Rebuild sentences that PDF layout broke across lines, keeping real headings separate."""
    lines = [ln.strip().lstrip("#").strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if ln]
    blocks: list[str] = []
    buf: list[str] = []
    for i, line in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else None
        if _looks_like_heading(line, nxt):
            if buf:
                blocks.append(" ".join(buf))
                buf = []
            blocks.append(line)
        else:
            buf.append(line)
            if line[-1] in ".!?":
                blocks.append(" ".join(buf))
                buf = []
    if buf:
        blocks.append(" ".join(buf))
    out = []
    for block in blocks:
        out.extend(
            s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", block) if len(s.strip()) >= 15
        )
    return out


class ExtractiveLLM:
    model_name = "offline-extractive"

    def _answer(self, messages: list[ChatMessage]) -> str:
        user = messages[-1].content
        sources = {int(i): _unescape(t) for i, t in _SOURCE.findall(user)}
        question = user.rsplit("Question:", 1)[-1].strip()
        q_terms = _terms(question)
        if not sources or not q_terms:
            return NOT_FOUND_TOKEN
        scored: list[tuple[float, int, str]] = []
        for sid, text in sources.items():
            for sent in _sentences(text):
                shared = q_terms & _terms(sent)
                if not shared:
                    continue
                score = len(shared) / len(q_terms)
                if len(shared) >= min(2, len(q_terms)):
                    scored.append((score, sid, sent))
        if not scored:
            return NOT_FOUND_TOKEN
        scored.sort(key=lambda t: t[0], reverse=True)
        best = scored[0][0]
        if best < 0.34:
            return NOT_FOUND_TOKEN
        chosen, seen = [], set()
        for score, sid, sent in scored:
            if score >= best * 0.6 and sent not in seen and len(chosen) < 3:
                chosen.append((sid, sent))
                seen.add(sent)
        chosen.sort(key=lambda t: t[0])
        return "\n".join(f"{sent} [{sid}]" for sid, sent in chosen)

    def complete(self, messages: list[ChatMessage]) -> LLMResult:
        if messages and messages[0].content == REWRITE_PROMPT:
            # no model to resolve references: use the question as asked
            question = messages[-1].content.rsplit("Last question:", 1)[-1].strip()
            return LLMResult(text=question, model=self.model_name)
        return LLMResult(text=self._answer(messages), model=self.model_name)

    def stream(self, messages: list[ChatMessage]) -> Iterator[str]:
        for word in self._answer(messages).split(" "):
            yield word + " "
