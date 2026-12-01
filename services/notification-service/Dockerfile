# syntax=docker/dockerfile:1
# notification-service image (Flask). Build from the repo root:
#   docker build -f services/notification-service/Dockerfile -t insurewise/notification-service .
# The pattern is explained line by line in services/order-service/Dockerfile and chapter 08.

FROM python:3.14.10-slim-bookworm AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
COPY services/notification-service/requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt
COPY libs/insurewise-common /tmp/insurewise-common
RUN pip install "/tmp/insurewise-common[flask,db]"

FROM python:3.14.10-slim-bookworm AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PATH="/opt/venv/bin:$PATH"
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin insurewise
COPY --from=build /opt/venv /opt/venv
COPY --chmod=0755 docker/python-entrypoint.sh /usr/local/bin/entrypoint
WORKDIR /srv/insurewise/services/notification-service
COPY services/notification-service/alembic.ini ./
COPY services/notification-service/alembic ./alembic
# app/ includes app/templates/email (the Jinja2 email templates).
COPY services/notification-service/app ./app
# The .eml outbox is the one place this service writes files. docker-compose mounts the
# repository's outbox folder here, so emails sent in Docker can be opened from Windows.
RUN mkdir outbox && chown insurewise outbox
USER insurewise
EXPOSE 8008
HEALTHCHECK --interval=10s --timeout=3s --start-period=30s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8008/ready', timeout=2)"]
ENTRYPOINT ["entrypoint"]
CMD ["gunicorn", "--bind", "0.0.0.0:8008", "--workers", "2", "--access-logfile", "-", "app.main:create_app()"]
