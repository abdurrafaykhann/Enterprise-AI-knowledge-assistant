"""Content-based file type detection. The filename extension is never trusted on its own."""

import io
import zipfile
from pathlib import PurePath

from app.ingest.errors import EmptyFile, UnsupportedFileType

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
TXT = "text/plain"
MD = "text/markdown"
CSV = "text/csv"

TEXT_EXTENSIONS = {".txt": TXT, ".md": MD, ".markdown": MD, ".csv": CSV}


def sanitize_filename(name: str) -> str:
    """Keep only the base name, strip control characters, cap the length."""
    base = PurePath(name.replace("\\", "/")).name
    base = "".join(ch for ch in base if ch.isprintable() and ch not in '<>:"|?*').strip(". ")
    return (base or "upload")[:200]


def detect_mime(filename: str, data: bytes) -> str:
    if not data:
        raise EmptyFile("The file is empty.")
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                if "word/document.xml" in zf.namelist():
                    return DOCX
        except zipfile.BadZipFile:
            pass
        raise UnsupportedFileType(
            "This ZIP-based file is not a Word document. Only PDF, DOCX, TXT, MD and CSV are supported."
        )
    ext = PurePath(filename).suffix.lower()
    if ext in TEXT_EXTENSIONS and _looks_like_text(data):
        return TEXT_EXTENSIONS[ext]
    raise UnsupportedFileType(
        "Unsupported file type. Only PDF, DOCX, TXT, MD and CSV files are supported."
    )


def _looks_like_text(data: bytes) -> bool:
    sample = data[:8192]
    if b"\x00" in sample:
        return False
    try:
        sample.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # tolerate a multibyte character cut at the sample boundary
        try:
            sample[:-3].decode("utf-8")
            return True
        except UnicodeDecodeError:
            return False
