"""Read a resume / CV from PDF, DOCX or plain text into a string."""

from __future__ import annotations

import io
import re

MAX_BYTES = 5 * 1024 * 1024
MAX_CHARS = 60_000
SUPPORTED = (".pdf", ".docx", ".txt", ".md")


class ResumeError(ValueError):
    """Raised for unreadable or unsupported resume input (message is user-facing)."""


def _clean(text: str) -> str:
    text = text.replace("\x00", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()[:MAX_CHARS]


def _pdf(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ResumeError("This PDF is password-protected. Export an unlocked copy and try again.")
        return "\n".join((page.extract_text() or "") for page in reader.pages[:20])
    except PdfReadError as exc:
        raise ResumeError("That PDF could not be read.") from exc


def _docx(data: bytes) -> str:
    import zipfile

    from docx import Document

    try:
        doc = Document(io.BytesIO(data))
    except (zipfile.BadZipFile, KeyError, ValueError) as exc:
        raise ResumeError("That DOCX file could not be read.") from exc
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def read_resume(filename: str, data: bytes) -> str:
    """Extract text from an uploaded file. Raises :class:`ResumeError` with a friendly message."""
    if len(data) > MAX_BYTES:
        raise ResumeError("The file is larger than 5 MB.")
    if not data:
        raise ResumeError("The uploaded file is empty.")
    name = (filename or "").lower()
    if name.endswith(".pdf") or data[:5] == b"%PDF-":
        text = _pdf(data)
    elif name.endswith(".docx"):
        text = _docx(data)
    elif name.endswith((".txt", ".md")) or not name:
        text = data.decode("utf-8", errors="replace")
    else:
        raise ResumeError("Unsupported file type. Upload a PDF, DOCX or TXT file.")
    text = _clean(text)
    if len(text) < 40:
        raise ResumeError("Very little text was found. If this is a scanned PDF, paste your resume text instead.")
    return text


def clean_pasted(text: str) -> str:
    text = _clean(text or "")
    if len(text) < 40:
        raise ResumeError("Paste at least a few lines about your experience and skills.")
    return text
