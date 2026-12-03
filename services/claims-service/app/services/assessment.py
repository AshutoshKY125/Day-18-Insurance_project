"""AI claim assessment: the model proposes a decision, the code checks every claim it makes.

Pipeline (ADR 0020):

1. **Rule checks** (``domain/rules.py``): dates, amounts, cover, paperwork, computed in code.
2. **Evidence pack**: the claim form, the policy facts, the policy wording (numbered brochure
   lines), the rule results and the text of every proof document, page by page, labelled
   ``D1``, ``D2``... Everything the model may rely on is in this one message.
3. **Model** (Azure AI Foundry, gpt-4.1, strict JSON schema): recommendation, confidence,
   summary, reasons, doubts, risks, missing information, suggested payout. Every point must
   cite its source with a short verbatim quote.
4. **Verification**: each quote is searched for in the cited source. Verified citations are
   marked; a wrong page or line is corrected when the quote is found elsewhere in the same
   source; unverified citations stay visible but flagged.
5. **Guardrails**: confidence is scaled by the share of verified citations and capped when
   the model's recommendation contradicts a failed rule. Those adjustments are listed in
   ``notes`` so the officer sees exactly what the code changed.

Without a configured model (or when the call fails) a **rules-only** assessment is stored
instead, so the officer always has something to work from, and can re-run the AI later.
"""

import json
import logging
import re
from typing import Any

from sqlalchemy.orm import Session

from app.clients.services import CatalogueClient
from app.config import Settings
from app.domain.catalog import DOCUMENT_TYPES, spec_for
from app.domain.rules import RuleCheck
from app.domain.state import ClaimStatus, Trigger
from app.models import Claim
from app.ports import ChatModel
from app.schemas import Assessment, Citation, Point
from app.services.claims import _move, run_rule_checks
from insurewise_common.ai_guardrails import UNTRUSTED_RULE, fence, redact_pii, scan_injection
from insurewise_common.clock import utcnow
from insurewise_common.money import format_inr

logger = logging.getLogger(__name__)

#: Confidence is capped here when the model approves despite a failed rule (and vice versa
#: the model may reject on a passed set; that is allowed, the officer reads the reasons).
CONFLICT_CONFIDENCE_CAP = 40
#: With no model, the rules alone are a weak signal; say so with a low confidence.
RULES_ONLY_CONFIDENCE = 35
MIN_QUOTE_CHARS = 4

SYSTEM_PROMPT = (
    """\
You are a senior health and motor insurance claims assessor in India. You follow IRDAI
claim-settlement practice and the policy wording you are given. You assess ONE claim.

Use ONLY the evidence in the message: the claim form, the policy facts, the policy wording
lines, the system rule checks and the proof documents. Never invent facts, amounts or dates.
The rule checks were computed by the system from structured data: treat them as true.

Decide "approve" or "reject" and give a confidence from 0 to 100 that a careful human
assessor would reach the same decision. Lower the confidence when documents are missing,
inconsistent, or when you rely on assumptions.

Look especially for: dates that differ between the form and the documents; amounts on the
bills that do not add up or do not match the claimed amount; names that differ from the
patient, driver or policyholder; diagnosis or cause inconsistent with the story (for example
an illness described as an accident); exclusions and waiting periods in the policy wording;
pre-existing conditions; late intimation; signs of staged or inflated claims.

Every reason, doubt and risk MUST cite evidence. A citation has:
- source "document": doc = the label (D1, D2...), page = page number, quote = exact words
  copied from that page (5 to 25 words);
- source "policy": line = the policy wording line number, quote = exact words from that line;
- source "claim_form": field = the form field name, quote = exact words from its value;
- source "rule": field = the rule id, quote = exact words from the rule's detail.
Copy quotes character for character; do not paraphrase inside a quote.

reasons: why you recommend your decision (most important first).
doubts: points that are unclear, inconsistent or need checking by a human, with severity.
risks: possible fraud, misrepresentation or financial risk indicators, with severity.
missing_information: documents or facts that would make the decision safer.
suggested_payout_rupees: for approve, the amount you would pay (never more than the claimed
amount or the cover limit, minus clear deductions such as non-payable items or co-pay);
for reject, null.
Write plainly for a claims officer. Keep each explanation under 60 words.

"""
    + UNTRUSTED_RULE
    + """
Personal data in the material is replaced by placeholders such as [PHONE]; quote them as is."""
)

