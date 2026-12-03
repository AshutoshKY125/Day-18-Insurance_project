import threading

from app.api.deps import get_blob_store, get_gate, settings_dep
from app.config import get_settings
from app.main import app
from app.seed import seed
from app.services.analysis import AnalysisGate, safe_file_name
from insurewise_common.blob import InMemoryBlobStore
from tests.conftest import make_pdf

URL = "/api/v1/analyzer/analyses"


def _upload(client, pdf: bytes, name="policy.pdf", headers=None, **form):
    return client.post(
        URL, files={"file": (name, pdf, "application/pdf")}, data=form, headers=headers or {}
    )


# ------------------------------------------------------------------------------ analyse
def test_guest_gets_report_but_nothing_is_saved(client, sample_pdf, db):
    pdf, key = sample_pdf("health_02_budget")
    response = _upload(client, pdf)
    assert response.status_code == 200
    body = response.json()
    assert body["saved"] is False and body["id"] is None
    assert body["policy_type"] == "health"
    assert body["page_count"] >= 2
    rule_ids = {f["rule_id"] for f in body["findings"]}
    assert set(key["present"]) <= rule_ids
    assert body["summary"]["counts"]["high"] >= 2
    assert body["summary"]["headline"]
    assert body["disclaimer"]


def test_findings_explain_and_quote(client, sample_pdf):
    body = _upload(client, sample_pdf("health_02_budget")[0]).json()
    copay = next(f for f in body["findings"] if f["rule_id"] == "copayment")
    assert copay["value"] == "20%"
    assert copay["severity"] == "high"
    assert "20%" in copay["explanation"]
    assert "co-payment" in copay["evidence"][0]["quote"].lower()
    assert copay["evidence"][0]["page"] >= 1
    severities = [f["severity"] for f in body["findings"]]
    order = {"high": 0, "medium": 1, "low": 2, "good": 3}
    assert severities == sorted(severities, key=order.get)


def test_minimal_policy_lists_what_is_missing(client, sample_pdf):
    pdf, key = sample_pdf("health_06_minimal")
    body = _upload(client, pdf).json()
    assert sorted(m["rule_id"] for m in body["not_found"]) == key["expected_but_absent"]


def test_motor_policy_detected(client, sample_pdf):
    body = _upload(client, sample_pdf("motor_01_car_comprehensive")[0]).json()
    assert body["policy_type"] == "motor"
    assert any(f["rule_id"] == "parts_depreciation" for f in body["findings"])


def test_policy_type_hint_overrides_detection(client, sample_pdf):
    body = _upload(client, sample_pdf("health_02_budget")[0], policy_type="motor").json()
    assert body["policy_type"] == "motor"


# --------------------------------------------------------------------- upload safety
def test_not_a_pdf_is_rejected_despite_name(client):
    response = _upload(client, b"<html>not a pdf</html>", name="policy.pdf")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "NOT_A_PDF"


def test_too_large_is_413(client, sample_pdf):
    small = get_settings().model_copy(update={"max_upload_bytes": 2048})
    client.app.dependency_overrides[settings_dep] = lambda: small
    response = _upload(client, sample_pdf("health_02_budget")[0])
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"


def test_unrelated_document_is_unsupported(client):
    pdf = make_pdf("A recipe for mango pickle. Mix mustard seeds and chilli. " * 10)
    response = _upload(client, pdf)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_DOCUMENT"


def test_missing_file_is_422(client):
    assert client.post(URL, data={"policy_type": "auto"}).status_code == 422


def test_busy_analyser_returns_503_with_retry_after(client, sample_pdf):
    gate = AnalysisGate(limit=1, wait_seconds=0)
    client.app.dependency_overrides[get_gate] = lambda: gate
    hold = threading.Event()
    with gate.slot():  # someone else is analysing right now
        hold.set()
        response = _upload(client, sample_pdf("health_02_budget")[0])
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ANALYZER_BUSY"
    assert response.headers["Retry-After"] == "5"
    assert _upload(client, sample_pdf("health_02_budget")[0]).status_code == 200  # freed


def test_file_names_are_sanitised():
    assert safe_file_name("C:\\Users\\x\\..\\secret policy.pdf") == "secret policy.pdf"
    assert safe_file_name("../../etc/passwd") == "passwd"
    assert safe_file_name("<script>.pdf") == "_script_.pdf"
    assert safe_file_name(None) == "policy.pdf"
    assert len(safe_file_name("a" * 500 + ".pdf")) == 120


# ------------------------------------------------------------------------------ history
def test_logged_in_upload_is_saved_and_listed(client, sample_pdf, as_user):
    response = _upload(
        client, sample_pdf("health_02_budget")[0], name="my policy.pdf", headers=as_user(7)
    )
    assert response.status_code == 201
    saved = response.json()
    assert saved["saved"] is True and len(saved["id"]) == 36

    listing = client.get(URL, headers=as_user(7)).json()
    assert listing["total"] == 1
    assert listing["items"][0]["file_name"] == "my policy.pdf"
    assert listing["items"][0]["high_count"] == saved["summary"]["counts"]["high"]

    again = client.get(f"{URL}/{saved['id']}", headers=as_user(7)).json()
    assert again == saved


