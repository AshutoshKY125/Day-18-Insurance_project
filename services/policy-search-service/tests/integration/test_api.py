import json

from fastapi.testclient import TestClient

from app.deps import Container
from app.main import create_app
from app.services.ingestion import BrochureStore, ingest
from app.services.llm import LlmGateway
from tests.conftest import (
    INTERNAL_KEY,
    HashEmbedder,
    MemoryVectorStore,
    ScriptedChat,
    make_container,
)

FLAGSHIP = "Health insurance for senior citizens under ₹20,000 with no co-pay and short waiting"


def _all_lines(brochure):
    return {ln["n"]: ln["text"] for s in brochure["sections"] for ln in s["lines"]}


def _client(container: Container) -> TestClient:
    return TestClient(create_app(container), headers={"X-Internal-Key": INTERNAL_KEY})


def test_flagship_query_is_honest_about_partial_matches(client, brochures):
    body = client.post("/api/v1/search/policies", json={"query": FLAGSHIP}).json()
    assert body["intent"]["category"] == "health"
    assert body["intent"]["plan_type"] == "senior_citizen"
    assert body["mode"] == "basic"
    assert {r["plan_type"] for r in body["results"]} == {"senior_citizen"}
    assert not any(r["full_match"] for r in body["results"])
    assert any("closest matches" in note for note in body["notes"])
    by_slug = {b["product_slug"]: b for b in brochures}
    for result in body["results"]:
        lines = _all_lines(by_slug[result["product_slug"]])
        for reason in result["reasons"]:
            for ev in reason["evidence"]:
                assert lines[ev["n"]] == ev["text"]  # quoted verbatim, right line number


def test_full_matches_rank_first_with_evidence(client):
    body = client.post(
        "/api/v1/search/policies", json={"query": "car insurance with zero dep", "top": 10}
    ).json()
    results = body["results"]
    assert results[0]["full_match"]
    flags = [r["full_match"] for r in results]
    assert flags == sorted(flags, reverse=True)
    zero_dep = results[0]["reasons"][0]
    assert zero_dep["met"] and "Zero depreciation" in zero_dep["evidence"][0]["text"]


def test_budget_is_checked_against_premium(client):
    body = client.post(
        "/api/v1/search/policies", json={"query": "individual health plan under 8000"}
    ).json()
    for result in body["results"]:
        budget = result["reasons"][0]
        assert budget["key"] == "budget"
        assert budget["met"] == (result["indicative_premium_paise"] <= 800_000)


def test_query_without_requirements_shows_relevant_section(client):
    body = client.post("/api/v1/search/policies", json={"query": "bike insurance"}).json()
    assert body["results"][0]["reasons"][0]["key"] == "relevant"


def test_examples_and_validation(client):
    assert client.get("/api/v1/search/examples").json()["examples"]
    assert client.post("/api/v1/search/policies", json={"query": "x"}).status_code == 422


def test_internal_key_required(container):
    anonymous = TestClient(create_app(container))
    assert anonymous.post("/api/v1/search/policies", json={"query": "health"}).status_code == 401


def test_not_ready_until_indexed():
    empty = Container(BrochureStore(None), HashEmbedder(), MemoryVectorStore(), LlmGateway(None))
    response = _client(empty).post("/api/v1/search/policies", json={"query": "health plan"})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "SEARCH_INDEX_NOT_READY"


# ------------------------------------------------------------------------ follow-up Q&A
SENIOR = "sanjeevani-senior-care"


def test_ask_extractive_quotes_brochure(client, brochures):
    body = client.post(
        "/api/v1/search/ask", json={"product_slug": SENIOR, "question": "Is there any co-payment?"}
    ).json()
    assert body["grounded"] and body["mode"] == "basic"
    assert any("co-pay" in c["text"].lower() for c in body["citations"])


def test_ask_not_stated(client):
    body = client.post(
        "/api/v1/search/ask", json={"product_slug": SENIOR, "question": "Does it cover my yacht?"}
    ).json()
    assert body["grounded"] is False


def test_ask_unknown_product(client):
    response = client.post(
        "/api/v1/search/ask", json={"product_slug": "nope", "question": "co-pay?"}
    )
    assert response.status_code == 404


def _line_with(brochure, word):
    return next((n, t) for n, t in _all_lines(brochure).items() if word in t.lower())


def test_ask_with_model_verified_citation(brochures):
    senior = next(b for b in brochures if b["product_slug"] == SENIOR)
    n, text = _line_with(senior, "co-pay")
    reply = json.dumps({"answer": "Yes, there is a co-payment on every claim.", "lines": [n]})
    client = _client(make_container(brochures, ScriptedChat(lambda s, u: reply)))
    body = client.post(
        "/api/v1/search/ask", json={"product_slug": SENIOR, "question": "co-pay?"}
    ).json()
    assert body["mode"] == "ai" and body["citations"][0]["text"] == text


def test_ask_rejects_invented_line_or_number(brochures):
    for reply in (
        {"answer": "Yes.", "lines": [999]},  # line does not exist
        {"answer": "Co-pay is 7%.", "lines": [1]},  # number not in the cited line
    ):
        chat = ScriptedChat(lambda s, u, r=reply: json.dumps(r))
        client = _client(make_container(brochures, chat))
        body = client.post(
            "/api/v1/search/ask", json={"product_slug": SENIOR, "question": "Is there co-payment?"}
        ).json()
        assert body["mode"] == "basic"  # fell back to quoting the brochure


def test_search_summary_with_unverified_number_is_dropped(brochures):
    def reply(system, user):
        if "explain insurance search results" in system:
            slugs = [p["slug"] for p in json.loads(user)]
            return json.dumps(
                {"summaries": {slugs[0]: "Great plan.", slugs[1]: "Costs only 987654 rupees."}}
            )
        return json.dumps({"requirements": []})

    client = _client(make_container(brochures, ScriptedChat(reply)))
    body = client.post(
        "/api/v1/search/policies", json={"query": "car insurance with zero dep"}
    ).json()
    assert body["mode"] == "ai"
    assert body["results"][0]["summary"] == "Great plan."
    assert body["results"][1]["summary"] is None


# ---------------------------------------------------------------------------- ingestion
def test_reingest_is_incremental(brochures):
    container = make_container(brochures)
    chunks = container.index.count()
    report = ingest(brochures, container.store, container.embedder, container.index)
    assert (report.indexed, report.unchanged) == (0, 60)
    changed = [dict(brochures[0], content_hash="different"), *brochures[2:]]
    report = ingest(changed, container.store, container.embedder, container.index)
    assert (report.indexed, report.removed) == (1, 1)
    assert container.index.count() < chunks
    assert container.store.get(brochures[1]["product_slug"]) is None