_CITATION_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["source", "doc", "page", "line", "field", "quote"],
    "properties": {
        "source": {"type": "string", "enum": ["document", "policy", "claim_form", "rule"]},
        "doc": {"type": ["string", "null"]},
        "page": {"type": ["integer", "null"]},
        "line": {"type": ["integer", "null"]},
        "field": {"type": ["string", "null"]},
        "quote": {"type": "string"},
    },
}


def _point_schema(with_severity: bool) -> dict[str, Any]:
    props: dict[str, Any] = {
        "title": {"type": "string"},
        "explanation": {"type": "string"},
        "citations": {"type": "array", "items": _CITATION_SCHEMA},
    }
    if with_severity:
        props["severity"] = {"type": "string", "enum": ["high", "medium", "low"]}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(props),
        "properties": props,
    }


OUTPUT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": [
        "recommendation",
        "confidence",
        "summary",
        "reasons",
        "doubts",
        "risks",
        "missing_information",
        "suggested_payout_rupees",
    ],
    "properties": {
        "recommendation": {"type": "string", "enum": ["approve", "reject"]},
        "confidence": {"type": "integer"},
        "summary": {"type": "string"},
        "reasons": {"type": "array", "items": _point_schema(False)},
        "doubts": {"type": "array", "items": _point_schema(True)},
        "risks": {"type": "array", "items": _point_schema(True)},
        "missing_information": {"type": "array", "items": {"type": "string"}},
        "suggested_payout_rupees": {"type": ["number", "null"]},
    },
}


# ------------------------------------------------------------------ evidence pack
def _brochure_lines(brochure: dict[str, Any] | None) -> dict[int, str]:
    if not brochure:
        return {}
    return {
        line["n"]: f"{section['title']}: {line['text']}"
        for section in brochure.get("sections", [])
        for line in section.get("lines", [])
    }


def _r(text: str | None) -> str:
    """Text as the model sees it: personal data replaced by placeholders."""
    return redact_pii(text).text


def _form_texts(claim: Claim) -> dict[str, str]:
    return {"description": claim.description, **claim.details}


def injection_check(claim: Claim) -> RuleCheck | None:
    """Guardrail: text in the claim that tries to instruct the AI (shown to the officer)."""
    found: list[str] = []
    for key, value in _form_texts(claim).items():
        found += [f"form '{key}': \"{h.snippet}\"" for h in scan_injection(value)]
    for label, doc in _doc_labels(claim).items():
        for number, text in enumerate(doc.pages, start=1):
            found += [f'{label} page {number}: "{h.snippet}"' for h in scan_injection(text)]
    if not found:
        return None
    return RuleCheck(
        "prompt_injection",
        "No instructions aimed at the AI in the claim",
        "warn",
        "Possible prompt injection, " + "; ".join(found[:3]),
    )


def pii_redacted(claim: Claim) -> dict[str, int]:
    """How much personal data was replaced before the evidence left for the model."""
    totals: dict[str, int] = {}
    texts = list(_form_texts(claim).values()) + [t for d in claim.documents for t in d.pages]
    for text in texts:
        for kind, n in redact_pii(text).counts.items():
            totals[kind] = totals.get(kind, 0) + n
    return totals


def _doc_labels(claim: Claim) -> dict[str, Any]:
    return {f"D{i}": d for i, d in enumerate(claim.documents, start=1)}


