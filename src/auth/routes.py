from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from .dependencies import CurrentPrincipal
from .schemas import RefreshRequest, SignupRequest, SignupResponse, TokenResponse
from .service import authenticate_user, refresh_session, signup_user


auth_router = APIRouter()


@auth_router.get("/me")
def current_user(principal: CurrentPrincipal) -> dict:
    return {
        "username": principal["username"], "user_id": principal["user_id"],
        "enterprise_id": principal["enterprise_id"], "role": principal["role"],
        "department_ids": principal["department_ids"],
    }


@auth_router.post("/token", response_model=TokenResponse)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> TokenResponse:
    """Log in with email in the OAuth2 username field."""
    return authenticate_user(form.username, form.password)


@auth_router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_202_ACCEPTED)
def signup(body: SignupRequest) -> SignupResponse:
    signup_user(str(body.email), body.password, body.enterprise_name)
    return SignupResponse()


@auth_router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest) -> TokenResponse:
    return refresh_session(body.refresh_token)


@auth_router.post("/session", status_code=status.HTTP_204_NO_CONTENT)
def create_browser_session(
    request: Request,
    response: Response,
    form: Annotated[OAuth2PasswordRequestForm, Depends()],
) -> Response:
    tokens = authenticate_user(form.username, form.password)
    response.set_cookie(
        key="ragster_session", value=tokens.access_token, httponly=True,
        secure=request.url.scheme == "https", samesite="lax", path="/",
        max_age=max(1, tokens.expires_in),
    )
    response.status_code = status.HTTP_204_NO_CONTENT
    return response


@auth_router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(response: Response) -> Response:
    response.delete_cookie(key="ragster_session", path="/", httponly=True, samesite="lax")
    response.status_code = status.HTTP_204_NO_CONTENT
    return response
