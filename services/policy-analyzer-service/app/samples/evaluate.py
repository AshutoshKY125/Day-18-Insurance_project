"""Measure the engine against the answer keys: precision, recall and value accuracy.

Usage (from services/policy-analyzer-service):
    .\\.venv\\Scripts\\python.exe -m app.samples.evaluate

* precision = of the clauses we reported, how many are really there (few false alarms);
* recall    = of the clauses really there, how many we found (few misses);
* value accuracy = of the found clauses that carry a number, how many numbers are right.
"""

from dataclasses import dataclass, field

from app.engine.extractor import Finding, RuleBasedExtractor, detect_policy_type, missing_expected
from app.engine.text import read_pdf_pages, segment
from app.samples.build import SAMPLES, render

LIMITS = {"max_pages": 60, "max_chars": 1_500_000}


@dataclass
class Score:
    name: str
    type_ok: bool = True
    true_positives: int = 0
    false_positives: list[str] = field(default_factory=list)
    false_negatives: list[str] = field(default_factory=list)
    values_checked: int = 0
    value_errors: list[str] = field(default_factory=list)
    missing_ok: bool = True

    @property
    def precision(self) -> float:
        reported = self.true_positives + len(self.false_positives)
        return self.true_positives / reported if reported else 1.0

    @property
    def recall(self) -> float:
        actual = self.true_positives + len(self.false_negatives)
        return self.true_positives / actual if actual else 1.0


def _value_matches(finding: Finding, expected: dict) -> bool:
    if finding.favourable != expected["favourable"]:
        return False
    if "kind" not in expected:
        return True
    value = finding.value
    if value is None or value.kind.value != expected["kind"]:
        return False
    if expected["kind"] == "list":
        return sorted(value.items) == expected["items"]
    return value.number == expected["number"]


def score_sample(pdf: bytes, key: dict, name: str = "") -> Score:
    text = segment(read_pdf_pages(pdf, **LIMITS))
    policy_type, _ = detect_policy_type(text)
    findings = RuleBasedExtractor().extract(text, policy_type)
    score = Score(name=name, type_ok=policy_type == key["policy_type"])

    found = {f.rule.id: f for f in findings}
    present = key["present"]
    for rule_id, expected in present.items():
        if rule_id not in found:
            score.false_negatives.append(rule_id)
            continue
        score.true_positives += 1
        score.values_checked += 1
        if not _value_matches(found[rule_id], expected):
            v = found[rule_id].value
            score.value_errors.append(f"{rule_id}: got {v.display if v else None}")
    score.false_positives = [rule_id for rule_id in found if rule_id not in present]
    missing = sorted(r.id for r in missing_expected(findings, policy_type))
    score.missing_ok = missing == key["expected_but_absent"]
    return score


def evaluate_all() -> list[Score]:
    return [score_sample(*render(spec), name=spec.name) for spec in SAMPLES]


def main() -> None:
    scores = evaluate_all()
    print(f"{'sample':30} {'type':5} {'prec':>6} {'recall':>6} {'values':>8}  issues")
    for s in scores:
        values = f"{s.values_checked - len(s.value_errors)}/{s.values_checked}"
        issues = s.false_positives + [f"MISS {m}" for m in s.false_negatives] + s.value_errors
        if not s.missing_ok:
            issues.append("not-found list differs")
        print(
            f"{s.name:30} {'ok' if s.type_ok else 'BAD':5} {s.precision:6.2f} {s.recall:6.2f} "
            f"{values:>8}  {'; '.join(issues) or '-'}"
        )
    tp = sum(s.true_positives for s in scores)
    fp = sum(len(s.false_positives) for s in scores)
    fn = sum(len(s.false_negatives) for s in scores)
    checked = sum(s.values_checked for s in scores)
    wrong = sum(len(s.value_errors) for s in scores)
    print(
        f"\nOVERALL precision {tp / (tp + fp):.3f}  recall {tp / (tp + fn):.3f}  "
        f"value accuracy {(checked - wrong) / checked:.3f}  ({tp} clauses)"
    )


if __name__ == "__main__":
    main()
