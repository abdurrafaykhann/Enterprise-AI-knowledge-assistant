"""Text extraction. Returns pages with their real page numbers where the format has them.

PDF: true page numbers. DOCX/TXT/MD/CSV: no pages, so `number` is None and DOCX headings
provide section names for citations instead.
"""

import io
from dataclasses import dataclass, field

from app.ingest.detect import CSV, DOCX, MD, PDF, TXT
from app.ingest.errors import CorruptFile, EncryptedFile, NoExtractableText


@dataclass
class Page:
    number: int | None
    text: str
    # (char offset within this page's text, heading text) in document order
    headings: list[tuple[int, str]] = field(default_factory=list)


def extract(mime: str, data: bytes) -> list[Page]:
    if mime == PDF:
        pages = _pdf(data)
    elif mime == DOCX:
        pages = _docx(data)
    elif mime in (TXT, MD, CSV):
        pages = _text(data, markdown=mime == MD)
    else:  # defensive: detect_mime should have rejected it already
        raise CorruptFile(f"No extractor for {mime}")
    if not any(p.text.strip() for p in pages):
        raise NoExtractableText(
            "No extractable text was found. The file may be a scan or image-only document; "
            "OCR is not supported."
        )
    return pages


def _pdf(data: bytes) -> list[Page]:
    import pypdfium2 as pdfium
    from pypdfium2 import PdfiumError

    try:
        pdf = pdfium.PdfDocument(data)
    except PdfiumError as exc:
        text = str(exc).lower()
        if "password" in text:
            raise EncryptedFile("The PDF is password-protected.") from exc
        raise CorruptFile("The PDF could not be read; it may be damaged.") from exc
    try:
        pages = []
        for i in range(len(pdf)):
            page = pdf[i]
            try:
                textpage = page.get_textpage()
                pages.append(Page(number=i + 1, text=textpage.get_text_bounded() or ""))
                textpage.close()
            finally:
                page.close()
        return pages
    except PdfiumError as exc:
        raise CorruptFile("The PDF contains unreadable pages.") from exc
    finally:
        pdf.close()


def _docx(data: bytes) -> list[Page]:
    import docx
    from docx.opc.exceptions import PackageNotFoundError

    try:
        document = docx.Document(io.BytesIO(data))
    except (PackageNotFoundError, KeyError, ValueError) as exc:
        raise CorruptFile("The Word document could not be read.") from exc
    parts: list[str] = []
    headings: list[tuple[int, str]] = []
    offset = 0
    for para in document.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        style = (para.style.name or "") if para.style is not None else ""
        if style.lower().startswith(("heading", "title")):
            headings.append((offset, text))
        parts.append(text)
        offset += len(text) + 2  # "\n\n" separator
    for table in document.tables:
        for row in table.rows:
            cells = [c.text.strip() for c in row.cells if c.text.strip()]
            if cells:
                line = " | ".join(cells)
                parts.append(line)
                offset += len(line) + 2
    return [Page(number=None, text="\n\n".join(parts), headings=headings)]


def _text(data: bytes, markdown: bool) -> list[Page]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    headings: list[tuple[int, str]] = []
    if markdown:
        offset = 0
        for line in text.splitlines(keepends=True):
            stripped = line.lstrip()
            if stripped.startswith("#"):
                title = stripped.lstrip("#").strip()
                if title:
                    headings.append((offset, title))
            offset += len(line)
    return [Page(number=None, text=text, headings=headings)]
