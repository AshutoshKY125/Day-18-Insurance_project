"""Natural-language policy search: filter on facts, rank, explain with exact brochure lines.

Order of trust (ADR 0016): structured facts decide whether a requirement is met; vector
similarity only breaks ties and finds relevant sections; the model only words a summary, and
any summary that mentions a number not present in the evidence is thrown away.
"""

import json
import re
from dataclasses import dataclass, field

from app.domain.requirements import BY_KEY
from app.ports import Embedder, VectorStore
from app.schemas import EvidenceOut, IntentOut, ReasonOut, ResultOut, SearchResponse
from app.services.ingestion import Brochure, BrochureStore
from app.services.llm import LlmGateway
from app.services.understanding import Intent, understand
from insurewise_common.money import format_inr

W_REQUIREMENTS, W_RELEVANCE, W_CLAIMS = 0.6, 0.3, 0.1
MAX_EVIDENCE_PER_REASON = 2
VECTOR_CANDIDATES = 120
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


@dataclass(slots=True)
class _Scored:
    brochure: Brochure
    reasons: list[ReasonOut]
    relevance: float
    best_section: str | None
    score: float = 0.0
    matched: int = 0
    required: int = 0
    summary: str | None = field(default=None)


def evidence_for(brochure: Brochure, keys: tuple[str, ...] | list[str]) -> list[EvidenceOut]:
    found = []
    for section in brochure["sections"]:
        for line in section["lines"]:
            if set(line["keys"]) & set(keys):
                found.append(EvidenceOut(n=line["n"], section=section["title"], text=line["text"]))
    return found[:MAX_EVIDENCE_PER_REASON]


def section_lines(brochure: Brochure, title: str, limit: int = 2) -> list[EvidenceOut]:
    for section in brochure["sections"]:
        if section["title"] == title:
            return [
                EvidenceOut(n=ln["n"], section=title, text=ln["text"])
                for ln in section["lines"][:limit]
            ]
    return []