def build_evidence(
    claim: Claim, checks: list[RuleCheck], policy_lines: dict[int, str], settings: Settings
) -> str:
    """The single user message the model reads. Plain text, clearly labelled sections."""
    spec = spec_for(claim.claim_type)
    p = claim.policy
    out: list[str] = ["# CLAIM FORM"]
    out.append(f"claim_ref: {claim.claim_ref}")
    out.append(f"claim_type: {spec.label}")
    out.append(f"incident_date: {claim.incident_date.isoformat()}")
    out.append(f"claimed_amount: {format_inr(claim.claimed_amount_paise)}")
    out.append(fence("CLAIM STORY", _r(claim.description)))
    labels = {f.key: f.label for f in spec.fields}
    details = "\n".join(
        f"{key} ({labels.get(key, key)}): {_r(value)}" for key, value in claim.details.items()
    )
    out.append(fence("CLAIM DETAILS", details))

    out.append("\n# POLICY")
    for key in (
        "policy_number",
        "insurer_name",
        "product_name",
        "category",
        "plan_type",
        "status",
        "cover_start",
        "cover_end",
        "vehicle_registration_number",
        "proposer_name",
    ):
        out.append(f"{key}: {p.get(key)}")
    if p.get("sum_insured_paise"):
        out.append(f"sum_insured_or_idv: {format_inr(int(p['sum_insured_paise']))}")

    out.append("\n# POLICY WORDING (cite as source policy, line N)")
    if policy_lines:
        out += [f"[{n}] {text}" for n, text in sorted(policy_lines.items())]
    else:
        out.append("(policy wording unavailable for this assessment)")

    out.append("\n# SYSTEM RULE CHECKS (cite as source rule, field = id)")
    out += [f"- {c.id} [{c.status.upper()}] {c.label}: {c.detail}" for c in checks]

    out.append("\n# PROOF DOCUMENTS")
    budget = settings.max_chars_total
    for label, doc in _doc_labels(claim).items():
        out.append(
            f"\n## {label}: {DOCUMENT_TYPES[doc.doc_type].label} - file {doc.file_name} "
            f"({doc.page_count} page(s))"
        )
        used = 0
        for number, text in enumerate(doc.pages, start=1):
            room = min(settings.max_chars_per_document - used, budget)
            if room <= 0:
                out.append("(rest of the document truncated)")
                break
            chunk = _r(text)[:room]
            out.append(f"### {label} page {number}\n{fence(f'{label} PAGE {number}', chunk)}")
            used += len(chunk)
            budget -= len(chunk)
    return "\n".join(out)


# ------------------------------------------------------------------ verification
#: Straight and curly quotes are ignored when matching quotes (models often swap them).
_QUOTE_CHARS = re.compile(
    "[" + re.escape("\"'`" + "".join(map(chr, (0x2018, 0x2019, 0x201C, 0x201D)))) + "]"
)
_RUPEE = chr(0x20B9)


def _norm(text: str) -> str:
    text = _QUOTE_CHARS.sub("", text.lower().replace(_RUPEE, "rs."))
    return re.sub(r"\s+", " ", text).strip()


def _found(quote: str, haystack: str) -> bool:
    """Quote appears in the source. Short quotes ("no", "yes") count only as a WHOLE value,
    so a two-letter quote cannot be "found" inside any long text by accident."""
    q, h = _norm(quote), _norm(haystack)
    if not q:
        return False
    return q == h or (len(q) >= MIN_QUOTE_CHARS and q in h)


def verify_citation(
    raw: dict[str, Any],
    claim: Claim,
    policy_lines: dict[int, str],
    checks: list[RuleCheck],
) -> Citation:
    source = raw.get("source")
    quote = str(raw.get("quote") or "").strip()[:400]
    cite = Citation(source=source, quote=quote)
    if source == "document":
        docs = _doc_labels(claim)
        doc = docs.get(str(raw.get("doc") or "").upper())
        if doc is None:
            return cite
        cite.document_id, cite.document_label = (
            doc.public_id,
            f"{DOCUMENT_TYPES[doc.doc_type].label} ({doc.file_name})",
        )
        page = raw.get("page")
        cite.page = page
        if (
            isinstance(page, int)
            and 1 <= page <= len(doc.pages)
            and _found(quote, _r(doc.pages[page - 1]))
        ):
            cite.verified = True
        else:  # right document, wrong page: correct the page if the quote is elsewhere
            for number, text in enumerate(doc.pages, start=1):
                if _found(quote, _r(text)):
                    cite.page, cite.verified = number, True
                    break
    elif source == "policy":
        line = raw.get("line")
        cite.line = line
        if isinstance(line, int) and _found(quote, policy_lines.get(line, "")):
            cite.verified = True
        else:
            for n, text in policy_lines.items():
                if _found(quote, text):
                    cite.line, cite.verified = n, True
                    break
    elif source == "claim_form":
        field = str(raw.get("field") or "")
        cite.field = field
        form = {
            **{k: _r(v) for k, v in claim.details.items()},
            "description": _r(claim.description),
            "incident_date": claim.incident_date.isoformat(),
            "claimed_amount": format_inr(claim.claimed_amount_paise),
        }
        if _found(quote, form.get(field, "")):
            cite.verified = True
        else:
            for key, value in form.items():
                if _found(quote, str(value)):
                    cite.field, cite.verified = key, True
                    break
    elif source == "rule":
        field = str(raw.get("field") or "")
        cite.field = field
        by_id = {c.id: f"{c.label}: {c.detail}" for c in checks}
        cite.verified = _found(quote, by_id.get(field, "")) or any(
            _found(quote, text) for text in by_id.values()
        )
    return cite


