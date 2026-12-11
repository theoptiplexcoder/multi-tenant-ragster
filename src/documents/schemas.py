from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class DocumentResponse(BaseModel):
    id: str
    enterprise_id: str
    department_id: str
    title: str
    original_filename: str
    mime_type: str
    byte_size: int
    page_count: int
    revision: int
    evidence_count: int = 0
    pipeline_version: str = "multimodal-v1"
    status: str
    warnings: list[str] = Field(default_factory=list)
    error_code: str | None = None
    created_at: datetime
    updated_at: datetime
    deleted_at: datetime | None = None


class DocumentRename(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
