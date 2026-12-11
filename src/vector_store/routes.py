"""Authenticated vector operations. Tenant identity never comes from a payload."""

from fastapi import APIRouter, Depends, HTTPException, Query

from src.auth.dependencies import CurrentPrincipal
from src.retrieval.schemas import AccessScope, RetrievalRequest
from src.retrieval.service import RetrievalService
from .dependencies import get_vector_store_service
from .schemas import (
    CountResponse, IndexRequest, IndexResponse, SearchRequest, SearchResponse,
)
from .service import VectorStoreService

vector_store_router = APIRouter()


@vector_store_router.post("/index", response_model=IndexResponse)
async def index_chunks(
    payload: IndexRequest, principal: CurrentPrincipal,
    service: VectorStoreService = Depends(get_vector_store_service),
) -> IndexResponse:
    if principal["role"] != "admin":
        raise HTTPException(status_code=403, detail="Tenant admin access required to index documents")
    if payload.department_id not in principal["department_ids"]:
        raise HTTPException(status_code=403, detail="Department access denied")
    namespace = f"{principal['enterprise_id']}/{payload.department_id}"
    return IndexResponse(ids=await service.index_chunks(payload.chunks, namespace))


@vector_store_router.post("/search", response_model=SearchResponse)
async def search(
    payload: SearchRequest, principal: CurrentPrincipal,
    service: VectorStoreService = Depends(get_vector_store_service),
) -> SearchResponse:
    """Return Pinecone similarity scores (not Chroma distances)."""
    if payload.department_id not in principal["department_ids"]:
        raise HTTPException(status_code=403, detail="Department access denied")
    scope = AccessScope(
        tenant_id=principal["enterprise_id"], user_id=principal["user_id"],
        roles=(principal["role"],), departments=(payload.department_id,),
    )
    result = await RetrievalService(service).retrieve(
        RetrievalRequest(query=payload.query, k=min(payload.k, 40)), scope,
    )
    return SearchResponse(matches=[
        {
            "id": item.chunk_id,
            "score": item.score,
            "chunk": {
                "page_content": item.content[:8192],
                "metadata": {
                    "document_id": item.document_id,
                    "document_revision": item.document_revision,
                    "evidence_id": item.evidence_id,
                    "department_id": item.department_id,
                    "title": item.document_title,
                    "page": item.page_number,
                    "modality": item.modality,
                },
            },
        }
        for item in result.evidence
    ])


@vector_store_router.get("/count", response_model=CountResponse)
async def count(
    principal: CurrentPrincipal,
    department_id: str = Query(min_length=1, max_length=64),
    service: VectorStoreService = Depends(get_vector_store_service),
) -> CountResponse:
    """Return the eventually consistent count for the authorized department."""
    if department_id not in principal["department_ids"]:
        raise HTTPException(status_code=403, detail="Department access denied")
    namespace = f"{principal['enterprise_id']}/{department_id}"
    return CountResponse(count=await service.count(namespace))