def _points(
    raw: list[dict[str, Any]], claim: Claim, lines: dict[int, str], checks: list[RuleCheck]
) -> list[Point]:
    return [
        Point(
            title=str(p.get("title", ""))[:200],
            explanation=_r(str(p.get("explanation", "")))[:1200],
            severity=p.get("severity"),
            citations=[verify_citation(c, claim, lines, checks) for c in p.get("citations", [])][
                :6
            ],
        )
        for p in raw
    ]


def finalise(
    raw: dict[str, Any],
    claim: Claim,
    lines: dict[int, str],
    checks: list[RuleCheck],
    model_id: str,
) -> Assessment:
    """Verify the model's answer and apply the guardrails. Pure: easy to unit test."""
    reasons = _points(raw.get("reasons", []), claim, lines, checks)
    doubts = _points(raw.get("doubts", []), claim, lines, checks)
    risks = _points(raw.get("risks", []), claim, lines, checks)
    cites = [c for p in reasons + doubts + risks for c in p.citations]
    verified = sum(c.verified for c in cites)
    recommendation = (
        raw.get("recommendation")
        if raw.get("recommendation") in ("approve", "reject")
        else "reject"
    )
    confidence = max(0, min(100, int(raw.get("confidence") or 0)))
    notes: list[str] = []

    if cites:
        share = verified / len(cites)
        if share < 1:
            scaled = round(confidence * (0.6 + 0.4 * share))
            notes.append(
                f"{len(cites) - verified} of {len(cites)} citations could not be found in their "
                f"sources; confidence lowered from {confidence}% to {scaled}%."
            )
            confidence = scaled
    else:
        confidence = min(confidence, CONFLICT_CONFIDENCE_CAP)
        notes.append("The model gave no citations; confidence capped.")

    if recommendation == "approve" and any(c.id == "prompt_injection" for c in checks):
        capped = min(confidence, CONFLICT_CONFIDENCE_CAP)
        notes.append(
            "Guardrail: the claim contains text aimed at the AI and the model recommends "
            f"approval. Confidence capped at {capped}%; check the flagged text."
        )
        confidence = capped

    failed = [c for c in checks if c.status == "fail"]
    if recommendation == "approve" and failed:
        capped = min(confidence, CONFLICT_CONFIDENCE_CAP)
        notes.append(
            "The model recommends approval although these checks failed: "
            + ", ".join(c.label for c in failed)
            + f". Confidence capped at {capped}%."
        )
        confidence = capped
        doubts.insert(
            0,
            Point(
                title="Recommendation conflicts with failed policy checks",
                explanation="Approval would ignore: "
                + "; ".join(f"{c.label} ({c.detail})" for c in failed),
                severity="high",
                citations=[
                    Citation(source="rule", field=c.id, quote=c.detail, verified=True)
                    for c in failed
                ],
            ),
        )

    payout = raw.get("suggested_payout_rupees")
    payout_paise: int | None = None
    if recommendation == "approve" and isinstance(payout, (int, float)) and payout > 0:
        limit = min(
            claim.claimed_amount_paise, int(claim.policy.get("sum_insured_paise") or 10**15)
        )
        payout_paise = min(round(payout * 100), limit)

    return Assessment(
        mode="ai",
        model=model_id,
        recommendation=recommendation,
        confidence=confidence,
        summary=_r(str(raw.get("summary", "")))[:1500],
        reasons=reasons,
        doubts=doubts,
        risks=risks,
        missing_information=[str(m)[:300] for m in raw.get("missing_information", [])][:10],
        suggested_payout_paise=payout_paise,
        citations_total=len(cites),
        citations_verified=verified,
        notes=notes,
        generated_at=utcnow(),
    )


