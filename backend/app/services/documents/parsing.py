"""Upload validation and text extraction for PDF and DOCX.

Type is decided by file *content* (magic bytes and container structure), never by the
filename or the browser-supplied Content-Type.

Parsers are permissively licensed: pypdf (BSD) and python-docx (MIT). PyMuPDF was
not used because it is AGPL-3.0 (see docs/DECISIONS.md D14).
"""

import io
import logging
import re
import zipfile
from dataclasses import dataclass

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger(__name__)

MAX_PDF_PAGES = 30
MAX_TEXT_CHARS = 200_000
# Zip-bomb guards for DOCX (a zip container).
MAX_DOCX_UNCOMPRESSED = 50 * 1024 * 1024
MAX_DOCX_ENTRIES = 2_000


class UnsupportedFileError(ValueError):
    """Message is safe to show to the user."""


@dataclass(frozen=True)
class FileType:
    extension: str
    content_type: str


PDF = FileType("pdf", "application/pdf")
DOCX = FileType("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def detect_type(data: bytes) -> FileType:
    if data.startswith(b"%PDF-"):
        return PDF
    if data.startswith(b"PK\x03\x04"):
        _validate_docx_container(data)
        return DOCX
    raise UnsupportedFileError("Only PDF and Word (.docx) files are supported.")


def _validate_docx_container(data: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            infos = zf.infolist()
            names = {i.filename for i in infos}
            if (
                len(infos) > MAX_DOCX_ENTRIES
                or sum(i.file_size for i in infos) > MAX_DOCX_UNCOMPRESSED
            ):
                raise UnsupportedFileError("This file is too large when unpacked.")
            if "word/document.xml" not in names:
                raise UnsupportedFileError("Only PDF and Word (.docx) files are supported.")
            content_types = zf.read("[Content_Types].xml").decode("utf-8", "replace")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise UnsupportedFileError("This Word file looks damaged.") from exc
    if "word/vbaProject.bin" in names or "macroEnabled" in content_types:
        raise UnsupportedFileError("Word files with macros (.docm) aren't accepted.")


def extract_text(data: bytes, file_type: FileType) -> str:
    text = _pdf_text(data) if file_type is PDF else _docx_text(data)
    # Normalize whitespace per line, drop empty runs, cap the size.
    lines = [re.sub(r"[ \t ]+", " ", ln).strip() for ln in text.splitlines()]
    cleaned = "\n".join(ln for ln in lines if ln)
    return cleaned[:MAX_TEXT_CHARS]


def _pdf_text(data: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise UnsupportedFileError("Password-protected PDFs aren't supported.")
        pages = reader.pages[:MAX_PDF_PAGES]
        return "\n".join(page.extract_text() or "" for page in pages)
    except UnsupportedFileError:
        raise
    except (PdfReadError, ValueError, KeyError, TypeError) as exc:
        logger.info("pdf parse failed: %s", type(exc).__name__)
        raise UnsupportedFileError("We couldn't read this PDF.") from exc


def _docx_text(data: bytes) -> str:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:  # python-docx raises a variety of types on bad input
        logger.info("docx parse failed: %s", type(exc).__name__)
        raise UnsupportedFileError("We couldn't read this Word file.") from exc
    parts = [p.text for p in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)


def sanitize_filename(name: str | None) -> str:
    """Display-only name: strip directories and control characters, bound the length."""
    base = re.split(r"[\\/]", name or "")[-1]
    base = re.sub(r"[\x00-\x1f\x7f]", "", base).strip()
    return (base or "document")[:200]
