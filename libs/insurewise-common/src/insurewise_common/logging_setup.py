"""Structured JSON logging.

Every log line is one JSON object, for example::

    {"ts": "2026-12-01T10:15:02.123Z", "level": "INFO", "service": "auth-service",
     "logger": "app.api", "message": "user registered", "request_id": "9f2c...", "user_id": 7}

Machines (log aggregators such as Loki, ELK or CloudWatch) can filter on fields like
``request_id`` to show one request's journey across all services. Plain-text logs would
need fragile regex parsing to do the same.
"""

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from insurewise_common.context import get_request_id

# Attributes every LogRecord has. Anything else was passed through ``extra=`` by the caller
# and is copied into the JSON output.
_STANDARD_ATTRS = frozenset(
    vars(logging.LogRecord("", logging.INFO, "", 0, "", None, None)).keys()
) | {"message", "asctime", "taskName"}


class JsonFormatter(logging.Formatter):
    """Format a ``LogRecord`` as a single-line JSON object."""

    def __init__(self, service_name: str) -> None:
        super().__init__()
        self.service_name = service_name

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self.service_name,
            "logger": record.name,
            "message": record.getMessage(),
        }
        # Prefer an explicitly passed request_id (used by error handlers that run after the
        # middleware has finished), otherwise take it from the request context.
        request_id = getattr(record, "request_id", None) or get_request_id()
        if request_id:
            payload["request_id"] = request_id

        for key, value in vars(record).items():
            if key not in _STANDARD_ATTRS and key not in payload:
                payload[key] = value

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        # default=str turns non-JSON values (datetime, Decimal, UUID) into strings
        # instead of crashing the logger.
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(service_name: str, level: str = "INFO") -> None:
    """Send all logs (ours, uvicorn's, Flask's, SQLAlchemy's) to stdout as JSON.

    Twelve-factor apps write logs to stdout and let the platform (Docker, Kubernetes)
    collect them, instead of managing log files themselves.
    """
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter(service_name))

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())

    # Uvicorn and Werkzeug install their own plain-text handlers. Remove them and let their
    # records bubble up to the root JSON handler instead.
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access", "werkzeug"):
        framework_logger = logging.getLogger(name)
        framework_logger.handlers.clear()
        framework_logger.propagate = True

    # Our middleware writes one access line per request (with request_id and duration),
    # so the framework's own access log would only duplicate it.
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
    logging.getLogger("werkzeug").setLevel(logging.WARNING)
