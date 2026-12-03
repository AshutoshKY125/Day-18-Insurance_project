"""Proof documents: validate, read the text, store the file.

The text of every page is kept in the database (it is what the model reads and what its
citations are checked against). The file itself goes to blob storage so the claims officer
can open the original.
"""

import hashlib
import io
import logging
import re

from pypdf import PdfReader

from insurewise_common.errors import (
    DependencyUnavailableError,
    PayloadTooLargeError,
    ValidationFailedError,
)

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
PDF_CONTENT_TYPE = "application/pdf"
MIN_USEFUL_CHARS = 40
_UNSAFE_NAME = re.compile(r"[^\w .()-]")


def _reject(message: str, code: str) -> ValidationFailedError:
    return ValidationFailedError(message, code=code)


def safe_file_name(raw: str | None) -> str:
    """Display name only (never used to write files): no path, no odd characters."""
    name = (raw or "").replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_NAME.sub("_", name).strip(" .") or "document.pdf"
    return name[:120]


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def check_size(data: bytes, max_bytes: int) -> None:
    if len(data) > max_bytes:
        raise PayloadTooLargeError(
            f"Each document can be at most {max_bytes // (1024 * 1024)} MB.",
            details={"max_bytes": max_bytes},
        )


def read_pages(data: bytes, *, max_pages: int) -> list[str]:
    """Text of each page, or a 422 that tells the customer what is wrong with the file."""
    if not data.startswith(PDF_MAGIC):
        raise _reject("This file is not a PDF.", "NOT_A_PDF")
    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            raise _reject(
                "This PDF is password-protected. Remove the password first.", "PDF_ENCRYPTED"
            )
        if len(reader.pages) > max_pages:
            raise _reject(f"A document can have at most {max_pages} pages.", "PDF_TOO_MANY_PAGES")
        pages = [(page.extract_text() or "").strip() for page in reader.pages]
    except ValidationFailedError:
        raise
    except Exception as exc:  # pypdf raises many types for malformed (untrusted) input
        logger.info("pdf parse failed", extra={"error": type(exc).__name__})
        raise _reject("We could not read this PDF. It may be damaged.", "PDF_UNREADABLE") from exc
    if sum(len(p) for p in pages) < MIN_USEFUL_CHARS:
        raise _reject(
            "This PDF has no readable text (probably a scan). Please upload a text PDF; "
            "text recognition (OCR) is not supported yet.",
            "PDF_NO_TEXT",
        )
    return pages


def storage_unavailable() -> DependencyUnavailableError:
    return DependencyUnavailableError(
        "Document storage is unavailable. Please try again shortly.", code="STORAGE_UNAVAILABLE"
    )
