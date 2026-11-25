"""Stateless Supabase Auth calls; never persist passwords or share user sessions."""
from uuid import UUID

import httpx
from fastapi import HTTPException

from src.config import settings
from .schemas import Principal, TokenResponse


def credentials_error() -> HTTPException:
    return HTTPException(401, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"})


def auth_request(method: str, path: str, *, body: dict | None = None,
                 token: str | None = None) -> dict:
    headers = {"apikey": settings.SUPABASE_ANON_KEY}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx.Client(timeout=10.0) as client:
            response = client.request(method, f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/{path}",
                                      headers=headers, json=body)
    except httpx.RequestError:
        raise HTTPException(503, "Authentication service unavailable") from None
    if response.status_code == 429:
        raise HTTPException(429, "Too many authentication attempts")
    if response.status_code >= 500:
        raise HTTPException(503, "Authentication service unavailable")
    if response.is_error:
        if path == "user" or path == "token?grant_type=password" or path == "token?grant_type=refresh_token":
            raise credentials_error()
        # Do not expose Supabase internals or whether an email already exists.
        raise HTTPException(400, "Unable to sign up; check your email and password")
    try:
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError
        return data
    except ValueError:
        raise HTTPException(502, "Invalid authentication service response") from None


def token_response(data: dict) -> TokenResponse:
    try:
        return TokenResponse.model_validate(data)
    except ValueError:
        raise HTTPException(502, "Invalid authentication service response") from None


def authenticate_user(username: str, password: str) -> TokenResponse:
    """The OAuth username field contains the user's email address."""
    return token_response(auth_request("POST", "token?grant_type=password",
                                      body={"email": username, "password": password}))


def signup_user(email: str, password: str) -> None:
    # Supabase enforces unique email identities. No client-supplied tenant metadata.
    auth_request("POST", "signup", body={"email": email, "password": password})


def refresh_session(refresh_token: str) -> TokenResponse:
    return token_response(auth_request("POST", "token?grant_type=refresh_token",
                                      body={"refresh_token": refresh_token}))


def principal_for_token(token: str) -> Principal:
    # Online verification supports Supabase signing-key rotation and rejects forged JWTs.
    user = auth_request("GET", "user", token=token)
    email = user.get("email")
    try:
        tenant_id = str(UUID(user["id"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise credentials_error() from None
    if not isinstance(email, str) or not email or not user.get("email_confirmed_at"):
        raise credentials_error()
    return Principal(username=email, tenant_id=tenant_id)
