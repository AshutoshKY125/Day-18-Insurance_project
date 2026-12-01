# syntax=docker/dockerfile:1
# vehicle-status-service image (Flask). Build from the repo root:
#   docker build -f services/vehicle-status-service/Dockerfile -t insurewise/vehicle-status-service .
# The pattern is explained line by line in services/order-service/Dockerfile and chapter 08.

FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/vehicle-status-service/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[flask,db]"

FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
COPY data/fixtures /srv/insurewise/data/fixtures
WORKDIR /srv/insurewise/services/vehicle-status-service
COPY services/vehicle-status-service/alembic.ini ./
COPY services/vehicle-status-service/alembic ./alembic
COPY services/vehicle-status-service/app ./app
USER insurewise
EXPOSE 8004
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8004/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
# gunicorn, not "flask run": the Flask dev server is single-threaded and not for production.
# "app.main:create_app()" tells gunicorn to call the app factory. 2 worker PROCESSES let
# one request wait on the database while another is served.
CMD ["gunicorn", "--bind", "0.0.0.0:8004", "--workers", "2", "--access-logfile", "-", "app.main:create_app()"]
