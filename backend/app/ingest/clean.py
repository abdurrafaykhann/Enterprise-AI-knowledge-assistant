"""Text cleaning and prompt-injection flagging.

Flagging never removes text: the content stays searchable and verifiable, but chunks that look
like instructions to an AI are marked so Phase 5 can treat them with extra suspicion.
"""

import re
from collections import Counter

from app.ingest.extract import Page

_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYPHEN_BREAK = re.compile(r"(\w)-\n(?=[a-z])")
_SPACES = re.compile(r"[ \t ]+")
_BLANKS = re.compile(r"\n{3,}")
MIN_LINES_FOR_EDGE_STRIP = 6  # shorter pages: edge lines may be real content

INJECTION_PATTERNS = [
    r"ignore\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier)\s+(instructions|prompts?|rules)",
    r"disregard\s+(all\s+|any\s+|the\s+)?(previous|prior|above|earlier|system)",
    r"forget\s+(everything|all)\s+(you|above|previous)",
    r"(reveal|print|show|repeat)\s+(your|the)\s+(system\s+)?(prompt|instructions)",
    r"you\s+are\s+now\s+(a|an|in)\b",
    r"new\s+instructions?\s*:",
    r"\bsystem\s*prompt\b",
    r"<\|?(im_start|im_end|system)\|?>",
    r"\[/?INST\]",
    r"(do\s+not|don't)\s+(tell|inform|mention\s+to)\s+the\s+user",
    r"override\s+(your|the|all)\s+(safety|rules|instructions|guidelines)",
]
_INJECTION = re.compile("|".join(INJECTION_PATTERNS), re.IGNORECASE)


def looks_like_injection(text: str) -> bool:
    return _INJECTION.search(text) is not None


def _normalise(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL.sub("", text)
    text = _HYPHEN_BREAK.sub(r"\1", text)
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANKS.sub("\n\n", text).strip()


def _signature(line: str) -> str:
    return re.sub(r"\d+", "#", line.strip().lower())


def _strip_repeated_edges(texts: list[str]) -> list[str]:
    """Remove running headers/footers: short edge lines that recur on most pages."""
    if len(texts) < 3:
        return texts
    edge_counts: Counter[str] = Counter()
    for t in texts:
        lines = [ln for ln in t.split("\n") if ln.strip()]
        for ln in set(lines[:2] + lines[-2:]):
            if len(ln) <= 120:
                edge_counts[_signature(ln)] += 1
    threshold = max(3, int(len(texts) * 0.6))
    repeated = {sig for sig, n in edge_counts.items() if n >= threshold}
    if not repeated:
        return texts
    out = []
    for t in texts:
        lines = t.split("\n")
        non_empty = [i for i, ln in enumerate(lines) if ln.strip()]
        if len(non_empty) < MIN_LINES_FOR_EDGE_STRIP:
            out.append(t)  # too short to tell edges from content: never strip
            continue
        drop = {i for i in non_empty[:2] + non_empty[-2:] if _signature(lines[i]) in repeated}
        out.append("\n".join(ln for i, ln in enumerate(lines) if i not in drop).strip())
    return out


def clean_pages(pages: list[Page]) -> list[Page]:
    texts = [_normalise(p.text) for p in pages]
    if all(p.number is not None for p in pages):
        texts = _strip_repeated_edges(texts)
    cleaned = []
    for page, text in zip(pages, texts, strict=True):
        # cleaning shifts offsets, so relocate each heading by searching for its text
        headings, cursor = [], 0
        for _, title in page.headings:
            pos = text.find(title, cursor)
            if pos >= 0:
                headings.append((pos, title))
                cursor = pos + len(title)
        cleaned.append(Page(number=page.number, text=text, headings=headings))
    return cleaned
