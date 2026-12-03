# syntax=docker/dockerfile:1
# claims-service image. Build from the REPO ROOT, because the shared library lives outside
# this folder:
#   docker build -f services/claims-service/Dockerfile -t insurewise/claims-service .

# ---- stage 1: build a virtualenv holding every dependency -----------------------------
FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
# Requirements before code: Docker caches this layer until requirements.txt changes, so
# editing app code rebuilds in seconds instead of re-downloading every package.
COPY services/claims-service/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[fastapi,db,blob]"

# ---- stage 2: the runtime image (no pip cache, no build leftovers) --------------------
FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
# Never run as root: if the app is compromised, the attacker is an unprivileged user.
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
# Same layout as the repository, so config.py's REPO_ROOT logic works unchanged.
WORKDIR /srv/insurewise/services/claims-service
COPY services/claims-service/alembic.ini ./
COPY services/claims-service/alembic ./alembic
COPY services/claims-service/app ./app
# Code stays owned by root and read-only for the app user.
USER insurewise
EXPOSE 8010
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8010/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8010", "--no-server-header"]
