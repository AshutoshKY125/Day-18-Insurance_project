"""Fictional proof documents (PDF) for the sample claims.

Every hospital, garage, police station and person here is invented; numbers are synthetic.
Each document says so in its footer. The documents are text PDFs (like a hospital's
system printout), so the claims service can read them without OCR.
"""

import io
from dataclasses import dataclass
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

FOOTER = "SAMPLE DOCUMENT generated for the InsureWise learning project. Not a real record."
_STYLES = getSampleStyleSheet()


@dataclass(frozen=True)
class LineItem:
    label: str
    amount_rupees: float


def rupees(value: float) -> str:
    return f"Rs. {value:,.2f}"


def day(value: date) -> str:
    return value.strftime("%d-%m-%Y")


def _p(text: str, style: str = "BodyText") -> Paragraph:
    return Paragraph(escape(text), _STYLES[style])


def _table(rows: list[list[str]], widths: tuple[float, ...] = (55, 115), header: bool = False):
    t = Table([[_p(c) for c in r] for r in rows], colWidths=[w * mm for w in widths])
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c3ccd6")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef1f4")))
    t.setStyle(TableStyle(style))
    return t


def render(title: str, issuer: str, blocks: list) -> bytes:
    """A one-page document: issuer letterhead, title, content blocks, sample footer."""
    story = [
        _p(issuer, "Heading2"),
        _p(title, "Heading3"),
        Spacer(1, 3 * mm),
        *blocks,
        Spacer(1, 8 * mm),
        _p(FOOTER, "Italic"),
    ]
    buffer = io.BytesIO()
    SimpleDocTemplate(buffer, pagesize=A4, title=title, invariant=True).build(story)
    return buffer.getvalue()


def kv(rows: list[tuple[str, str]]):
    return _table([[k, v] for k, v in rows])


def items_table(items: list[LineItem], total_label: str = "Total") -> list:
    rows = [["Particulars", "Amount"]] + [[i.label, rupees(i.amount_rupees)] for i in items]
    rows.append([total_label, rupees(sum(i.amount_rupees for i in items))])
    return [_table(rows, (120, 50), header=True)]


def para(text: str) -> Paragraph:
    return _p(text)


def heading(text: str) -> Paragraph:
    return _p(text, "Heading4")
