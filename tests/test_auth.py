import httpx
import pytest
from fastapi import HTTPException

from src.auth import get_current_principal
from src.auth import service

USER_ID = "db357a45-3275-46ea-bbda-554b51fd4fe7"
TOKENS = {"access_token": "access", "refresh_token": "refresh", "expires_in": 3600, "token_type": "bearer"}


@pytest.fixture
def upstream(monkeypatch):
    calls = []
    replies = []
    real_client = httpx.Client

    def handle(request):
        calls.append(request)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        code, body = reply
        return httpx.Response(code, json=body)

    monkeypatch.setattr(service.httpx, "Client", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))
    return calls, replies


def test_login_route(test_client, upstream):
    calls, replies = upstream
    replies.append((200, TOKENS))
    response = test_client.post("/api/v1/auth/token", data={"username": "owner@example.com", "password": "password123"})
    assert response.status_code == 200
    assert response.json() == TOKENS
    assert calls[0].url.path == "/auth/v1/token"
    assert calls[0].url.params["grant_type"] == "password"
    assert b'"email":"owner@example.com"' in calls[0].content
    assert "authorization" not in calls[0].headers


@pytest.mark.parametrize("code", [400, 401, 403])
def test_login_rejects_bad_password(test_client, upstream, code):
    upstream[1].append((code, {"msg": "internal details"}))
    response = test_client.post("/api/v1/auth/token", data={"username": "owner@example.com", "password": "bad"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert "internal details" not in response.text


def test_signup(test_client, upstream):
    calls, replies = upstream
    replies.append((200, {"id": USER_ID}))
    response = test_client.post("/api/v1/auth/signup", json={"email": "owner@example.com", "password": "password123"})
    assert response.status_code == 202
    assert "access_token" not in response.json()
    assert calls[0].url.path == "/auth/v1/signup"


@pytest.mark.parametrize("body", [
    {"email": "invalid", "password": "password123"},
    {"email": "owner@example.com", "password": "short"},
    {"email": "owner@example.com", "password": "password123", "tenant_id": "someone-else"},
])
def test_signup_validation(test_client, upstream, body):
    assert test_client.post("/api/v1/auth/signup", json=body).status_code == 422
    assert not upstream[0]


def test_principal_ignores_editable_metadata(upstream):
    calls, replies = upstream
    replies.append((200, {"id": USER_ID, "email": "owner@example.com", "email_confirmed_at": "2026-01-01", "user_metadata": {"tenant_id": "victim"}}))
    assert get_current_principal("verified-token") == {"username": "owner@example.com", "tenant_id": USER_ID}
    assert calls[0].headers["authorization"] == "Bearer verified-token"


@pytest.mark.parametrize("user", [{}, {"id": "bad", "email": "a@example.com"}, {"id": USER_ID, "email": "a@example.com"}])
def test_invalid_identity(upstream, user):
    upstream[1].append((200, user))
    with pytest.raises(HTTPException) as exc:
        get_current_principal("token")
    assert exc.value.status_code == 401


def test_invalid_token(upstream):
    upstream[1].append((401, {"msg": "bad token"}))
    with pytest.raises(HTTPException) as exc:
        get_current_principal("forged")
    assert exc.value.status_code == 401


def test_refresh(test_client, upstream):
    calls, replies = upstream
    replies.append((200, TOKENS))
    response = test_client.post("/api/v1/auth/refresh", json={"refresh_token": "refresh"})
    assert response.status_code == 200
    assert response.json() == TOKENS
    assert calls[0].url.params["grant_type"] == "refresh_token"


@pytest.mark.parametrize("code,expected", [(429, 429), (500, 503), (503, 503)])
def test_upstream_failures(test_client, upstream, code, expected):
    upstream[1].append((code, {}))
    assert test_client.post("/api/v1/auth/token", data={"username": "a@example.com", "password": "password"}).status_code == expected


def test_network_failure(upstream):
    upstream[1].append(httpx.ConnectError("unreachable"))
    with pytest.raises(HTTPException) as exc:
        get_current_principal("token")
    assert exc.value.status_code == 503


def test_malformed_token_response(test_client, upstream):
    upstream[1].append((200, {}))
    assert test_client.post("/api/v1/auth/token", data={"username": "a@example.com", "password": "password"}).status_code == 502
