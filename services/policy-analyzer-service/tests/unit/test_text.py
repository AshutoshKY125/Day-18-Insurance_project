import io

import pytest
from pypdf import PdfReader, PdfWriter

from app.engine.text import normalise, read_pdf_pages, segment
from insurewise_common.errors import ValidationFailedError
from tests.conftest import make_pdf

LIMITS = {"max_pages": 5, "max_chars": 100_000}
LONG = "Hospitalisation expenses are covered as per the terms of this policy. " * 5


def _code(data: bytes, **limits) -> str:
    with pytest.raises(ValidationFailedError) as info:
        read_pdf_pages(data, **(LIMITS | limits))
    return info.value.code


def test_reads_text_per_page():
    pages = read_pdf_pages(make_pdf(LONG, pages=2), **LIMITS)
    assert len(pages) == 2
    assert "Hospitalisation" in pages[1]


def test_rejects_non_pdf_even_with_pdf_name():
    assert _code(b"MZ\x90\x00 this is an exe") == "NOT_A_PDF"


def test_rejects_corrupt_pdf():
    assert _code(b"%PDF-1.7\n garbage garbage garbage") == "PDF_UNREADABLE"


def test_rejects_too_many_pages():
    assert _code(make_pdf(LONG, pages=6)) == "PDF_TOO_MANY_PAGES"


def test_rejects_text_explosion():
    assert _code(make_pdf(LONG, pages=3), max_chars=500) == "PDF_TOO_LARGE"


def test_rejects_scanned_like_pdf_without_text():
    assert _code(make_pdf("Hi")) == "PDF_NO_TEXT"


def _encrypt(data: bytes, user_password: str) -> bytes:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(data)))
    writer.encrypt(user_password=user_password, owner_password="owner-secret")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_password_protected_pdf_is_rejected():
    assert _code(_encrypt(make_pdf(LONG), "user-secret")) == "PDF_ENCRYPTED"


def test_owner_password_only_pdf_is_readable():
    pages = read_pdf_pages(_encrypt(make_pdf(LONG), ""), **LIMITS)
    assert "Hospitalisation" in pages[0]


def test_normalise():
    assert normalise("hospital-\nisation") == "hospitalisation"
    rupee, en_dash, nbsp = chr(0x20B9), chr(0x2013), chr(0x00A0)
    left_q, right_q = chr(0x201C), chr(0x201D)
    assert normalise(f"{rupee}500 {en_dash} {left_q}quoted{right_q}") == 'Rs. 500 - "quoted"'
    assert normalise(f"a{nbsp} \t b") == "a b"


def test_segment_tracks_pages_sections_and_sentences():
    pages = [
        "SECTION 4 - WAITING PERIODS\nThe first sentence is here. The cap is Rs. 40,000 per\neye.",
        "GENERAL CONDITIONS\nCover ends on expiry; Renewal is optional.",
    ]
    text = segment(pages)
    texts = [s.text for s in text.sentences]
    # Headings are kept as text too (they may be a clause's first line).
    assert texts[0] == "SECTION 4 - WAITING PERIODS The first sentence is here."
    assert texts[1] == "The cap is Rs. 40,000 per eye."  # no split after "Rs."
    assert text.sentences[1].section == "SECTION 4 - WAITING PERIODS"
    assert text.sentences[1].page == 1
    assert text.sentences[-1].page == 2
    assert text.sentences[-1].section == "GENERAL CONDITIONS"
    assert text.sentences[-1].text == "Renewal is optional."
    assert text.page_count == 2
