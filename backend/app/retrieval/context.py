"""Context construction: filter, dedupe, order, number and budget the retrieved chunks."""

import re
from dataclasses import dataclass, field

from app.retrieval.search import SearchHit

_WORD = re.compile(r"[a-z0-9]+")


@dataclass
class ContextSource:
    id: int  # the [n] the model must cite
    hit: SearchHit


@dataclass
class ContextBundle:
    sources: list[ContextSource] = field(default_factory=list)
    excluded_flagged: int = 0
    dropped_duplicates: int = 0
    dropped_budget: int = 0


def _tokens(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def _near_duplicate(a: set[str], b: set[str], threshold: float = 0.9) -> bool:
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold


def build_context(
    hits: list[SearchHit], char_budget: int, exclude_flagged: bool = True
) -> ContextBundle:
    bundle = ContextBundle()
    kept: list[SearchHit] = []
    token_sets: list[set[str]] = []
    for hit in hits:  # hits arrive best-first
        if exclude_flagged and hit.flagged_injection:
            bundle.excluded_flagged += 1
            continue
        toks = _tokens(hit.text)
        if any(_near_duplicate(toks, other) for other in token_sets):
            bundle.dropped_duplicates += 1
            continue
        kept.append(hit)
        token_sets.append(toks)

    # enforce the budget by dropping the least relevant chunks first
    while kept and sum(len(h.text) for h in kept) > char_budget:
        worst = min(kept, key=lambda h: h.rrf_score)
        kept.remove(worst)
        bundle.dropped_budget += 1

    # present in reading order: by document, then position in the document
    kept.sort(key=lambda h: (str(h.document_id), h.ordinal))
    bundle.sources = [ContextSource(id=i + 1, hit=h) for i, h in enumerate(kept)]
    return bundle
