"""Blob storage: the in-memory store, name checks and the Azure adapter's error mapping."""

from types import SimpleNamespace
from typing import Any

import pytest
from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError, ServiceRequestError

from insurewise_common.blob import (
    AzureBlobStore,
    BlobStoreError,
    InMemoryBlobStore,
    build_blob_store,
    check_name,
)


def test_in_memory_round_trip() -> None:
    store = InMemoryBlobStore()
    store.put("analyses/a.pdf", b"%PDF-1", "application/pdf")
    assert store.get("analyses/a.pdf") == b"%PDF-1"
    store.delete("analyses/a.pdf")
    store.delete("analyses/a.pdf")  # deleting twice is fine
    assert store.get("analyses/a.pdf") is None


def test_in_memory_simulated_outage() -> None:
    store = InMemoryBlobStore(fail=True)
    with pytest.raises(BlobStoreError):
        store.get("x.pdf")


@pytest.mark.parametrize("name", ["../etc/passwd", "/abs.pdf", "a b.pdf", "", "a/../b.pdf"])
def test_unsafe_names_are_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        check_name(name)


def test_build_returns_none_when_not_configured() -> None:
    assert build_blob_store("", "c") is None
    assert build_blob_store("   ", "c") is None
    assert build_blob_store(None, "c") is None


def test_build_accepts_azurite_shortcut() -> None:
    store = build_blob_store("UseDevelopmentStorage=true", "policy-documents")
    assert isinstance(store, AzureBlobStore)


class FakeContainer:
    """Stands in for azure.storage.blob.ContainerClient (no network)."""

    def __init__(self, error: Exception | None = None, exists: bool = False) -> None:
        self.error = error
        self.exists = exists
        self.blobs: dict[str, bytes] = {}
        self.created = 0

    def create_container(self) -> None:
        self.created += 1
        if self.exists:
            raise ResourceExistsError("exists")

    def upload_blob(self, name: str, data: bytes, **_: Any) -> None:
        if self.error:
            raise self.error
        self.blobs[name] = data

    def download_blob(self, name: str) -> SimpleNamespace:
        if self.error:
            raise self.error
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        return SimpleNamespace(readall=lambda: self.blobs[name])

    def delete_blob(self, name: str) -> None:
        if self.error:
            raise self.error
        if name not in self.blobs:
            raise ResourceNotFoundError("missing")
        del self.blobs[name]


def test_azure_store_round_trip_creates_container_once() -> None:
    container = FakeContainer(exists=True)
    store = AzureBlobStore(container)  # type: ignore[arg-type]
    store.put("a.pdf", b"1", "application/pdf")
    store.put("b.pdf", b"2", "application/pdf")
    assert container.created == 1
    assert store.get("a.pdf") == b"1"
    assert store.get("missing.pdf") is None
    store.delete("a.pdf")
    store.delete("a.pdf")
    assert store.get("a.pdf") is None


@pytest.mark.parametrize("operation", ["put", "get", "delete"])
def test_azure_store_maps_outages_to_blob_store_error(operation: str) -> None:
    store = AzureBlobStore(FakeContainer(error=ServiceRequestError("refused")))  # type: ignore[arg-type]
    store._container_ready = True
    call = {
        "put": lambda: store.put("a.pdf", b"1", "application/pdf"),
        "get": lambda: store.get("a.pdf"),
        "delete": lambda: store.delete("a.pdf"),
    }[operation]
    with pytest.raises(BlobStoreError):
        call()


def test_attachment_disposition_is_latin1_safe() -> None:
    from insurewise_common.headers import attachment_disposition

    value = attachment_disposition('पॉलिसी "a".pdf')
    value.encode("latin-1")  # would raise if a header could not be sent
    assert value.startswith('attachment; filename="')
    assert "filename*=UTF-8''" in value
    assert attachment_disposition("policy.pdf") == (
        "attachment; filename=\"policy.pdf\"; filename*=UTF-8''policy.pdf"
    )


def test_temporary_url_only_for_real_azure() -> None:
    assert InMemoryBlobStore().temporary_url("a.pdf") is None
    azurite = build_blob_store("UseDevelopmentStorage=true", "c")
    assert azurite is not None and azurite.temporary_url("a.pdf") is None
    fake_key = "a2V5" * 22  # base64-looking dummy key; nothing is called
    azure = build_blob_store(
        f"DefaultEndpointsProtocol=https;AccountName=demo;AccountKey={fake_key};"
        "EndpointSuffix=core.windows.net",
        "kyc",
    )
    url = azure.temporary_url("x/selfie.jpg", minutes=5)
    assert url.startswith("https://demo.blob.core.windows.net/kyc/x/selfie.jpg?")
    assert "sp=r" in url and "se=" in url and "sig=" in url
