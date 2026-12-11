"""Stable contracts shared by PDF ingestion and retrieval."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Modality(StrEnum):
    TEXT = "text"
    TABLE = "table"
    IMAGE = "image"


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_id: str = Field(min_length=1, max_length=64)
    modality: Modality
    page_number: int = Field(ge=1)
    content: str = ""
    summary: str | None = None
    media_type: str | None = None
    image_base64: str | None = Field(default=None, repr=False)


class ExtractedDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pages: int = Field(ge=0)
    evidence: list[Evidence] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SearchableUnit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    evidence_id: str
    modality: Modality
    page_number: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=8192)
    unit_number: int = Field(default=0, ge=0)
    is_summary: bool = False


class IngestionResult(BaseModel):
    document_id: str
    page_count: int
    evidence_count: int
    indexed_count: int
    warnings: list[str] = Field(default_factory=list)
    pipeline_version: str = "multimodal-v1"
