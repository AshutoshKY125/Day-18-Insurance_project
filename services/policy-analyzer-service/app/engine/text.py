"""Step 1 and 2: read a PDF safely, then turn its text into sentences that know their page
and section.

An uploaded PDF is **untrusted input**. A malicious or broken file can be huge,
password-protected, have thousands of pages, expand into gigabytes of text (a
"decompression bomb"), or crash the parser. Every limit below exists for one of these cases.
"""

import io
import logging
import re
from dataclasses import dataclass

from pypdf import PdfReader

from insurewise_common.errors import ValidationFailedError

logger = logging.getLogger(__name__)

PDF_MAGIC = b"%PDF-"
MIN_USEFUL_CHARS = 200


@dataclass(frozen=True, slots=True)
class Sentence:
    text: str
    page: int  # 1-based, as people count pages
    section: str  # nearest heading above the sentence ("" if none yet)


@dataclass(frozen=True, slots=True)
class PolicyText:
    pages: list[str]
    sentences: list[Sentence]

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def full_text(self) -> str:
        return " ".join(s.text for s in self.sentences)


def _reject(message: str, code: str, **details) -> ValidationFailedError:
    return ValidationFailedError(message, code=code, details=details)


def read_pdf_pages(data: bytes, *, max_pages: int, max_chars: int) -> list[str]:
    """Return the raw text of every page, or raise a 422 explaining what is wrong."""
    # Check the "magic bytes" ourselves. The file name and the browser's Content-Type are
    # chosen by the client and prove nothing.
    if not data.startswith(PDF_MAGIC):
        raise _reject("This file is not a PDF.", "NOT_A_PDF")

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted and not reader.decrypt(""):
            # decrypt("") opens PDFs that only have an *owner* password (print/copy
            # restrictions). A *user* password means we cannot read it at all.
            raise _reject(
                "This PDF is password-protected. Remove the password and upload it again.",
                "PDF_ENCRYPTED",
            )
        page_count = len(reader.pages)
        if page_count > max_pages:
            raise _reject(
                f"This PDF has {page_count} pages; the limit is {max_pages}.",
                "PDF_TOO_MANY_PAGES",
                max_pages=max_pages,
            )
        pages: list[str] = []
        total = 0
        for page in reader.pages:
            text = page.extract_text() or ""
            total += len(text)
            if total > max_chars:
                raise _reject("This PDF contains too much text to analyse.", "PDF_TOO_LARGE")
            pages.append(text)
    except ValidationFailedError:
        raise
    except Exception as exc:
        # pypdf raises many different exception types for malformed files. Any failure
        # to parse untrusted input is the uploader's problem (422), not a server bug (500).
        logger.info("pdf parse failed", extra={"error": type(exc).__name__})
        raise _reject("We could not read this PDF. It may be damaged.", "PDF_UNREADABLE") from exc

    if sum(len(p.strip()) for p in pages) < MIN_USEFUL_CHARS:
        raise _reject(
            "This PDF has no readable text. It is probably a scanned image; "
            "text recognition (OCR) is not supported yet.",
            "PDF_NO_TEXT",
        )
    return pages


# ---------------------------------------------------------------------- normalisation
# Written as chr(code point) on purpose: the literal characters are invisible or look
# identical to ASCII ones, so a reader could not tell what each line replaces.
_REPLACEMENTS = {
    chr(0x00A0): " ",  # non-breaking space
    chr(0x2010): "-",  # hyphen
    chr(0x2011): "-",  # non-breaking hyphen
    chr(0x2013): "-",  # en dash
    chr(0x2014): "-",  # em dash
    chr(0x2018): "'",  # left single quotation mark
    chr(0x2019): "'",  # right single quotation mark
    chr(0x201C): '"',  # left double quotation mark
    chr(0x201D): '"',  # right double quotation mark
    chr(0x20B9): "Rs. ",  # rupee sign: unify with "Rs." so one pattern handles both
}
_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t]+")


def normalise(text: str) -> str:
    """Make text uniform before matching: one kind of dash/quote/space, no broken words."""
    for old, new in _REPLACEMENTS.items():
        text = text.replace(old, new)
    text = _HYPHEN_BREAK.sub(r"\1\2", text)  # "hospital-\nisation" -> "hospitalisation"
    return _SPACES.sub(" ", text)


# ------------------------------------------------------------------------ segmentation
_HEADING = re.compile(
    r"^(?:(?:SECTION|PART|CHAPTER)\s+[\w.]+.*"  # SECTION 4 - WAITING PERIODS
    r"|\d+(?:\.\d+)*\.?\s+[A-Z][A-Za-z ,&/()-]{2,70}"  # 4.2 Waiting Periods
    r"|[A-Z][A-Z ,&/()-]{5,80})$"  # GENERAL CONDITIONS
)
# A sentence ends at . ; or : followed by whitespace and an upper-case letter, "(" or a
# quote. Abbreviations that end in a dot ("Rs. Ten", "No. Claim", "i.e. The") must not end
# a sentence, so splits directly after them are excluded with negative lookbehinds.
_SENTENCE_END = re.compile(r"(?<!\bRs\.)(?<!\bNo\.)(?<!i\.e\.)(?<=[.;:])\s+(?=[A-Z(\"])")


def _is_heading(line: str) -> bool:
    return len(line) <= 90 and not line.endswith((".", ",", ";")) and bool(_HEADING.match(line))


def _split_paragraph(lines: list[str], page: int, section: str) -> list[Sentence]:
    """Join a paragraph's wrapped lines and cut it into sentences."""
    pieces = _SENTENCE_END.split(" ".join(lines))
    return [Sentence(p.strip(), page, section) for p in pieces if len(p.strip()) >= 3]


def segment(pages: list[str]) -> PolicyText:
    """Pages -> sentences, each tagged with its page number and current section heading.

    Lines are collected into a paragraph until a blank line or a heading, then the
    paragraph is split into sentences. The section is remembered ACROSS pages, because a
    section often continues on the next page.
    """
    sentences: list[Sentence] = []
    section = ""
    for page_number, raw in enumerate(pages, start=1):
        paragraph: list[str] = []
        for line in normalise(raw).splitlines():
            line = line.strip()
            if line and not _is_heading(line):
                paragraph.append(line)
                continue
            # A blank line or a heading ends the current paragraph.
            sentences += _split_paragraph(paragraph, page_number, section)
            paragraph = []
            if line:  # a heading
                section = line
                # Keep the heading text too: a wrapped first line of a numbered clause
                # ("4.1 Expenses related to the") can look exactly like a heading, and
                # dropping it would cut the clause in half.
                paragraph = [line]
        sentences += _split_paragraph(paragraph, page_number, section)
    return PolicyText(pages=pages, sentences=sentences)
