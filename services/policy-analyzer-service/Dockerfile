# syntax=docker/dockerfile:1
# policy-analyzer-service image. Build from the repo root:
#   docker build -f services/policy-analyzer-service/Dockerfile -t insurewise/policy-analyzer-service .
#   docker build --build-arg WITH_SAMPLES=false ...   # lean production image, no demo seed
# The pattern is explained line by line in services/order-service/Dockerfile and chapter 08.

FROM python:3.14.10-slim-bookworm AS build
# Build argument: the demo seed renders sample PDFs with reportlab, a DEV dependency. It is
# installed only when WITH_SAMPLES=true (docker-compose sets it); a production image skips it.
ARG WITH_SAMPLES=false
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/policy-analyzer-service/requirements.txt /tmp/requirements.txt
COPY services/policy-analyzer-service/requirements-dev.txt /tmp/requirements-dev.txt
RUN pip install -r /tmp/requirements.txt
# The reportlab version is read from requirements-dev.txt: one source of truth for the pin.
RUN if [ "$WITH_SAMPLES" = "true" ]; then \
        grep '^reportlab==' /tmp/requirements-dev.txt > /tmp/samples.txt && \
        pip install -r /tmp/samples.txt; \
    fi
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[fastapi,db,blob]"

FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
# The seed writes the sample PDFs here: the only directory the app user may write to.
RUN mkdir -p /srv/insurewise/data/sample-policies && \
    chown insurewise /srv/insurewise/data/sample-policies
WORKDIR /srv/insurewise/services/policy-analyzer-service
COPY services/policy-analyzer-service/alembic.ini ./
COPY services/policy-analyzer-service/alembic ./alembic
COPY services/policy-analyzer-service/app ./app
USER insurewise
EXPOSE 8003
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8003/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8003", "--no-server-header"]
