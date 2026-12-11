from fastapi import Depends

from src.vector_store.dependencies import get_vector_store_service
from src.vector_store.service import VectorStoreService
from .service import RetrievalService


def get_retrieval_service(
    vector_store: VectorStoreService = Depends(get_vector_store_service),
) -> RetrievalService:
    return RetrievalService(vector_store)
