"""File (blob) storage behind one small interface: Azure Blob Storage, Azurite or memory.

Services store files such as uploaded policy PDFs and generated policy documents through
``BlobStore``. The same code talks to:

* **Azure Blob Storage**, when the connection string comes from the Azure portal;
* **Azurite**, Microsoft's local emulator of the same API, for local and Docker runs;
* **memory** (``InMemoryBlobStore``), in tests, so no emulator is needed.

Storage is an optional dependency for every caller: ``build_blob_store`` returns ``None``
when no connection string is configured, and every failure is raised as one exception type,
``BlobStoreError``, so a service can degrade gracefully instead of failing the request.

The Azure SDK (``azure-storage-blob``) is imported only when an Azure store is built, so it
is needed only by services installed with the ``[blob]`` extra.
"""

from __future__ import annotations

import contextlib
import logging
import re
from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:  # pragma: no cover - typing only
    from azure.storage.blob import ContainerClient

logger = logging.getLogger(__name__)

#: Connect and read timeouts (seconds). Never call a dependency without a timeout.
DEFAULT_CONNECT_TIMEOUT = 5
DEFAULT_READ_TIMEOUT = 20
#: The SDK retries transient failures itself; keep it short so a request never hangs long.
DEFAULT_RETRIES = 2
#: Hosts of local emulators: links to them are useless to services outside this computer.
LOCAL_HOSTS = ("127.0.0.1", "localhost", "azurite:")

# Blob names are built by our code, never from user input, but check anyway: letters,
# digits, "-", "_", "." and "/" separators, no "..", no leading slash.
_SAFE_NAME = re.compile(r"^(?!/)(?!.*\.\.)[A-Za-z0-9_./-]{1,512}$")


class BlobStoreError(Exception):
    """The storage could not be reached or refused the operation."""


class BlobStore(Protocol):
    """What a service needs from file storage. Names look like ``analyses/<uuid>.pdf``."""

    def put(self, name: str, data: bytes, content_type: str) -> None:
        """Store (or overwrite) a file."""
        ...

    def get(self, name: str) -> bytes | None:
        """Return the file's bytes, or ``None`` when it does not exist."""
        ...

    def delete(self, name: str) -> None:
        """Delete a file. Deleting a missing file is not an error."""
        ...

    def temporary_url(self, name: str, minutes: int = 10) -> str | None:
        """A short-lived read-only link for outside services, or None if unavailable."""
        ...


def check_name(name: str) -> str:
    """Return ``name`` unchanged, or raise ``ValueError`` if it is not a safe blob name."""
    if not _SAFE_NAME.match(name):
        raise ValueError(f"unsafe blob name: {name!r}")
    return name


class InMemoryBlobStore:
    """A dictionary pretending to be storage. For tests; ``fail=True`` simulates an outage."""

    def __init__(self, *, fail: bool = False) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}
        self.fail = fail

    def _check(self) -> None:
        if self.fail:
            raise BlobStoreError("storage unavailable (simulated)")

    def put(self, name: str, data: bytes, content_type: str) -> None:
        self._check()
        self.files[check_name(name)] = (data, content_type)

    def get(self, name: str) -> bytes | None:
        self._check()
        entry = self.files.get(check_name(name))
        return entry[0] if entry else None

    def delete(self, name: str) -> None:
        self._check()
        self.files.pop(check_name(name), None)

    def temporary_url(self, name: str, minutes: int = 10) -> str | None:
        return None  # nothing outside this process could open it


class AzureBlobStore:
    """Azure Blob Storage (or Azurite) through the official ``azure-storage-blob`` SDK.

    One instance per container. The container is created on first write if it does not
    exist, so a fresh storage account or a fresh Azurite needs no manual setup. Containers
    are created PRIVATE: files are only ever served through our own authenticated APIs.
    """

    def __init__(self, container: ContainerClient) -> None:
        self._container = container
        self._container_ready = False

    @classmethod
    def from_connection_string(
        cls,
        connection_string: str,
        container_name: str,
        *,
        connect_timeout: int = DEFAULT_CONNECT_TIMEOUT,
        read_timeout: int = DEFAULT_READ_TIMEOUT,
        retries: int = DEFAULT_RETRIES,
    ) -> AzureBlobStore:
        """Build a store from a connection string (Azure portal, or Azurite's well-known one)."""
        from azure.storage.blob import BlobServiceClient

        service = BlobServiceClient.from_connection_string(
            connection_string,
            connection_timeout=connect_timeout,
            read_timeout=read_timeout,
            retry_total=retries,
        )
        return cls(service.get_container_client(container_name))

    def temporary_url(self, name: str, minutes: int = 10) -> str | None:
        """A read-only link to one blob that expires after ``minutes`` (a SAS URL).

        For handing a file to an outside service (e.g. an AI model) without making the
        container public. Returns ``None`` when no such link can work: no account key in the
        credentials, or a local emulator (Azurite) that the outside service cannot reach.
        """
        from datetime import UTC, datetime, timedelta

        from azure.storage.blob import BlobSasPermissions, generate_blob_sas

        check_name(name)
        credential = getattr(self._container, "credential", None)
        account_key = getattr(credential, "account_key", None)
        url = self._container.url
        if not account_key or any(h in url for h in LOCAL_HOSTS):
            return None
        sas = generate_blob_sas(
            account_name=self._container.account_name,
            container_name=self._container.container_name,
            blob_name=name,
            account_key=account_key,
            permission=BlobSasPermissions(read=True),
            expiry=datetime.now(UTC) + timedelta(minutes=minutes),
        )
        return f"{url}/{name}?{sas}"

    def _ensure_container(self) -> None:
        from azure.core.exceptions import ResourceExistsError

        if self._container_ready:
            return
        with contextlib.suppress(ResourceExistsError):  # created earlier: fine
            self._container.create_container()
        self._container_ready = True

    def put(self, name: str, data: bytes, content_type: str) -> None:
        from azure.core.exceptions import AzureError
        from azure.storage.blob import ContentSettings

        check_name(name)
        try:
            self._ensure_container()
            self._container.upload_blob(
                name,
                data,
                overwrite=True,
                content_settings=ContentSettings(content_type=content_type),
            )
        except AzureError as exc:
            raise BlobStoreError(f"could not store {name}: {type(exc).__name__}") from exc

    def get(self, name: str) -> bytes | None:
        from azure.core.exceptions import AzureError, ResourceNotFoundError

        check_name(name)
        try:
            return self._container.download_blob(name).readall()
        except ResourceNotFoundError:
            return None  # the blob (or the whole container) does not exist yet
        except AzureError as exc:
            raise BlobStoreError(f"could not read {name}: {type(exc).__name__}") from exc

    def delete(self, name: str) -> None:
        from azure.core.exceptions import AzureError, ResourceNotFoundError

        check_name(name)
        try:
            self._container.delete_blob(name)
        except ResourceNotFoundError:
            return
        except AzureError as exc:
            raise BlobStoreError(f"could not delete {name}: {type(exc).__name__}") from exc


def build_blob_store(connection_string: str | None, container_name: str) -> BlobStore | None:
    """The configured store, or ``None`` when storage is switched off (empty string)."""
    if not connection_string or not connection_string.strip():
        logger.info("blob storage disabled: no connection string configured")
        return None
    return AzureBlobStore.from_connection_string(connection_string.strip(), container_name)
