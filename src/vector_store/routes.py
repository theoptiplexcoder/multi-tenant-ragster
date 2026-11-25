"""Authenticated vector operations. Tenant identity never comes from a payload."""

from fastapi import APIRouter, Depends

from src.auth.dependencies import CurrentPrincipal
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
    return IndexResponse(ids=await service.index_chunks(payload.chunks, principal["tenant_id"]))


@vector_store_router.post("/search", response_model=SearchResponse)
async def search(
    payload: SearchRequest, principal: CurrentPrincipal,
    service: VectorStoreService = Depends(get_vector_store_service),
) -> SearchResponse:
    """Return Pinecone similarity scores (not Chroma distances)."""
    return SearchResponse(matches=await service.search(
        payload.query, principal["tenant_id"], payload.k,
    ))


@vector_store_router.get("/count", response_model=CountResponse)
async def count(
    principal: CurrentPrincipal,
    service: VectorStoreService = Depends(get_vector_store_service),
) -> CountResponse:
    """Return the eventually consistent count for the authenticated tenant."""
    return CountResponse(count=await service.count(principal["tenant_id"]))
