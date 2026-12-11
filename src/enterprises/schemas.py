from pydantic import BaseModel, ConfigDict, EmailStr, Field


class DepartmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,62}$")


class DepartmentResponse(BaseModel):
    id: str
    enterprise_id: str
    name: str
    slug: str


class MemberUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    department_ids: list[str] = Field(max_length=100)


class MemberInvite(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    department_ids: list[str] = Field(default_factory=list, max_length=100)


class MemberResponse(BaseModel):
    user_id: str
    email: EmailStr
    enterprise_id: str
    role: str
    department_ids: list[str]


class DepartmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=100)
