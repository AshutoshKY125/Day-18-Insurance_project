"""Framework-independent health/readiness logic.

* **Liveness** (``/health``): "is the process alive?" If it fails, the orchestrator
  (Docker/Kubernetes) restarts the container. It must NOT check dependencies, otherwise a
  database outage would make every service restart over and over.
* **Readiness** (``/ready``): "can I serve traffic right now?" It checks dependencies such
  as the database. If it fails, the load balancer stops sending traffic but leaves the
  process running.
"""

import logging
from collections.abc import Callable, Mapping
from typing import Any

logger = logging.getLogger(__name__)

#: A check returns normally when healthy and raises any exception when not.
ReadinessCheck = Callable[[], None]


def run_checks(checks: Mapping[str, ReadinessCheck]) -> tuple[bool, dict[str, str]]:
    """Run every check; return ``(all_ok, {name: "ok" | "fail"})``."""
    results: dict[str, str] = {}
    for name, check in checks.items():
        try:
            check()
            results[name] = "ok"
        except Exception:  # a readiness probe must never crash: report the failure instead
            logger.warning("readiness check failed", extra={"check": name}, exc_info=True)
            results[name] = "fail"
    return all(v == "ok" for v in results.values()), results


def sqlalchemy_check(engine: Any) -> ReadinessCheck:
    """Build a check that runs ``SELECT 1`` against a SQLAlchemy engine."""

    def check() -> None:
        from sqlalchemy import text  # imported lazily: the gateway has no database

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    return check
