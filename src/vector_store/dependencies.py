"""Lazy Pinecone connection; no remote resources are created on import."""

from functools import lru_cache

from fastapi import Depends, HTTPException
from pinecone import Pinecone

from src.config import settings
from src.embeddings.dependencies import get_embedding_service
from src.embeddings.service import AzureEmbeddingService
from .service import VectorStoreService


@lru_cache(maxsize=1)
def get_pinecone_index():
    if not settings.PINECONE_INDEX_HOST:
        raise HTTPException(status_code=503, detail="Pinecone index host is not configured.")
    client = Pinecone(api_key=settings.PINECONE_API_KEY)
    return client.Index(host=settings.PINECONE_INDEX_HOST)


def get_vector_store_service(
    index=Depends(get_pinecone_index),
    embeddings: AzureEmbeddingService = Depends(get_embedding_service),
) -> VectorStoreService:
    return VectorStoreService(index=index, embedding_service=embeddings)
