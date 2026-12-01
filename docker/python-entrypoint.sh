#!/bin/sh
# Entrypoint for every Python service image.
#
#   1. apply database migrations (if the service has a database)
#   2. optionally load demo data (RUN_SEED=true; every seed is idempotent)
#   3. replace this shell with the server ("exec"), so the server becomes PID 1 and
#      receives Docker's SIGTERM directly for a graceful shutdown.
#
# It runs inside a Linux container, so it is POSIX sh (CLAUDE.md's PowerShell rule is for
# commands people type on Windows).
set -eu

if [ -f alembic.ini ] && [ "${RUN_MIGRATIONS:-true}" = "true" ]; then
    echo "[entrypoint] alembic upgrade head"
    alembic upgrade head
fi

if [ "${RUN_SEED:-false}" = "true" ] && [ -f app/seed.py ]; then
    echo "[entrypoint] python -m app.seed"
    python -m app.seed
fi

echo "[entrypoint] starting: $*"
exec "$@"
