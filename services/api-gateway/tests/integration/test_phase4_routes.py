"""Phase 4 routes: the policy analyzer (optional auth, upload rate limit, longer timeout)."""

import httpx

from app.routing import AuthMode, match_route
from tests.conftest import make_token

ANALYZER = "http://analyzer.test"
UPLOAD = "/api/v1/analyzer/analyses"


def test_route_table():
    assert match_route(UPLOAD).auth is AuthMode.OPTIONAL
    assert match_route(UPLOAD).rate_limit == "upload"
    assert match_route("/api/v1/analyzer/rules").auth is AuthMode.PUBLIC


def test_guest_upload_is_forwarded_intact_without_identity(client, upstreams):
    route = upstreams.post(f"{ANALYZER}{UPLOAD}").mock(return_value=httpx.Response(200, json={}))
    pdf = b"%PDF-1.7 fake bytes \x00\x01\x02"
    response = client.post(UPLOAD, files={"file": ("p.pdf", pdf, "application/pdf")})
    assert response.status_code == 200
    sent = route.calls.last.request
    # Multipart body and its boundary header are passed through byte for byte.
    assert sent.headers["content-type"].startswith("multipart/form-data; boundary=")
    assert pdf in sent.content
    assert "x-user-id" not in sent.headers


def test_logged_in_upload_carries_identity(client, upstreams):
    route = upstreams.post(f"{ANALYZER}{UPLOAD}").mock(return_value=httpx.Response(201, json={}))
    response = client.post(
        UPLOAD,
        files={"file": ("p.pdf", b"%PDF-1.7", "application/pdf")},
        headers={"Authorization": f"Bearer {make_token('9')}"},
    )
    assert response.status_code == 201
    assert route.calls.last.request.headers["X-User-Id"] == "9"


def test_optional_route_still_rejects_a_bad_token(client, upstreams):
    route = upstreams.post(f"{ANALYZER}{UPLOAD}")
    response = client.post(
        UPLOAD, files={"file": ("p.pdf", b"%PDF")}, headers={"Authorization": "Bearer junk"}
    )
    assert response.status_code == 401
    assert not route.called


def test_upload_rate_limit(make_client, upstreams):
    client = make_client(rate_limit_upload_per_minute=2)
    upstreams.post(f"{ANALYZER}{UPLOAD}").mock(return_value=httpx.Response(200, json={}))
    statuses = [
        client.post(UPLOAD, files={"file": ("p.pdf", b"%PDF")}).status_code for _ in range(3)
    ]
    assert statuses == [200, 200, 429]


def test_reading_history_does_not_use_the_upload_bucket(make_client, upstreams):
    client = make_client(rate_limit_upload_per_minute=1)
    upstreams.post(f"{ANALYZER}{UPLOAD}").mock(return_value=httpx.Response(200, json={}))
    upstreams.get(f"{ANALYZER}{UPLOAD}").mock(return_value=httpx.Response(200, json={}))
    assert client.post(UPLOAD, files={"file": ("p.pdf", b"%PDF")}).status_code == 200
    assert client.post(UPLOAD, files={"file": ("p.pdf", b"%PDF")}).status_code == 429
    # The upload bucket is empty, but GET uses the default bucket.
    assert [client.get(UPLOAD).status_code for _ in range(3)] == [200, 200, 200]


def test_bucket_for_method():
    rule = match_route(UPLOAD)
    assert rule.bucket_for("post") == "upload"
    assert rule.bucket_for("GET") == "default"
    assert match_route("/api/v1/auth/login").bucket_for("GET") == "auth"  # no method filter


def test_analyzer_gets_a_longer_timeout(client):
    clients = client.app.state.upstreams
    assert clients["analyzer"].timeout.read == 30.0
    assert clients["auth"].timeout.read == 10.0
    assert clients["analyzer"].timeout.connect == 2.0  # connecting still fails fast
