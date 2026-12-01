# syntax=docker/dockerfile:1
# catalogue-service image. Build from the repo root:
#   docker build -f services/catalogue-service/Dockerfile -t insurewise/catalogue-service .
# The pattern is explained line by line in services/order-service/Dockerfile and chapter 08.

FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/catalogue-service/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[fastapi,db]"

FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
# The seed reads the shared insurer list from data/fixtures (also used by vehicle-status).
COPY data/fixtures /srv/insurewise/data/fixtures
WORKDIR /srv/insurewise/services/catalogue-service
COPY services/catalogue-service/alembic.ini ./
COPY services/catalogue-service/alembic ./alembic
COPY services/catalogue-service/app ./app
USER insurewise
EXPOSE 8002
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8002/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8002", "--no-server-header"]
