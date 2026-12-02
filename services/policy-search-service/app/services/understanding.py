"""Turn a free-text query into a structured intent: category, plan type, budget, requirements.

Rules run first and always. The model (when configured) may only ADD requirements from the
allowed list and fill a missing category or plan type; numbers (the budget) always come from
the rules, because a model can misread "20k" but a regex cannot.
"""

import re
from dataclasses import dataclass, field

from app.domain.requirements import BY_KEY, CATEGORY_GROUP, REQUIREMENTS
from app.services.llm import LlmGateway

CATEGORY_WORDS: dict[str, tuple[str, ...]] = {
    "motor_bike": (r"\bbikes?\b", r"two[\s-]*wheeler", r"scooter", r"motorcycle", r"\bscooty\b"),
    "motor_car": (r"\bcars?\b", r"four[\s-]*wheeler", r"\bsuv\b", r"sedan", r"hatchback"),
    "term_life": (r"\bterm\b", r"life\s*(insurance|cover|plan)", r"\blife\b"),
    "health": (
        r"health",
        r"medical",
        r"mediclaim",
        r"hospital",
        r"senior",
        r"parents?\b",
        r"family\s*floater",
    ),
}
PLAN_WORDS: dict[str, tuple[str, ...]] = {
    "senior_citizen": (
        r"senior",
        r"parents?\b",
        r"elderly",
        r"old\s*age",
        r"\b6\d\+?\s*(years|yrs)",
    ),
    "family_floater": (r"family", r"floater", r"spouse", r"\bwife\b", r"\bkids?\b", r"children"),
    "third_party": (r"third[\s-]*party", r"\btp\b only"),
    "own_damage": (r"own[\s-]*damage", r"\bod\b only"),
    "comprehensive": (r"comprehensive", r"full\s*cover"),
}
PLAN_CATEGORY = {
    "senior_citizen": "health",
    "family_floater": "health",
    "third_party": "motor",
    "own_damage": "motor",
    "comprehensive": "motor",
    "individual": "health",
    "level_term": "term_life",
    "return_of_premium": "term_life",
}

_AMOUNT = r"(?:₹|rs\.?|inr)?\s*([\d][\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l|crores?|cr)?\b"
_BUDGET_PREFIX = re.compile(
    r"(?:under|below|less\s*than|up\s*to|upto|within|max(?:imum)?|budget(?:\s*of)?|not\s*more\s*than|<)"
    r"\s*" + _AMOUNT
)
_AMOUNT_PER_YEAR = re.compile(
    r"(?:₹|rs\.?|inr)\s*([\d][\d,]*(?:\.\d+)?)\s*(k|thousand|lakhs?|lacs?|l|crores?|cr)?"
    r"\s*(?:per\s*year|/\s*year|a\s*year|annually|p\.?a\.?|premium)"
)
_MULTIPLIER = {
    "k": 1_000,
    "thousand": 1_000,
    "l": 100_000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "lac": 100_000,
    "lacs": 100_000,
    "cr": 10_000_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
}


@dataclass(slots=True)
class Intent:
    text: str
    category: str | None = None
    plan_type: str | None = None
    max_premium_paise: int | None = None
    requirements: list[str] = field(default_factory=list)
    source: str = "rules"


def parse_budget_paise(text: str) -> int | None:
    """``under 20k`` / ``below Rs 1.5 lakh`` / ``₹12,000 per year`` -> paise."""
    match = _BUDGET_PREFIX.search(text) or _AMOUNT_PER_YEAR.search(text)
    if not match:
        return None
    number, unit = match.group(1).replace(",", ""), (match.group(2) or "").lower()
    rupees = float(number) * _MULTIPLIER.get(unit, 1)
    if rupees < 100:  # "under 5" is not a premium; ignore rather than guess
        return None
    return round(rupees) * 100


def _first_match(words: dict[str, tuple[str, ...]], text: str) -> str | None:
    for key, patterns in words.items():
        if any(re.search(p, text) for p in patterns):
            return key
    return None


def understand_with_rules(query: str) -> Intent:
    text = query.lower()
    intent = Intent(text=query, max_premium_paise=parse_budget_paise(text))
    intent.category = _first_match(CATEGORY_WORDS, text)
    plan = _first_match(PLAN_WORDS, text)
    intent.requirements = [r.key for r in REQUIREMENTS if r.mentioned_in(text)]
    if intent.category is None and intent.requirements:
        groups = {BY_KEY[k].category for k in intent.requirements}
        if groups == {"health"}:
            intent.category = "health"
        elif groups == {"term_life"}:
            intent.category = "term_life"
        elif groups == {"motor"}:
            intent.category = "motor_car"  # "zero dep" alone usually means a car
    if plan and intent.category is None and PLAN_CATEGORY[plan] == "health":
        intent.category = "health"
    if plan and intent.category and CATEGORY_GROUP[intent.category] == PLAN_CATEGORY[plan]:
        intent.plan_type = plan
    _keep_applicable(intent)
    return intent


def _keep_applicable(intent: Intent) -> None:
    if intent.category:
        group = CATEGORY_GROUP[intent.category]
        intent.requirements = [k for k in intent.requirements if BY_KEY[k].category == group]
    intent.requirements = list(dict.fromkeys(intent.requirements))


_SYSTEM = (
    "You convert an insurance search query into JSON. Reply with ONE JSON object only: "
    '{"category": one of [health, motor_car, motor_bike, term_life] or null, '
    '"plan_type": one of [individual, family_floater, senior_citizen, comprehensive, '
    "third_party, own_damage, level_term, return_of_premium] or null, "
    '"requirements": list of keys chosen ONLY from the allowed list}. '
    "Do not invent keys. Do not output budgets."
)


def understand(query: str, llm: LlmGateway) -> Intent:
    """Rules first; the model may fill gaps and add allowed requirements."""
    intent = understand_with_rules(query)
    if not llm.available:
        return intent
    allowed = ", ".join(f"{r.key} ({r.label})" for r in REQUIREMENTS)
    data = llm.ask_json(_SYSTEM, f"Allowed requirement keys: {allowed}\nQuery: {query}")
    if data is None:
        return intent
    category = data.get("category")
    if intent.category is None and category in CATEGORY_GROUP:
        intent.category = category
    plan = data.get("plan_type")
    if intent.plan_type is None and isinstance(plan, str) and intent.category:
        group = CATEGORY_GROUP[intent.category]
        if PLAN_CATEGORY.get(plan) == group:
            intent.plan_type = plan
    extra = data.get("requirements")
    if isinstance(extra, list):
        intent.requirements += [k for k in extra if isinstance(k, str) and k in BY_KEY]
    _keep_applicable(intent)
    intent.source = "rules+llm"
    return intent
