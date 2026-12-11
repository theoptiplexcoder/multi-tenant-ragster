"""Stateless Supabase Auth calls; never persist passwords or share user sessions."""
from uuid import UUID

import httpx
from httpx import Client as HttpClient
from fastapi import HTTPException

from src.config import settings
from .schemas import Principal, TokenResponse


def _database_headers() -> dict[str, str]:
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    if not key:
        raise HTTPException(503, "Enterprise membership service is not configured")
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _database_request(method: str, path: str, *, params=None, body=None,
                      return_representation: bool = False):
    """Call the private Supabase Data API. Authorization remains enforced in this backend."""
    headers = _database_headers()
    if return_representation:
        headers["Prefer"] = "return=representation"
    try:
        with HttpClient(timeout=10.0) as client:
            response = client.request(method, f"{settings.SUPABASE_URL.rstrip('/')}/rest/v1/{path}",
                                      headers=headers, params=params, json=body)
    except httpx.RequestError:
        raise HTTPException(503, "Enterprise membership service unavailable") from None
    if response.status_code >= 500:
        raise HTTPException(503, "Enterprise membership service unavailable")
    if response.is_error:
        raise HTTPException(502, "Enterprise membership operation failed")
    if not response.content:
        return []
    try:
        return response.json()
    except ValueError:
        raise HTTPException(502, "Invalid membership service response") from None


def create_enterprise(owner_user_id: str, name: str, email: str) -> None:
    # PostgREST supports the atomic bootstrap operation through the migration RPC.
    _database_request("POST", "rpc/bootstrap_enterprise", body={"p_owner_user_id": owner_user_id,
                                                                  "p_name": name, "p_email": email})


def invite_enterprise_member(email: str, enterprise_id: str, department_ids: list[str]) -> dict:
    """Invite a user through Supabase Auth, then atomically assign enterprise access."""
    key = settings.SUPABASE_SERVICE_ROLE_KEY
    if not key:
        raise HTTPException(503, "Enterprise membership service is not configured")
    try:
        with HttpClient(timeout=10.0) as client:
            response = client.post(f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/invite",
                                   headers={"apikey": key, "Authorization": f"Bearer {key}"},
                                   params={"redirect_to": f"{settings.frontend_url.rstrip('/')}/set-password"},
                                   json={"email": email})
    except httpx.RequestError:
        raise HTTPException(503, "Authentication service unavailable") from None
    if response.status_code >= 500:
        raise HTTPException(503, "Authentication service unavailable")
    if response.is_error:
        raise HTTPException(409, "Unable to invite this email address")
    try:
        invited = response.json()
        user_id = str(UUID(invited["id"]))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise HTTPException(502, "Invalid authentication service response") from None
    _database_request("POST", "rpc/add_enterprise_member", body={
        "p_user_id": user_id, "p_email": email, "p_enterprise_id": enterprise_id,
        "p_department_ids": department_ids,
    })
    return {"user_id": user_id, "email": email, "enterprise_id": enterprise_id, "role": "member",
            "department_ids": department_ids}


def credentials_error() -> HTTPException:
    return HTTPException(401, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"})


def auth_request(method: str, path: str, *, body: dict | None = None,
                 token: str | None = None) -> dict:
    headers = {"apikey": settings.SUPABASE_ANON_KEY}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with HttpClient(timeout=10.0) as client:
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


def signup_user(email: str, password: str, enterprise_name: str) -> None:
    # Supabase enforces unique email identities. No client-supplied tenant metadata.
    result = auth_request("POST", "signup", body={"email": email, "password": password})
    user = result.get("user") if isinstance(result.get("user"), dict) else result
    user_id = user.get("id") if isinstance(user, dict) else None
    try:
        user_id = str(UUID(user_id))
    except (TypeError, ValueError, AttributeError):
        # Auth may hide the identity on duplicate signup. Never report a workspace
        # as created when we did not get the new user's identity to bootstrap it.
        raise HTTPException(409, "An account with this email already exists. Sign in or ask your tenant admin for an invite.") from None
    create_enterprise(user_id, enterprise_name, email)


def refresh_session(refresh_token: str) -> TokenResponse:
    return token_response(auth_request("POST", "token?grant_type=refresh_token",
                                      body={"refresh_token": refresh_token}))


def principal_for_token(token: str) -> Principal:
    # Online verification supports Supabase signing-key rotation and rejects forged JWTs.
    user = auth_request("GET", "user", token=token)
    email = user.get("email")
    try:
        user_id = str(UUID(user["id"]))
    except (KeyError, TypeError, ValueError, AttributeError):
        raise credentials_error() from None
    if not isinstance(email, str) or not email or not user.get("email_confirmed_at"):
        raise credentials_error()
    rows = _database_request("GET", "enterprise_members", params={
        "select": "enterprise_id,role", "user_id": f"eq.{user_id}", "limit": "1",
    })
    if not rows:
        raise HTTPException(403, "User is not assigned to an enterprise")
    membership = rows[0]
    if membership["role"] == "admin":
        department_rows = _database_request("GET", "departments", params={
            "select": "id", "enterprise_id": f"eq.{membership['enterprise_id']}",
        })
        department_ids = [row["id"] for row in department_rows]
    else:
        department_rows = _database_request("GET", "department_members", params={
            "select": "department_id", "user_id": f"eq.{user_id}",
            "enterprise_id": f"eq.{membership['enterprise_id']}",
        })
        department_ids = [row["department_id"] for row in department_rows]
    return Principal(username=email, user_id=user_id, tenant_id=membership["enterprise_id"],
                     enterprise_id=membership["enterprise_id"], role=membership["role"],
                     department_ids=department_ids)
