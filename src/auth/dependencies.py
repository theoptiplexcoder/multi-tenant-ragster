from typing import Annotated

from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer

from .schemas import Principal
from .service import principal_for_token


oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/v1/auth/token")


def get_current_principal(token: Annotated[str, Depends(oauth2_scheme)]) -> Principal:
    """Resolve verified email and immutable per-user tenant identity via Supabase."""
    return principal_for_token(token)


CurrentPrincipal = Annotated[Principal, Depends(get_current_principal)]
