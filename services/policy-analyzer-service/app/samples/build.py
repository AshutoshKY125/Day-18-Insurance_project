"""Build the synthetic policy PDFs and their answer keys.

Usage (from services/policy-analyzer-service):
    .\\.venv\\Scripts\\python.exe -m app.samples.build            # writes data/sample-policies
    .\\.venv\\Scripts\\python.exe -m app.samples.build --out C:\\tmp\\pdfs

Each sample ``NAME.pdf`` gets ``NAME.expected.json``: the clauses really present (with
their values) and the expected clauses deliberately left out. Tests and
``app.samples.evaluate`` compare the engine's output with these answer keys.
"""

import argparse
import io
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

from app.config import SAMPLE_PDF_DIR
from app.engine.rules import RULES_BY_ID
from app.samples.wording import (
    ADVERSE,
    BOILERPLATE,
    CLAUSE_SECTION,
    DISTRACTORS,
    FAVOURABLE,
)

SECTIONS = {
    1: "PREAMBLE",
    2: "DEFINITIONS",
    3: "COVERAGE AND LIMITS",
    4: "WAITING PERIODS",
    5: "EXCLUSIONS",
    6: "CLAIMS PROCEDURE",
    7: "GENERAL CONDITIONS",
}

# What each placeholder means for the answer key: (placeholder, value kind).
_VALUE_FIELDS = {
    "days": "days",
    "months": "months",
    "hours": "hours",
    "pct": "percent",
    "amount": "rupees",
    "age": "age",
    "count": "count",
}


@dataclass(frozen=True)
class Clause:
    """One clause in a sample. ``values`` fill the phrasing; ``favourable`` picks the
    customer-friendly wording; ``variant`` picks a phrasing (default: random)."""

    rule_id: str
    values: dict[str, Any] = field(default_factory=dict)
    favourable: bool = False
    variant: int | None = None


@dataclass(frozen=True)
class SampleSpec:
    name: str
    policy_type: str
    insurer: str
    product: str
    clauses: tuple[Clause, ...]
    distractor: bool = False


def _num(value: Any) -> float:
    """'thirty six (36)' -> 36 ; '3,00,000' -> 300000 ; 20 -> 20."""
    text = str(value)
    if "(" in text:
        text = text[text.index("(") + 1 : text.index(")")]
    return float(text.replace(",", ""))


