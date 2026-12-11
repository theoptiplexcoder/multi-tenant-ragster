"""Trusted access and resolved evidence contracts for retrieval."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, StrictStr


class RetrievalStatus(StrEnum):
    COMPLETE = "COMPLETE"
    PARTIAL = "PARTIAL"
    NO_RESULTS = "NO_RESULTS"


class AccessScope(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    tenant_id: str
    user_id: str
    roles: tuple[str, ...]
    departments: tuple[str, ...]


class RetrievalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: StrictStr = Field(min_length=1, max_length=8192)
    k: int = Field(default=8, ge=1, le=40)
    conversation_context: list[StrictStr] = Field(default_factory=list, max_length=20)


class EvidenceCandidate(BaseModel):
    chunk_id: str
    document_id: str
    document_title: str
    department_id: str
    evidence_id: str
    document_revision: int
    modality: str
    page_number: int
    score: float
    matched_text: str
    content: str


class RetrievalResult(BaseModel):
    evidence: list[EvidenceCandidate] = Field(default_factory=list)
    status: RetrievalStatus
    trace_id: str
    warnings: list[str] = Field(default_factory=list)
