from fastapi import Depends

from src.vector_store.dependencies import get_vector_store_service
from src.vector_store.service import VectorStoreService


def get_ingestion_dependencies(
    vector_store: VectorStoreService = Depends(get_vector_store_service),
) -> VectorStoreService:
    return vector_store