def rules_only(checks: list[RuleCheck], reason: str) -> Assessment:
    """Fallback when the model is not configured or failed: the rule results, stated plainly."""
    failed = [c for c in checks if c.status == "fail"]
    warned = [c for c in checks if c.status == "warn"]

    def point(c: RuleCheck, severity: str | None = None) -> Point:
        return Point(
            title=c.label,
            explanation=c.detail,
            severity=severity,
            citations=[Citation(source="rule", field=c.id, quote=c.detail, verified=True)],
        )

    return Assessment(
        mode="rules_only",
        model=None,
        recommendation="reject" if failed else "approve",
        confidence=RULES_ONLY_CONFIDENCE,
        summary=f"{reason} This recommendation comes from the automatic policy checks only; "
        "the documents were not read. Review them before deciding.",
        reasons=[point(c) for c in failed] or [point(c) for c in checks if c.status == "pass"][:4],
        doubts=[point(c, "medium") for c in warned],
        risks=[],
        missing_information=["An AI reading of the proof documents."],
        citations_total=0,
        citations_verified=0,
        notes=[reason],
        generated_at=utcnow(),
    )


# ------------------------------------------------------------------ orchestration
def assess(
    db: Session,
    claim: Claim,
    *,
    model: ChatModel | None,
    catalogue: CatalogueClient,
    settings: Settings,
) -> Assessment:
    """Run checks + model on a submitted claim and move it to the claims officer."""
    checks = run_rule_checks(db, claim)
    guard = injection_check(claim)
    if guard is not None:
        checks.append(guard)
        logger.warning("guardrail: prompt injection suspected", extra={"claim": claim.claim_ref})
    claim.rule_checks = [c.as_dict() for c in checks]
    if model is None:
        result = rules_only(checks, "The AI model is not configured.")
        claim.ai_status, claim.ai_error = "not_configured", None
    else:
        brochure = catalogue.brochure(claim.policy.get("product_slug", ""))
        lines = _brochure_lines(brochure)
        evidence = build_evidence(claim, checks, lines, settings)
        try:
            raw = model.complete_json(SYSTEM_PROMPT, evidence, OUTPUT_SCHEMA)
            result = finalise(raw, claim, lines, checks, model.model_id)
            if not lines:
                result.notes.append("Policy wording was unavailable; policy terms were not cited.")
            redacted = pii_redacted(claim)
            if redacted:
                result.notes.append(
                    "Guardrail: personal data was hidden from the model ("
                    + ", ".join(f"{n} {kind}" for kind, n in sorted(redacted.items()))
                    + ")."
                )
            claim.ai_status, claim.ai_error = "completed", None
        except Exception as exc:  # any model/network/parse failure -> rules-only, never stuck
            logger.warning("claim assessment failed", extra={"error": type(exc).__name__})
            result = rules_only(checks, "The AI assessment failed; you can run it again.")
            claim.ai_status, claim.ai_error = "failed", f"{type(exc).__name__}: {str(exc)[:200]}"
    claim.assessment = json.loads(result.model_dump_json())
    claim.recommendation, claim.confidence = result.recommendation, result.confidence
    if claim.status == ClaimStatus.SUBMITTED:
        label = "AI" if result.mode == "ai" else "rule"
        _move(
            claim,
            Trigger.ASSESSED,
            f"{label} assessment ready: recommends {result.recommendation} "
            f"({result.confidence}% confidence)",
        )
    db.commit()
    return result
