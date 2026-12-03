import httpx

from tests.conftest import INTERNAL_KEY, make_token

LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"


# ----------------------------------------------------------------------------- forwarding
def test_health_does_not_need_upstreams(client):
    assert client.get("/health").json() == {"status": "ok", "service": "api-gateway"}


def test_public_route_is_forwarded_with_trusted_headers(client, auth_upstream):
    route = auth_upstream.post(LOGIN).mock(
        return_value=httpx.Response(200, json={"tokens": "ok"}, headers={"X-Upstream": "auth"})
    )
    response = client.post(
        LOGIN,
        json={"email": "a@b.in", "password": "x"},
        headers={"X-Request-ID": "trace-123", "Authorization": "Bearer whatever"},
    )

    assert response.status_code == 200
    assert response.json() == {"tokens": "ok"}
    assert response.headers["X-Upstream"] == "auth"
    assert response.headers["X-Request-ID"] == "trace-123"

    sent = route.calls.last.request
    assert sent.headers["X-Internal-Key"] == INTERNAL_KEY
    assert sent.headers["X-Request-ID"] == "trace-123"
    assert sent.headers["X-Forwarded-For"] == "testclient"
    assert "authorization" not in sent.headers  # the JWT never leaves the gateway
    assert sent.content == b'{"email":"a@b.in","password":"x"}'


def test_client_cannot_spoof_identity_or_internal_key(client, auth_upstream):
    route = auth_upstream.post(LOGIN).mock(return_value=httpx.Response(200, json={}))
    client.post(
        LOGIN,
        json={},
        headers={"X-User-Id": "1", "X-User-Role": "admin", "X-Internal-Key": "guess"},
    )
    sent = route.calls.last.request
    assert "x-user-id" not in sent.headers
    assert "x-user-role" not in sent.headers
    assert sent.headers["X-Internal-Key"] == INTERNAL_KEY


def test_query_string_is_forwarded(client, auth_upstream):
    route = auth_upstream.get("/api/v1/auth/check").mock(return_value=httpx.Response(204))
    client.get("/api/v1/auth/check?email=a%40b.in&x=1")
    assert route.calls.last.request.url.query == b"email=a%40b.in&x=1"


def test_upstream_error_envelope_is_passed_through(client, auth_upstream):
    envelope = {"error": {"code": "INVALID_CREDENTIALS", "message": "nope", "details": {}}}
    auth_upstream.post(LOGIN).mock(return_value=httpx.Response(401, json=envelope))
    response = client.post(LOGIN, json={})
    assert response.status_code == 401
    assert response.json() == envelope


# -------------------------------------------------------------------------- authentication
def test_required_route_without_token_is_401_and_not_forwarded(client, auth_upstream):
    route = auth_upstream.get(ME)
    response = client.get(ME)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_REQUIRED"
    assert response.headers["WWW-Authenticate"].startswith("Bearer")
    assert not route.called


def test_required_route_with_token_forwards_identity(client, auth_upstream):
    route = auth_upstream.get(ME).mock(return_value=httpx.Response(200, json={"id": 7}))
    response = client.get(ME, headers={"Authorization": f"Bearer {make_token('7', 'admin')}"})
    assert response.status_code == 200
    sent = route.calls.last.request
    assert sent.headers["X-User-Id"] == "7"
    assert sent.headers["X-User-Role"] == "admin"


