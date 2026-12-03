"""Admin access log: who looked at or changed customer data, when, and why.

Every request to an admin route passes through the gateway, so one append-only record here
covers all services: time, admin id, method, path, response status, request id and the reason
the admin gave (``X-Access-Reason`` header, required by services for revealing personal data).

Stored as JSON Lines (one JSON object per line) in a file: append-only by construction, easy
to read, rotate or ship to a log store. With several gateway instances each writes its own file;
a central log store is the production upgrade (ADR 0022).
"""

import json
import re
import threading
from collections import deque
from dataclasses import asdict, dataclass
from pathlib import Path

from insurewise_common.clock import utcnow

ACCESS_REASON_HEADER = "X-Access-Reason"
MAX_REASON = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class AccessEntry:
    at: str
    admin_id: int
    method: str
    path: str
    query: str
    status: int
    reason: str | None
    request_id: str


def clean_reason(raw: str | None) -> str | None:
    """Single line, no control characters (log injection), bounded length."""
    if not raw:
        return None
    text = _CONTROL.sub(" ", raw).strip()
    return text[:MAX_REASON] or None


class AdminAccessLog:
    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def record(
        self,
        *,
        admin_id: int,
        method: str,
        path: str,
        query: str,
        status: int,
        reason: str | None,
        request_id: str,
    ) -> None:
        entry = AccessEntry(
            at=utcnow().isoformat(),
            admin_id=admin_id,
            method=method,
            path=path,
            query=query[:300],
            status=status,
            reason=clean_reason(reason),
            request_id=request_id,
        )
        line = json.dumps(asdict(entry), ensure_ascii=False)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as f:  # append-only
                f.write(line + "\n")

    def tail(self, limit: int) -> list[dict]:
        """The newest ``limit`` entries, newest first."""
        if not self._path.exists():
            return []
        with self._lock, self._path.open(encoding="utf-8") as f:
            last = deque(f, maxlen=limit)
        return [json.loads(line) for line in reversed(last) if line.strip()]