SAMPLES: tuple[SampleSpec, ...] = (
    SampleSpec(
        "health_01_comprehensive", "health", "Prithvi General Insurance", "Arogya Secure Plus",
        (
            Clause("initial_waiting_period", {"days": 30}),
            Clause("ped_waiting_period", {"months": "twenty four (24)"}),
            Clause("specific_illness_waiting_period", {"months": 24}),
            Clause("copayment", favourable=True),
            Clause("room_rent_limit", favourable=True),
            Clause("restoration_benefit"),
            Clause("cumulative_bonus", {"pct": 50, "max_pct": 100}),
            Clause("renewal_age_limit", favourable=True),
            Clause("claim_intimation_deadline", {"hours": 24}, variant=0),
            Clause("claim_documents_deadline", {"days": 30}, variant=0),
            Clause("permanent_exclusions"),
            Clause("moratorium_period"),
        ),
        distractor=True,
    ),
    SampleSpec(
        "health_02_budget", "health", "Sahyog General Insurance", "Arogya Basic",
        (
            Clause("initial_waiting_period", {"days": 30}),
            Clause("ped_waiting_period", {"months": 48}),
            Clause("specific_illness_waiting_period", {"months": 24}),
            Clause("copayment", {"pct": 20}),
            Clause("room_rent_limit", {"pct": 1}, variant=0),
            Clause("proportionate_deduction"),
            Clause("disease_sub_limits", {"amount": "40,000"}),
            Clause("claim_intimation_deadline", {"hours": 48}, variant=0),
            Clause("claim_documents_deadline", {"days": 15}, variant=0),
            Clause("permanent_exclusions"),
            Clause("cumulative_bonus", {"pct": 10, "max_pct": 50}),
        ),
    ),
    SampleSpec(
        "health_03_senior", "health", "Sanjeevani Care Health", "Senior Care",
        (
            Clause("initial_waiting_period", {"days": "thirty (30)"}),
            Clause("ped_waiting_period", {"months": "thirty six (36)"}),
            Clause("copayment", {"pct": 30}, variant=1),
            Clause("room_rent_limit", {"pct": 2, "cap": "5,000"}, variant=1),
            Clause("proportionate_deduction"),
            Clause("renewal_age_limit", {"age": 80}),
            Clause("claim_intimation_deadline", {"hours": 24}, variant=0),
            Clause("claim_documents_deadline", {"days": 30}, variant=0),
            Clause("specific_illness_waiting_period", {"months": 24}),
        ),
        distractor=True,
    ),
    SampleSpec(
        "health_04_family", "health", "Arogya Plus Health Insurance", "Family Shield",
        (
            Clause("initial_waiting_period", {"days": 30}),
            Clause("ped_waiting_period", {"months": 36}),
            Clause("maternity_waiting_period", {"months": 48}),
            Clause("specific_illness_waiting_period", {"months": 24}),
            Clause("copayment", favourable=True),
            Clause("room_rent_limit", {"pct": 1}, variant=0),
            Clause("restoration_benefit"),
            Clause("cumulative_bonus", {"pct": 20, "max_pct": 100}),
            Clause("claim_intimation_deadline", {"hours": 24}, variant=0),
            Clause("claim_documents_deadline", {"days": 30}, variant=0),
            Clause("renewal_age_limit", favourable=True),
            Clause("moratorium_period"),
        ),
    ),
    SampleSpec(
        "health_05_topup", "health", "Jeevani Health Insurance", "Super Top-Up",
        (
            Clause("initial_waiting_period", {"days": 30}),
            Clause("ped_waiting_period", {"months": 36}),
            Clause("aggregate_deductible", {"amount": "3,00,000"}),
            Clause("room_rent_limit", favourable=True),
            Clause("claim_intimation_deadline", {"hours": 48}, variant=0),
            Clause("claim_documents_deadline", {"days": 30}, variant=0),
            Clause("permanent_exclusions"),
            Clause("renewal_age_limit", favourable=True),
        ),
    ),
    SampleSpec(
        # Deliberately sparse: tests the "not found - ask your insurer" list.
        "health_06_minimal", "health", "Navya General Assurance", "Health Lite",
        (
            Clause("ped_waiting_period", {"months": 24}),
            Clause("copayment", {"pct": 10}),
            Clause("permanent_exclusions"),
        ),
    ),
    SampleSpec(
        "motor_01_car_comprehensive", "motor", "Suraksha General Insurance", "Car Protect",
        (
            Clause("compulsory_deductible", {"amount": "1,000"}),
            Clause("parts_depreciation", {"pct": 50}),
            Clause("zero_dep_claim_limit", {"count": "two (2)"}),
            Clause("claim_intimation_deadline", {"hours": 48}, variant=1),
            Clause("claim_documents_deadline", {"days": 30}, variant=1),
            Clause("ncb_forfeiture", {"days": 90}),
            Clause("total_loss_threshold", {"pct": 75}),
            Clause("towing_limit", {"amount": "1,500"}),
            Clause("consequential_damage_exclusion"),
            Clause("drunk_or_unlicensed_exclusion"),
            Clause("electrical_accessories"),
            Clause("personal_belongings_exclusion"),
        ),
    ),
    SampleSpec(
        "motor_02_bike", "motor", "Raksha Shield General", "Two-Wheeler Protect",
        (
            Clause("compulsory_deductible", {"amount": "100"}),
            Clause("parts_depreciation", {"pct": 50}),
            Clause("claim_intimation_deadline", {"hours": 24}, variant=1),
            Clause("claim_documents_deadline", {"days": 30}, variant=1),
            Clause("drunk_or_unlicensed_exclusion"),
            Clause("ncb_forfeiture", {"days": 90}),
            Clause("towing_limit", {"amount": "500"}),
        ),
    ),
    SampleSpec(
        "motor_03_car_voluntary", "motor", "Prithvi General Insurance", "Car Value Saver",
        (
            Clause("compulsory_deductible", {"amount": "2,000"}),
            Clause("voluntary_deductible", {"amount": "5,000"}),
            Clause("parts_depreciation", {"pct": 50}),
            Clause("claim_intimation_deadline", {"hours": 48}, variant=1),
            Clause("claim_documents_deadline", {"days": 15}, variant=1),
            Clause("consequential_damage_exclusion"),
            Clause("drunk_or_unlicensed_exclusion"),
            Clause("ncb_forfeiture", {"days": 90}),
            Clause("total_loss_threshold", {"pct": 75}),
        ),
    ),
    SampleSpec(
        "motor_04_minimal", "motor", "Navya General Assurance", "Car Basic",
        (
            Clause("parts_depreciation", {"pct": 50}),
            Clause("drunk_or_unlicensed_exclusion"),
        ),
    ),
)  # fmt: skip


