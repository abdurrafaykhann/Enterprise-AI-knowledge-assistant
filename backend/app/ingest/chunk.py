"""Configurable chunking that keeps page numbers, section names and character offsets."""

from bisect import bisect_right
from dataclasses import dataclass

from app.ingest.extract import Page

PAGE_SEPARATOR = "\n\n"
SEPARATORS = ["\n\n", "\n", ". ", "; ", ", ", " "]
STRATEGIES = {"recursive", "fixed"}


@dataclass
class ChunkDraft:
    text: str
    char_start: int
    char_end: int
    page_start: int | None
    page_end: int | None
    section: str | None


@dataclass
class ChunkConfig:
    strategy: str = "recursive"
    size: int = 800
    overlap: int = 120

    def validate(self) -> "ChunkConfig":
        if self.strategy not in STRATEGIES:
            raise ValueError(f"unknown chunk strategy '{self.strategy}'")
        if not 100 <= self.size <= 8000:
            raise ValueError("chunk size must be between 100 and 8000 characters")
        if not 0 <= self.overlap < self.size // 2:
            raise ValueError("chunk overlap must be smaller than half the chunk size")
        return self


def _segments(text: str, start: int, end: int, size: int, level: int = 0) -> list[tuple[int, int]]:
    """Split text[start:end] into spans no longer than `size`, preferring natural boundaries."""
    if end - start <= size:
        return [(start, end)] if end > start else []
    if level >= len(SEPARATORS):  # no boundary left: hard split
        return [(i, min(i + size, end)) for i in range(start, end, size)]
    sep = SEPARATORS[level]
    spans, pos = [], start
    while pos < end:
        idx = text.find(sep, pos, end)
        cut = end if idx == -1 else idx + len(sep)
        spans.append((pos, cut))
        pos = cut
    if len(spans) == 1:
        return _segments(text, start, end, size, level + 1)
    out: list[tuple[int, int]] = []
    for s, e in spans:
        out.extend(_segments(text, s, e, size, level + 1) if e - s > size else [(s, e)])
    return out


def _pack(text: str, segs: list[tuple[int, int]], size: int, overlap: int) -> list[tuple[int, int]]:
    segs = list(segs)
    chunks, i = [], 0
    while i < len(segs):
        j = i + 1
        while j < len(segs) and segs[j][1] - segs[i][0] <= size:
            j += 1
        end = segs[j - 1][1]
        chunks.append((segs[i][0], end))
        if j >= len(segs):
            break
        nxt = j
        while nxt - 1 > i and end - segs[nxt - 1][0] <= overlap:
            nxt -= 1
        if nxt == j and overlap > 0:
            # segments are larger than the overlap: carry the last `overlap` characters,
            # snapped forward to a word boundary, into the next chunk
            tail = end - overlap
            space = text.find(" ", tail, end)
            tail = space + 1 if space != -1 else tail
            if segs[i][0] < tail < end:
                segs.insert(j, (tail, end))
        i = max(nxt, i + 1) if nxt != j else j
    return chunks


def _fixed(length: int, size: int, overlap: int) -> list[tuple[int, int]]:
    step = size - overlap
    return [(s, min(s + size, length)) for s in range(0, length, step) if s < length]


def chunk_pages(pages: list[Page], config: ChunkConfig) -> list[ChunkDraft]:
    config.validate()
    parts, page_spans, headings, offset = [], [], [], 0
    for page in pages:
        if not page.text:
            continue
        page_spans.append((offset, offset + len(page.text), page.number))
        headings.extend((offset + pos, title) for pos, title in page.headings)
        parts.append(page.text)
        offset += len(page.text) + len(PAGE_SEPARATOR)
    text = PAGE_SEPARATOR.join(parts)
    if not text.strip():
        return []

    if config.strategy == "fixed":
        spans = _fixed(len(text), config.size, config.overlap)
    else:
        spans = _pack(text, _segments(text, 0, len(text), config.size), config.size, config.overlap)

    page_starts = [p[0] for p in page_spans]
    heading_starts = [h[0] for h in headings]
    drafts = []
    for start, end in spans:
        piece = text[start:end]
        stripped = piece.strip()
        if not stripped:
            continue
        start += len(piece) - len(piece.lstrip())
        end = start + len(stripped)
        first = page_spans[max(bisect_right(page_starts, start) - 1, 0)]
        last = page_spans[max(bisect_right(page_starts, max(end - 1, start)) - 1, 0)]
        h = bisect_right(heading_starts, start) - 1
        drafts.append(
            ChunkDraft(
                text=stripped,
                char_start=start,
                char_end=end,
                page_start=first[2],
                page_end=last[2],
                section=headings[h][1] if h >= 0 else None,
            )
        )
    return drafts
