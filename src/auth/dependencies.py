from typing import Annotated

from fastapi import Cookie, Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from .schemas import Principal
from .service import principal_for_token


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/token", auto_error=False)


def get_optional_principal(
    token: Annotated[str | None, Depends(oauth2_scheme)],
    session_token: Annotated[str | None, Cookie(alias="ragster_session")] = None,
) -> Principal | None:
    """Resolve verified identity and enterprise/department access via Supabase."""
    credential = token or session_token
    if not credential:
        return None
    try:
        return principal_for_token(credential)
    except HTTPException as exc:
        if exc.status_code == 401:
            return None
        raise


def get_current_principal(
    principal: Annotated[Principal | None, Depends(get_optional_principal)],
) -> Principal:
    if principal is None:
        raise HTTPException(401, "Could not validate credentials", headers={"WWW-Authenticate": "Bearer"})
    return principal


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]