class SearchEngine:
    def __init__(
        self, store: BrochureStore, embedder: Embedder, index: VectorStore, llm: LlmGateway
    ) -> None:
        self.store, self.embedder, self.index, self.llm = store, embedder, index, llm

    # ------------------------------------------------------------------ public
    def search(self, query: str, top: int) -> SearchResponse:
        intent = understand(query, self.llm)
        notes: list[str] = []
        candidates = self._candidates(intent, notes)
        relevance, best_section = self._relevance(query, intent)
        scored = [self._score(b, intent, relevance, best_section) for b in candidates]
        scored.sort(key=lambda s: (s.matched == s.required, s.score), reverse=True)
        chosen = scored[:top]
        asked = bool(intent.requirements or intent.max_premium_paise)
        if asked and chosen and not any(s.matched == s.required for s in chosen):
            notes.append(
                "No policy meets every requirement. These are the closest matches; "
                "unmet points are marked."
            )
        mode = "ai" if self._summarise(chosen) else "basic"
        if intent.source == "rules+llm":
            mode = "ai"
        return SearchResponse(
            query=query,
            intent=IntentOut(
                category=intent.category,
                plan_type=intent.plan_type,
                max_premium_paise=intent.max_premium_paise,
                requirements=intent.requirements,
                source=intent.source,
            ),
            mode=mode,
            results=[self._result(s) for s in chosen],
            notes=notes,
        )

    # ----------------------------------------------------------------- helpers
    def _candidates(self, intent: Intent, notes: list[str]) -> list[Brochure]:
        items = list(self.store.items.values())
        if intent.category:
            items = [b for b in items if b["category"] == intent.category]
        else:
            notes.append("No insurance type detected, so all categories were searched.")
        if intent.plan_type:
            narrowed = [b for b in items if b["plan_type"] == intent.plan_type]
            if narrowed:
                items = narrowed
            else:
                notes.append(f"No {intent.plan_type.replace('_', ' ')} plans; showing all types.")
        return items

    def _relevance(self, query: str, intent: Intent) -> tuple[dict[str, float], dict[str, str]]:
        where = {"category": intent.category} if intent.category else None
        top = min(VECTOR_CANDIDATES, self.index.count())
        if top == 0:
            return {}, {}
        hits = self.index.query(self.embedder.embed([query])[0], top=top, where=where)
        best: dict[str, float] = {}
        section: dict[str, str] = {}
        for hit in hits:
            slug = hit.chunk.metadata["product_slug"]
            if hit.score > best.get(slug, -1.0):
                best[slug] = hit.score
                section[slug] = hit.chunk.metadata["section"]
        peak = max(best.values(), default=0.0) or 1.0
        return {slug: value / peak for slug, value in best.items()}, section

    def _score(
        self, b: Brochure, intent: Intent, relevance: dict[str, float], best: dict[str, str]
    ) -> _Scored:
        reasons: list[ReasonOut] = []
        if intent.max_premium_paise is not None:
            premium = int(b["indicative_premium_paise"])
            within = premium <= intent.max_premium_paise
            reasons.append(
                ReasonOut(
                    key="budget",
                    label=(
                        f"Indicative premium {format_inr(premium)} "
                        f"{'is within' if within else 'is above'} your budget of "
                        f"{format_inr(intent.max_premium_paise)}"
                    ),
                    met=within,
                    evidence=[],
                )
            )
        for key in intent.requirements:
            req = BY_KEY[key]
            reasons.append(
                ReasonOut(
                    key=key,
                    label=req.label,
                    met=req.check(b["facts"]),
                    evidence=evidence_for(b, req.evidence_keys),
                )
            )
        scored = _Scored(
            b, reasons, relevance.get(b["product_slug"], 0.0), best.get(b["product_slug"])
        )
        scored.required = len(reasons)
        scored.matched = sum(r.met for r in reasons)
        requirement_score = scored.matched / scored.required if scored.required else 1.0
        claims = int(b.get("claim_settlement_ratio_bps", 0)) / 10_000
        scored.score = round(
            W_REQUIREMENTS * requirement_score + W_RELEVANCE * scored.relevance + W_CLAIMS * claims,
            4,
        )
        if not reasons and scored.best_section:
            reasons.append(
                ReasonOut(
                    key="relevant",
                    label=f"Most relevant section: {scored.best_section}",
                    met=True,
                    evidence=section_lines(b, scored.best_section),
                )
            )
        return scored

    def _summarise(self, chosen: list[_Scored]) -> bool:
        """One batched model call for all summaries; unverifiable summaries are dropped."""
        if not chosen or not self.llm.available:
            return False
        payload = [
            {
                "slug": s.brochure["product_slug"],
                "name": s.brochure["product_name"],
                "points": [
                    {"label": r.label, "met": r.met, "evidence": [e.text for e in r.evidence]}
                    for r in s.reasons
                ],
            }
            for s in chosen
        ]
        data = self.llm.ask_json(
            "You explain insurance search results to a first-time buyer in plain English. "
            "For each product write ONE sentence (max 30 words) using ONLY the given points; "
            "mention unmet points honestly. Never add numbers that are not in the points. "
            'Reply with JSON: {"summaries": {"<slug>": "<sentence>"}}.',
            json.dumps(payload, ensure_ascii=False),
        )
        summaries = (data or {}).get("summaries")
        if not isinstance(summaries, dict):
            return False
        used = False
        for s in chosen:
            text = summaries.get(s.brochure["product_slug"])
            if isinstance(text, str) and text.strip() and _numbers_verified(text, s):
                s.summary = text.strip()
                used = True
        return used

    @staticmethod
    def _result(s: _Scored) -> ResultOut:
        b = s.brochure
        return ResultOut(
            product_slug=b["product_slug"],
            product_name=b["product_name"],
            insurer_name=b["insurer_name"],
            category=b["category"],
            plan_type=b["plan_type"],
            indicative_premium_paise=int(b["indicative_premium_paise"]),
            claim_settlement_ratio_bps=int(b.get("claim_settlement_ratio_bps", 0)),
            score=s.score,
            full_match=s.matched == s.required,
            matched=s.matched,
            required=s.required,
            reasons=s.reasons,
            summary=s.summary,
        )


def _numbers_verified(text: str, scored: _Scored) -> bool:
    """Every number in the summary must appear in the evidence or labels it was given."""
    source = " ".join(
        [r.label for r in scored.reasons] + [e.text for r in scored.reasons for e in r.evidence]
    )
    allowed = {n.replace(",", "") for n in _NUMBER.findall(source)}
    return all(n.replace(",", "") in allowed for n in _NUMBER.findall(text))
