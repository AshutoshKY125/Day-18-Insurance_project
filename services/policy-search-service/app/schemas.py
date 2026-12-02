"""Request and response models for policy-search-service (the API contract)."""

from pydantic import BaseModel, Field

MAX_QUERY_CHARS = 300


class SearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=MAX_QUERY_CHARS)
    top: int = Field(default=5, ge=1, le=10)


class IntentOut(BaseModel):
    category: str | None
    plan_type: str | None
    max_premium_paise: int | None
    requirements: list[str]
    source: str  # "rules" or "rules+llm"


class EvidenceOut(BaseModel):
    """One exact brochure line, quoted verbatim."""

    n: int
    section: str
    text: str


class ReasonOut(BaseModel):
    key: str
    label: str
    met: bool
    evidence: list[EvidenceOut]


class ResultOut(BaseModel):
    product_slug: str
    product_name: str
    insurer_name: str
    category: str
    plan_type: str
    indicative_premium_paise: int
    claim_settlement_ratio_bps: int
    score: float
    full_match: bool
    matched: int
    required: int
    reasons: list[ReasonOut]
    summary: str | None = None


class SearchResponse(BaseModel):
    query: str
    intent: IntentOut
    mode: str  # "ai" when the model helped, else "basic"
    results: list[ResultOut]
    notes: list[str]


class AskRequest(BaseModel):
    product_slug: str = Field(min_length=1, max_length=120)
    question: str = Field(min_length=3, max_length=MAX_QUERY_CHARS)


class AskResponse(BaseModel):
    product_slug: str
    question: str
    answer: str
    citations: list[EvidenceOut]
    grounded: bool  # False when the brochure does not state the answer
    mode: str


class ExamplesResponse(BaseModel):
    examples: list[str]


class ReindexResponse(BaseModel):
    total: int
    indexed: int
    unchanged: int
    removed: int
    chunks: int
