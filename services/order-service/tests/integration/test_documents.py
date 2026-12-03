"""Policy certificate PDFs: created on first download, kept in blob storage, owner/admin only."""

import io

import pytest
from pypdf import PdfReader

from app.api.deps import get_blob_store
from app.main import app
from insurewise_common.blob import InMemoryBlobStore
from tests.conftest import USER, create, send_event

ADMIN = {"X-User-Id": "1", "X-User-Role": "admin"}


@pytest.fixture
def store() -> InMemoryBlobStore:
    fake = InMemoryBlobStore()
    app.dependency_overrides[get_blob_store] = lambda: fake
    return fake


def _issued(client) -> dict:
    order = create(client).json()
    send_event(client, order)
    return client.get(f"/api/v1/orders/{order['id']}", headers=USER).json()


def _text(pdf: bytes) -> str:
    return "".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf)).pages)


def test_first_download_renders_and_stores_the_certificate(client, store):
    order = _issued(client)
    response = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    number = order["policy"]["number"]
    safe = number.replace("/", "-")
    assert f'filename="{safe}.pdf"' in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "private, no-store"

    text = _text(response.content)
    assert number in text and order["order_ref"] in text
    assert "NOT a real insurance policy" in text
    assert list(store.files) == [f"policies/{order['id']}.pdf"]


def test_later_downloads_return_the_stored_file(client, store):
    order = _issued(client)
    store.put(f"policies/{order['id']}.pdf", b"%PDF-stored", "application/pdf")
    response = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert response.content == b"%PDF-stored"


def test_storage_down_or_off_still_gives_a_pdf(client, store):
    order = _issued(client)
    store.fail = True
    down = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert down.status_code == 200 and down.content.startswith(b"%PDF")

    app.dependency_overrides[get_blob_store] = lambda: None
    off = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert off.status_code == 200 and off.content == down.content  # deterministic


def test_no_document_before_the_policy_is_issued(client, store):
    order = create(client).json()
    response = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "POLICY_NOT_ISSUED"
    assert store.files == {}


def test_no_document_after_free_look_refund(client, store):
    order = _issued(client)
    client.post(f"/api/v1/orders/{order['id']}/cancel", headers=USER)
    response = client.get(f"/api/v1/orders/{order['id']}/document", headers=USER)
    assert response.status_code == 409


def test_documents_are_private_but_admins_can_download(client, store):
    order = _issued(client)
    other = client.get(f"/api/v1/orders/{order['id']}/document", headers={"X-User-Id": "8"})
    assert other.status_code == 404
    customer_on_admin = client.get(
        f"/api/v1/orders/admin/orders/{order['id']}/document", headers=USER
    )
    assert customer_on_admin.status_code == 403
    admin = client.get(f"/api/v1/orders/admin/orders/{order['id']}/document", headers=ADMIN)
    assert admin.status_code == 200 and admin.content.startswith(b"%PDF")
