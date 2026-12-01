"""Fire-and-forget client for notification-service (platform plumbing, like logging).

"Fire-and-forget" means: a failure to send an email must NEVER fail the business action
that triggered it. A policy that was paid for and issued stays issued even if the email
server is down. So ``send()`` never raises: it logs and returns ``False``.

Every message carries a ``dedupe_key`` (e.g. "policy_issued:<order id>"). If the same event
is processed twice (webhook retry, user double-click), notification-service stores and
sends the message only once.
"""

import logging
from typing import Any

import httpx

from insurewise_common.http_clients import build_sync_client
from insurewise_common.privacy import mask_email

logger = logging.getLogger(__name__)

ENDPOINT = "/api/v1/internal/notifications"


class NotificationClient:
    def __init__(self, base_url: str, internal_key: str, *, timeout_seconds: float = 3.0) -> None:
        self._http = build_sync_client(
            base_url, internal_key, timeout=httpx.Timeout(timeout_seconds, connect=1.0), retries=1
        )

    def send(
        self,
        template: str,
        *,
        dedupe_key: str,
        to_email: str | None,
        to_name: str | None = None,
        user_id: int | None = None,
        data: dict[str, Any] | None = None,
    ) -> bool:
        if not to_email:
            logger.warning("notification skipped: no address", extra={"template": template})
            return False
        payload = {
            "template": template,
            "channel": "email",
            "dedupe_key": dedupe_key,
            "user_id": user_id,
            "to": {"email": to_email, "name": to_name},
            "data": data or {},
        }
        try:
            response = self._http.post(ENDPOINT, json=payload)
            response.raise_for_status()
            return True
        except httpx.HTTPError as exc:
            # Logged, not raised: see module docstring. The email is lost, but the
            # policy is not. (A message queue would make even the email durable.)
            logger.warning(
                "notification failed",
                extra={
                    "template": template,
                    "to": mask_email(to_email),
                    "error": type(exc).__name__,
                },
            )
            return False

    def close(self) -> None:
        self._http.close()
