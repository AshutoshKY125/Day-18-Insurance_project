"""Pydantic models: the public API contract of policy-analyzer-service."""

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class PolicyTypeHint(StrEnum):
    AUTO = "auto"
    HEALTH = "health"
    MOTOR = "motor"


class EvidenceOut(BaseModel):
    page: int
    quote: str = Field(description="The sentence the finding is based on.")


class FindingOut(BaseModel):
    rule_id: str
    title: str
    category: str
    category_label: str
    severity: str = Field(description="high | medium | low | good")
    value: str | None = Field(description="Extracted figure, e.g. '20%' or '36 months'.")
    explanation: str
    advice: str
    confidence: str = Field(description="How sure the engine is: high | medium | low.")
    evidence: list[EvidenceOut]


class MissingOut(BaseModel):
    rule_id: str
    title: str
    why_it_matters: str


class SeverityCounts(BaseModel):
    high: int = 0
    medium: int = 0
    low: int = 0
    good: int = 0


class SummaryOut(BaseModel):
    headline: str
    counts: SeverityCounts
    top_concerns: list[str]


class AnalysisReport(BaseModel):
    id: str | None = Field(description="Set when the report was saved to your history.")
    saved: bool
    file_name: str
    file_sha256: str
    page_count: int
    policy_type: str
    ruleset_version: str
    summary: SummaryOut
    findings: list[FindingOut]
    not_found: list[MissingOut] = Field(
        description="Clauses every policy of this type should state but we could not find."
    )
    disclaimer: str
    analysed_at: datetime
    processing_ms: int
    original_kept: bool = Field(
        default=False, description="A copy of the PDF is stored and can be downloaded again."
    )


class AnalysisListItem(BaseModel):
    id: str
    file_name: str
    policy_type: str
    high_count: int
    medium_count: int
    good_count: int
    original_kept: bool = False
    created_at: datetime


class RuleInfo(BaseModel):
    id: str
    title: str
    policy_types: list[str]
    category: str
    category_label: str
    why_it_matters: str
