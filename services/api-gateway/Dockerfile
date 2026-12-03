# syntax=docker/dockerfile:1
# api-gateway image. Build from the repo root:
#   docker build -f services/api-gateway/Dockerfile -t insurewise/api-gateway .
# The pattern is explained line by line in services/order-service/Dockerfile and chapter 08.
# No database, so no migrations: the entrypoint skips them (there is no alembic.ini).

FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/api-gateway/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[fastapi]"

FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
# The only writable folder: the admin access log (a named volume keeps it across restarts).
RUN mkdir -p /srv/insurewise/audit && chown insurewise /srv/insurewise/audit
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
WORKDIR /srv/insurewise/services/api-gateway
COPY services/api-gateway/app ./app
USER insurewise
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