def _expected_entry(clause: Clause, phrasing: str) -> dict[str, Any]:
    rule = RULES_BY_ID[clause.rule_id]
    entry: dict[str, Any] = {"favourable": clause.favourable}
    if clause.favourable or rule.value is None:
        return entry
    if rule.value.value == "list":
        lowered = phrasing.lower()
        entry |= {"kind": "list", "items": sorted(t for t in rule.terms if t in lowered)}
        return entry
    for placeholder, kind in _VALUE_FIELDS.items():
        if placeholder in clause.values and kind == rule.value.value:
            return entry | {"kind": kind, "number": _num(clause.values[placeholder])}
    if clause.rule_id == "moratorium_period":
        return entry | {"kind": "months", "number": 60.0}
    raise ValueError(f"no expected value for {clause.rule_id}")


def render(spec: SampleSpec) -> tuple[bytes, dict[str, Any]]:
    """Build one PDF in memory and its answer key."""
    rng = random.Random(spec.name)  # seeded by name: same PDF every time
    sections: dict[int, list[str]] = {n: [] for n in SECTIONS}
    expected: dict[str, Any] = {}

    for clause in spec.clauses:
        options = (FAVOURABLE if clause.favourable else ADVERSE)[clause.rule_id]
        index = clause.variant if clause.variant is not None else rng.randrange(len(options))
        phrasing = options[index].format(**clause.values)
        sections[CLAUSE_SECTION[clause.rule_id]].append(phrasing)
        expected[clause.rule_id] = _expected_entry(clause, phrasing)
    if spec.distractor:
        sections[6].extend(DISTRACTORS[spec.policy_type])

    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9.5, leading=13)
    story: list = [
        Paragraph(escape(spec.insurer), styles["Title"]),
        Paragraph(escape(f"{spec.product} - Policy Wording"), styles["Heading2"]),
        Paragraph(
            "SPECIMEN: a fictional demo document generated for the InsureWise learning project. "
            "It is not a real insurance contract.",
            body,
        ),
        Spacer(1, 6 * mm),
    ]
    filler = list(BOILERPLATE[spec.policy_type])
    for number, title in SECTIONS.items():
        story.append(Paragraph(f"SECTION {number} - {title}", styles["Heading3"]))
        # Hide each clause in the middle of a paragraph of boilerplate, as real wordings do.
        sentences = [*sections[number]]
        for _ in range(rng.randint(4, 7)):
            sentences.append(rng.choice(filler))
        rng.shuffle(sentences)
        for start in range(0, len(sentences), 3):
            story.append(Paragraph(escape(" ".join(sentences[start : start + 3])), body))
        if number == 4:
            story.append(PageBreak())

    story += [
        Spacer(1, 6 * mm),
        Paragraph("SCHEDULE", styles["Heading3"]),
        Table(
            [
                ["Policy Number", f"DEMO/{spec.name.upper()}"],
                ["Insurer", spec.insurer],
                ["Product", spec.product],
            ]
        ),
    ]

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        title=f"{spec.product} (fictional sample)",
        author="InsureWise sample generator",
        invariant=True,  # no timestamps/random IDs inside: identical bytes on every build
    )
    doc.build(story)

    applicable = {
        r.id for r in RULES_BY_ID.values() if r.expected and spec.policy_type in r.policy_types
    }
    answer_key = {
        "policy_type": spec.policy_type,
        "present": expected,
        "expected_but_absent": sorted(applicable - set(expected)),
    }
    return buffer.getvalue(), answer_key


def build_all(out_dir: Path) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for spec in SAMPLES:
        pdf, key = render(spec)
        pdf_path = out_dir / f"{spec.name}.pdf"
        pdf_path.write_bytes(pdf)
        (out_dir / f"{spec.name}.expected.json").write_text(
            json.dumps(key, indent=2), encoding="utf-8"
        )
        written.append(pdf_path)
    return written


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate sample policy PDFs.")
    parser.add_argument("--out", type=Path, default=SAMPLE_PDF_DIR)
    args = parser.parse_args()
    paths = build_all(args.out)
    print(f"Wrote {len(paths)} sample PDFs (+ answer keys) to {args.out}")


if __name__ == "__main__":
    main()
