from pydantic import BaseModel, ConfigDict, Field, StrictStr


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: StrictStr = Field(min_length=1, max_length=8192)
    conversation_context: list[StrictStr] = Field(default_factory=list, max_length=20)


class ChatSource(BaseModel):
    chunk_id: str
    document_id: str | None = None
    document_title: str | None = None
    department_id: str | None = None
    page_number: int | None = None
    modality: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[ChatSource] = Field(default_factory=list)
    retrieval_status: str
    trace_id: str
