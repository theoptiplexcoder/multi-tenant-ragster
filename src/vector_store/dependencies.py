"""Lazy Pinecone connection; no remote resources are created on import."""

from functools import lru_cache

from fastapi import Depends, HTTPException
from pinecone import Pinecone

from src.config import settings
from .service import VectorStoreService


@lru_cache(maxsize=1)
def get_pinecone_index():
    if not settings.PINECONE_INDEX_HOST:
        raise HTTPException(status_code=503, detail="Pinecone index host is not configured.")
    client = Pinecone(api_key=settings.PINECONE_API_KEY)
    return client.index(host=settings.PINECONE_INDEX_HOST)


def get_vector_store_service(
    index=Depends(get_pinecone_index),
) -> VectorStoreService:
    return VectorStoreService(index=index)
