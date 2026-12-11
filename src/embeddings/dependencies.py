from functools import lru_cache
from fastapi import HTTPException
from src.config import settings
from .service import AzureEmbeddingService

@lru_cache
def get_embedding_service() -> AzureEmbeddingService:
    """Provides a singleton instance of AzureEmbeddingService across requests."""
    if not settings.AZURE_OPENAI_API_KEY or not settings.AZURE_OPENAI_ENDPOINT:
        raise HTTPException(
            status_code=503,
            detail="Azure OpenAI embeddings are not configured. Set AZURE_OPENAI_API_KEY and AZURE_OPENAI_ENDPOINT.",
        )
    return AzureEmbeddingService()
