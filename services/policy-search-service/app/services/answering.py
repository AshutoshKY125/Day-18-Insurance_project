"""Follow-up questions about ONE policy, answered strictly from its brochure.

With a model: the model sees the brochure's numbered lines and must cite line numbers. The
answer is accepted only if every cited line exists and every number in the answer appears in
the cited lines; otherwise we fall back. Without a model (or after a rejected answer): the
best-matching lines are quoted directly (extractive answer), which can never be wrong about
what the brochure says.
"""

import re

from app.ports import Embedder, VectorStore
from app.schemas import AskResponse, EvidenceOut
from app.services.ingestion import Brochure
from app.services.llm import LlmGateway

NOT_STATED = "The brochure does not state this. Check the full policy wording or ask the insurer."
MAX_CITATIONS = 3
_WORD = re.compile(r"[a-z0-9]+")
_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_STOP = {
    "the",
    "a",
    "an",
    "is",
    "are",
    "does",
    "do",
    "this",
    "that",
    "what",
    "how",
    "much",
    "plan",
    "policy",
    "of",
    "for",
    "in",
    "on",
    "to",
    "my",
    "i",
    "it",
    "any",
    "there",
    "can",
    "will",
    "be",
    "with",
    "and",
    "or",
    "have",
    "has",
    "me",
    "about",
    "cover",
    "covered",
}


def _tokens(text: str) -> set[str]:
    words = _WORD.findall(text.lower().replace("-", ""))
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if w not in _STOP}


def _overlap(question: set[str], line: set[str]) -> int:
    return sum(
        1
        for q in question
        if any(
            w == q or (len(q) >= 4 and (w.startswith(q) or q.startswith(w)) and len(w) >= 4)
            for w in line
        )
    )


def _all_lines(brochure: Brochure) -> list[EvidenceOut]:
    return [
        EvidenceOut(n=ln["n"], section=s["title"], text=ln["text"])
        for s in brochure["sections"]
        for ln in s["lines"]
    ]


class QaEngine:
    def __init__(self, embedder: Embedder, index: VectorStore, llm: LlmGateway) -> None:
        self.embedder, self.index, self.llm = embedder, index, llm

    def ask(self, brochure: Brochure, question: str) -> AskResponse:
        lines = _all_lines(brochure)
        answer = self._ask_model(brochure, question, lines)
        if answer is not None:
            return answer
        return self._extractive(brochure, question, lines)

    def _ask_model(
        self, brochure: Brochure, question: str, lines: list[EvidenceOut]
    ) -> AskResponse | None:
        if not self.llm.available:
            return None
        numbered = "\n".join(f"[{ln.n}] ({ln.section}) {ln.text}" for ln in lines)
        data = self.llm.ask_json(
            "You answer questions about ONE insurance policy using ONLY the numbered brochure "
            "lines given. Be short and plain (max 60 words). Cite the line numbers you used. "
            'Reply with JSON: {"answer": "...", "lines": [numbers]}. If the lines do not '
            'answer the question, reply {"answer": "NOT_STATED", "lines": []}.',
            f"Policy: {brochure['product_name']} by {brochure['insurer_name']}\n"
            f"Brochure lines:\n{numbered}\n\nQuestion: {question}",
        )
        if data is None:
            return None
        text, cited = data.get("answer"), data.get("lines")
        if not isinstance(text, str) or not isinstance(cited, list):
            return None
        if text.strip().upper().startswith("NOT_STATED"):
            return self._response(brochure, question, NOT_STATED, [], grounded=False, mode="ai")
        by_n = {ln.n: ln for ln in lines}
        citations = [by_n[n] for n in dict.fromkeys(cited) if isinstance(n, int) and n in by_n]
        if not citations or len(citations) != len(set(cited)):
            return None  # cited a line that does not exist: reject the whole answer
        source = " ".join(c.text for c in citations)
        allowed = {n.replace(",", "") for n in _NUMBER.findall(source)}
        if any(n.replace(",", "") not in allowed for n in _NUMBER.findall(text)):
            return None  # a number the brochure lines do not contain
        return self._response(brochure, question, text.strip(), citations, grounded=True, mode="ai")

    def _extractive(
        self, brochure: Brochure, question: str, lines: list[EvidenceOut]
    ) -> AskResponse:
        q = _tokens(question)
        section_boost = self._section_relevance(brochure["product_slug"], question)
        ranked = sorted(
            (
                (
                    _overlap(q, _tokens(ln.text + " " + ln.section)),
                    section_boost.get(ln.section, 0.0),
                    ln,
                )
                for ln in lines
            ),
            key=lambda t: (t[0], t[1]),
            reverse=True,
        )
        top_overlap = ranked[0][0] if ranked else 0
        # only the lines that match the question best; loosely related ones add noise
        best = [ln for overlap, _, ln in ranked if overlap > 0 and overlap == top_overlap]
        best = best[:MAX_CITATIONS]
        if not best:
            return self._response(brochure, question, NOT_STATED, [], grounded=False, mode="basic")
        answer = "From the brochure: " + " ".join(ln.text for ln in best)
        return self._response(brochure, question, answer, best, grounded=True, mode="basic")

    def _section_relevance(self, slug: str, question: str) -> dict[str, float]:
        if self.index.count() == 0:
            return {}
        hits = self.index.query(
            self.embedder.embed([question])[0], top=3, where={"product_slug": slug}
        )
        return {h.chunk.metadata["section"]: h.score for h in hits}

    @staticmethod
    def _response(
        brochure: Brochure,
        question: str,
        answer: str,
        citations: list[EvidenceOut],
        *,
        grounded: bool,
        mode: str,
    ) -> AskResponse:
        return AskResponse(
            product_slug=brochure["product_slug"],
            question=question,
            answer=answer,
            citations=citations,
            grounded=grounded,
            mode=mode,
        )
