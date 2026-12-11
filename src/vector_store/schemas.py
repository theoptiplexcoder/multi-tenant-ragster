"""Request and response models for department-scoped enterprise operations."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

MetadataValue = StrictStr | StrictInt | StrictFloat | StrictBool | list[StrictStr]


class Chunk(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    page_content: str = Field(min_length=1, max_length=8192)
    metadata: dict[str, MetadataValue] = Field(default_factory=dict)


class IndexRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunks: list[Chunk] = Field(min_length=1, max_length=200)
    department_id: str = Field(min_length=1, max_length=64)


class IndexResponse(BaseModel):
    ids: list[str]


class SearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    query: str = Field(min_length=1, max_length=8192)
    department_id: str = Field(min_length=1, max_length=64)
    k: Annotated[int, Field(ge=1, le=40)] = 4


class SearchMatch(BaseModel):
    id: str
    score: float
    chunk: Chunk


class SearchResponse(BaseModel):
    matches: list[SearchMatch]


class CountResponse(BaseModel):
    count: int