def test_reports_are_private(client, sample_pdf, as_user):
    saved = _upload(client, sample_pdf("health_02_budget")[0], headers=as_user(7)).json()
    other = client.get(f"{URL}/{saved['id']}", headers=as_user(8))
    assert other.status_code == 404  # not 403: don't confirm it exists
    assert client.get(URL, headers=as_user(8)).json()["total"] == 0
    assert client.delete(f"{URL}/{saved['id']}", headers=as_user(8)).status_code == 404


def test_delete_own_report(client, sample_pdf, as_user):
    saved = _upload(client, sample_pdf("health_02_budget")[0], headers=as_user(7)).json()
    assert client.delete(f"{URL}/{saved['id']}", headers=as_user(7)).status_code == 204
    assert client.get(f"{URL}/{saved['id']}", headers=as_user(7)).status_code == 404


# ------------------------------------------------------------------ kept originals (blob)
def _with_store(store):
    app.dependency_overrides[get_blob_store] = lambda: store
    return store


def test_original_is_not_kept_unless_asked(client, sample_pdf, as_user):
    store = _with_store(InMemoryBlobStore())
    saved = _upload(client, sample_pdf("health_02_budget")[0], headers=as_user(7)).json()
    assert saved["original_kept"] is False
    assert store.files == {}
    response = client.get(f"{URL}/{saved['id']}/original", headers=as_user(7))
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ORIGINAL_NOT_KEPT"


def test_guest_original_is_never_kept(client, sample_pdf):
    store = _with_store(InMemoryBlobStore())
    report = _upload(client, sample_pdf("health_02_budget")[0], keep_original="true").json()
    assert report["saved"] is False and report["original_kept"] is False
    assert store.files == {}


def test_kept_original_can_be_downloaded_by_owner_only(client, sample_pdf, as_user):
    store = _with_store(InMemoryBlobStore())
    pdf = sample_pdf("health_02_budget")[0]
    saved = _upload(client, pdf, name="पॉलिसी.pdf", headers=as_user(7), keep_original="true").json()
    assert saved["original_kept"] is True
    assert list(store.files) == [f"analyses/{saved['id']}.pdf"]

    listing = client.get(URL, headers=as_user(7)).json()
    assert listing["items"][0]["original_kept"] is True
    assert client.get(f"{URL}/{saved['id']}", headers=as_user(7)).json()["original_kept"]

    response = client.get(f"{URL}/{saved['id']}/original", headers=as_user(7))
    assert response.status_code == 200
    assert response.content == pdf
    assert response.headers["content-type"] == "application/pdf"
    assert response.headers["content-disposition"].startswith("attachment;")
    assert response.headers["cache-control"] == "private, no-store"

    assert client.get(f"{URL}/{saved['id']}/original", headers=as_user(8)).status_code == 404


def test_storage_outage_still_saves_the_report(client, sample_pdf, as_user):
    _with_store(InMemoryBlobStore(fail=True))
    response = _upload(
        client, sample_pdf("health_02_budget")[0], headers=as_user(7), keep_original="true"
    )
    assert response.status_code == 201
    assert response.json()["saved"] is True and response.json()["original_kept"] is False


def test_storage_switched_off_still_saves_the_report(client, sample_pdf, as_user):
    _with_store(None)
    saved = _upload(
        client, sample_pdf("health_02_budget")[0], headers=as_user(7), keep_original="true"
    ).json()
    assert saved["saved"] is True and saved["original_kept"] is False


def test_delete_also_erases_the_kept_pdf(client, sample_pdf, as_user):
    store = _with_store(InMemoryBlobStore())
    saved = _upload(
        client, sample_pdf("health_02_budget")[0], headers=as_user(7), keep_original="true"
    ).json()
    assert client.delete(f"{URL}/{saved['id']}", headers=as_user(7)).status_code == 204
    assert store.files == {}


def test_delete_waits_for_storage_when_it_is_down(client, sample_pdf, as_user):
    store = _with_store(InMemoryBlobStore())
    saved = _upload(
        client, sample_pdf("health_02_budget")[0], headers=as_user(7), keep_original="true"
    ).json()
    store.fail = True
    response = client.delete(f"{URL}/{saved['id']}", headers=as_user(7))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "STORAGE_UNAVAILABLE"
    store.fail = False  # report kept, so the user can retry
    assert client.delete(f"{URL}/{saved['id']}", headers=as_user(7)).status_code == 204
    assert store.files == {}


def test_download_when_storage_is_down_is_503(client, sample_pdf, as_user):
    store = _with_store(InMemoryBlobStore())
    saved = _upload(
        client, sample_pdf("health_02_budget")[0], headers=as_user(7), keep_original="true"
    ).json()
    store.fail = True
    response = client.get(f"{URL}/{saved['id']}/original", headers=as_user(7))
    assert response.status_code == 503


def test_history_requires_login(client):
    response = client.get(URL)
    assert response.status_code == 401


# ---------------------------------------------------------------------------- misc
def test_rules_catalogue_is_public_and_cacheable(client):
    response = client.get("/api/v1/analyzer/rules")
    assert response.status_code == 200
    assert len(response.json()) >= 25
    assert response.headers["Cache-Control"] == "public, max-age=3600"


def test_internal_key_required():
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/api/v1/analyzer/rules").status_code == 401


def test_seed_is_idempotent(db):
    assert seed(write_files=False) == 2
    assert seed(write_files=False) == 0
    assert seed(reset=True, write_files=False) == 2
