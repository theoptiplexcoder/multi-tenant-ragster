from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.security import OAuth2PasswordRequestForm

from .schemas import RefreshRequest, SignupRequest, SignupResponse, TokenResponse
from .service import authenticate_user, refresh_session, signup_user


auth_router = APIRouter()


@auth_router.post("/token", response_model=TokenResponse)
def login(form: Annotated[OAuth2PasswordRequestForm, Depends()]) -> TokenResponse:
    """Log in with email in the OAuth2 username field."""
    return authenticate_user(form.username, form.password)


@auth_router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_202_ACCEPTED)
def signup(body: SignupRequest) -> SignupResponse:
    signup_user(str(body.email), body.password)
    return SignupResponse()


@auth_router.post("/refresh", response_model=TokenResponse)
def refresh(body: RefreshRequest) -> TokenResponse:
    return refresh_session(body.refresh_token)