def test_expired_token_gets_token_expired_code(client, auth_upstream):
    from datetime import timedelta

    token = make_token(expires_in=timedelta(minutes=-1))
    response = client.get(ME, headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "TOKEN_EXPIRED"


def test_public_route_ignores_tokens_even_invalid_ones(client, auth_upstream):
    route = auth_upstream.post(LOGIN).mock(return_value=httpx.Response(200, json={}))
    response = client.post(LOGIN, json={}, headers={"Authorization": "Bearer garbage"})
    assert response.status_code == 200
    assert "x-user-id" not in route.calls.last.request.headers


# --------------------------------------------------------------------------- route safety
def test_unknown_and_internal_routes_are_404(client):
    for path in ("/api/v1/nothing", "/api/v1/internal/users/1"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"


def test_path_traversal_is_400(client, auth_upstream):
    # %2e%2e is a URL-encoded "..": the server decodes it before our route check sees it.
    response = client.get("/api/v1/auth/%2e%2e/internal/users/1")
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_PATH"
    assert not auth_upstream.calls


# ---------------------------------------------------------------------- upstream failures
def test_upstream_down_is_503_with_retry_after(client, auth_upstream):
    auth_upstream.post(LOGIN).mock(side_effect=httpx.ConnectError("refused"))
    response = client.post(LOGIN, json={})
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "UPSTREAM_UNAVAILABLE"
    assert response.json()["error"]["details"] == {"service": "auth"}
    assert response.headers["Retry-After"] == "5"


def test_upstream_slow_is_504(client, auth_upstream):
    auth_upstream.post(LOGIN).mock(side_effect=httpx.ReadTimeout("slow"))
    response = client.post(LOGIN, json={})
    assert response.status_code == 504
    assert response.json()["error"]["code"] == "GATEWAY_TIMEOUT"


def test_upstream_protocol_error_is_502(client, auth_upstream):
    auth_upstream.post(LOGIN).mock(side_effect=httpx.RemoteProtocolError("garbage"))
    response = client.post(LOGIN, json={})
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "BAD_GATEWAY"


# ----------------------------------------------------------------------------- limits
def test_login_rate_limit(make_client, auth_upstream):
    client = make_client(rate_limit_auth_per_minute=3)
    auth_upstream.post(LOGIN).mock(return_value=httpx.Response(200, json={}))
    auth_upstream.get(ME).mock(return_value=httpx.Response(200, json={}))

    statuses = [client.post(LOGIN, json={}).status_code for _ in range(4)]
    assert statuses == [200, 200, 200, 429]

    blocked = client.post(LOGIN, json={})
    assert blocked.json()["error"]["code"] == "RATE_LIMITED"
    assert int(blocked.headers["Retry-After"]) >= 1

    # Other routes use a different bucket and still work.
    me = client.get(ME, headers={"Authorization": f"Bearer {make_token()}"})
    assert me.status_code == 200


def test_body_too_large_is_413(make_client, auth_upstream):
    client = make_client(max_body_bytes=1024)
    route = auth_upstream.post(LOGIN)
    response = client.post(LOGIN, content=b"x" * 2048)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"
    assert not route.called


def test_chunked_body_without_length_is_counted(make_client, auth_upstream):
    client = make_client(max_body_bytes=1024)

    def chunks():
        for _ in range(5):
            yield b"y" * 300

    response = client.post(LOGIN, content=chunks())
    assert response.status_code == 413


# --------------------------------------------------------------------- browser concerns
def test_cors_preflight_for_allowed_origin(client):
    response = client.options(
        LOGIN,
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type,authorization",
        },
    )
    assert response.status_code == 200
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"


def test_pdf_download_name_is_readable_cross_origin(client, auth_upstream):
    """The frontend (another origin) must be able to read Content-Disposition."""
    disposition = 'attachment; filename="IW-HLT-2026-000042.pdf"'
    auth_upstream.post(LOGIN).mock(
        return_value=httpx.Response(
            200,
            content=b"%PDF-1.7",
            headers={"Content-Type": "application/pdf", "Content-Disposition": disposition},
        )
    )
    response = client.post(LOGIN, headers={"Origin": "http://localhost:5173"})
    assert response.content == b"%PDF-1.7"
    assert response.headers["content-disposition"] == disposition
    exposed = response.headers["access-control-expose-headers"].lower()
    assert "content-disposition" in exposed


def test_cors_rejects_unknown_origin(client):
    response = client.options(
        LOGIN,
        headers={"Origin": "https://evil.example", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in response.headers


def test_security_headers_on_every_response(client, auth_upstream):
    auth_upstream.post(LOGIN).mock(return_value=httpx.Response(200, json={}))
    for response in (
        client.get("/health"),
        client.get("/api/v1/nothing"),
        client.post(LOGIN, json={}),
    ):
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["X-Frame-Options"] == "DENY"
        assert response.headers["Cache-Control"] == "no-store"


def test_upstream_cache_control_is_respected(client, auth_upstream):
    auth_upstream.get("/api/v1/auth/policy").mock(
        return_value=httpx.Response(200, json={}, headers={"Cache-Control": "public, max-age=60"})
    )
    response = client.get("/api/v1/auth/policy")
    assert response.headers["Cache-Control"] == "public, max-age=60"
