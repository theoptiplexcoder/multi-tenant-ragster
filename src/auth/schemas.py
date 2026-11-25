from typing import Literal, TypedDict

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class Principal(TypedDict):
    username: str
    tenant_id: str


class TokenResponse(BaseModel):
    access_token: str = Field(min_length=1)
    token_type: Literal["bearer"] = "bearer"
    refresh_token: str = Field(min_length=1)
    expires_in: int


class SignupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=8, max_length=1024, repr=False)


class SignupResponse(BaseModel):
    message: str = "If signup is permitted, check your email to confirm your account, then log in."


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=1, repr=False)
