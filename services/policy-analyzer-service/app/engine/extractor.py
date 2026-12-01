"""Step 4: run the rules over the sentences and pick the best evidence for each.

The ``ClauseExtractor`` Protocol is the seam promised in ADR 0004: an LLM-based extractor
could implement the same ``extract()`` and be swapped in without touching the API.
"""

from dataclasses import dataclass
from typing import Protocol

from app.engine.rules import RULES, SEVERITY_ORDER, Rule, Severity
from app.engine.text import PolicyText, Sentence
from app.engine.values import ExtractedValue, find_value
from insurewise_common.errors import ValidationFailedError

QUOTE_MAX_CHARS = 320

# Words that show what kind of policy a document is. Counted, not just detected:
# a motor policy can mention "hospital" once (personal accident cover).
HEALTH_TERMS = (
    "hospitalisation", "hospitalization", "sum insured", "pre-existing", "cashless",
    "room rent", "day care", "insured person", "network hospital", "co-payment",
)  # fmt: skip
MOTOR_TERMS = (
    "vehicle", "insured declared value", "idv", "own damage", "third party", "registration",
    "garage", "depreciation", "motor", "driving licence",
)  # fmt: skip
MIN_TYPE_SCORE = 5


@dataclass(frozen=True, slots=True)
class Evidence:
    page: int
    quote: str


@dataclass(frozen=True, slots=True)
class Finding:
    rule: Rule
    severity: Severity
    favourable: bool
    value: ExtractedValue | None
    confidence: str  # high | medium | low
    evidence: tuple[Evidence, ...]

    @property
    def title(self) -> str:
        return self.rule.good_title if self.favourable and self.rule.good_title else self.rule.title

    @property
    def explanation(self) -> str:
        if self.favourable and self.rule.good_explanation:
            return self.rule.good_explanation
        if self.value is None:
            shown = "the stated amount"
        else:
            shown = self.value.display + self.rule.value_suffix.get(self.value.kind, "")
        return self.rule.explanation.format(value=shown)


class ClauseExtractor(Protocol):
    def extract(self, text: PolicyText, policy_type: str) -> list[Finding]: ...


def detect_policy_type(text: PolicyText) -> tuple[str, dict[str, int]]:
    """Return ("health" | "motor", scores) or raise if it looks like neither."""
    lowered = text.full_text.lower()
    scores = {
        "health": sum(lowered.count(term) for term in HEALTH_TERMS),
        "motor": sum(lowered.count(term) for term in MOTOR_TERMS),
    }
    best = max(scores, key=lambda k: scores[k])
    if scores[best] < MIN_TYPE_SCORE:
        raise ValidationFailedError(
            "This doesn't look like a health or motor insurance policy.",
            code="UNSUPPORTED_DOCUMENT",
            details={"scores": scores},
        )
    return best, scores


def _quote(sentence: Sentence) -> Evidence:
    text = sentence.text
    if len(text) > QUOTE_MAX_CHARS:
        text = text[: QUOTE_MAX_CHARS - 1].rstrip() + "…"
    return Evidence(page=sentence.page, quote=text)


@dataclass(slots=True)
class _Candidate:
    score: float
    sentence: Sentence
    value: ExtractedValue | None
    favourable: bool


class RuleBasedExtractor:
    """Deterministic, explainable extraction: every finding quotes its source sentence."""

    def __init__(self, rules: tuple[Rule, ...] = RULES) -> None:
        self.rules = rules

    def _score(self, rule: Rule, sentence: Sentence) -> _Candidate | None:
        text = sentence.text
        section_bonus = (
            0.3 if any(h in sentence.section.lower() for h in rule.section_hints) else 0.0
        )

        if any(p.search(text) for p in rule.good):
            return _Candidate(1.5 + section_bonus, sentence, None, favourable=True)

        match = next((m for p in rule.triggers if (m := p.search(text))), None)
        if match is None:
            return None
        value = None
        for kind in (rule.value, rule.alt_value):
            if kind is None or value is not None:
                continue
            # Prefer a value AFTER the trigger ("co-payment of 20%"), then anywhere in the
            # sentence ("20% of each claim as co-payment").
            value = find_value(text[match.start() :], kind, rule.terms) or find_value(
                text, kind, rule.terms
            )
        if rule.requires_value and value is None:
            return None
        score = 1.0 + (0.6 if value is not None else 0.0) + section_bonus
        return _Candidate(score, sentence, value, favourable=False)

    def _finding(self, rule: Rule, candidates: list[_Candidate]) -> Finding:
        # Highest score wins; on a tie the earliest sentence (documents state the main
        # rule before exceptions).
        best = max(candidates, key=lambda c: c.score)
        others = [c for c in candidates if c is not best and not c.favourable][:2]
        if best.favourable:
            severity = Severity.GOOD
        elif rule.escalate and best.value is not None:
            severity = rule.escalate(best.value)
        else:
            severity = rule.severity
        return Finding(
            rule=rule,
            severity=severity,
            favourable=best.favourable,
            value=best.value,
            confidence=self._confidence(rule, best),
            evidence=(_quote(best.sentence), *(_quote(c.sentence) for c in others)),
        )

    @staticmethod
    def _confidence(rule: Rule, best: _Candidate) -> str:
        """Score relative to the best score THIS rule could possibly get.

        A raw threshold would be unfair: a rule with no number to extract can never earn
        the value bonus, so even a perfect match would look "low confidence".
        """
        hint = 0.3 if rule.section_hints else 0.0
        if best.favourable:
            possible = 1.5 + hint
        else:
            possible = 1.0 + (0.6 if rule.value or rule.alt_value else 0.0) + hint
        ratio = best.score / possible
        return "high" if ratio >= 0.9 else "medium" if ratio >= 0.7 else "low"

    def extract(self, text: PolicyText, policy_type: str) -> list[Finding]:
        findings = []
        for rule in self.rules:
            if policy_type not in rule.policy_types:
                continue
            candidates = [c for s in text.sentences if (c := self._score(rule, s))]
            if candidates:
                findings.append(self._finding(rule, candidates))
        findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.rule.category, f.rule.id))
        return findings


def missing_expected(
    findings: list[Finding], policy_type: str, rules: tuple[Rule, ...] = RULES
) -> list[Rule]:
    """Rules every policy of this type should state, but which we could not find."""
    found = {f.rule.id for f in findings}
    return [r for r in rules if r.expected and policy_type in r.policy_types and r.id not in found]
