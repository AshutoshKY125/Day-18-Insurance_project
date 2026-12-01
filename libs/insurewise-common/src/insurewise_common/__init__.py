"""Shared building blocks for InsureWise microservices.

Only cross-cutting, business-agnostic code belongs here: logging, request IDs, error
envelopes, internal authentication, health checks, money helpers, pagination and HTTP
clients. Business rules (pricing, clauses, orders...) must stay inside the service that
owns them, otherwise this package turns into a "distributed monolith".

Framework-specific helpers live in ``insurewise_common.fastapi_support`` and
``insurewise_common.flask_support`` so a Flask service never has to install FastAPI and
vice versa.
"""

__version__ = "0.1.0"
