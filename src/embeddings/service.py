import logging
from typing import List, Sequence
from openai import AsyncOpenAI, APIError, APITimeoutError, NotFoundError, RateLimitError

from src.config import settings
from src.errors import EmbeddingServiceError
from .schemas import EmbeddingItem, EmbeddingResponse, EmbeddingUsage

logger = logging.getLogger(__name__)


class AzureEmbeddingService:
    def __init__(self):
        self.deployment_name = settings.AZURE_OPENAI_EMBEDDING_DEPLOYMENT
        self.client = AsyncOpenAI(
            api_key=settings.AZURE_OPENAI_API_KEY,
            base_url=settings.AZURE_OPENAI_ENDPOINT,
        )

    def _sanitize_text(self, text: str) -> str:
        """Sanitizes text per OpenAI guidance (replace newlines with space)."""
        return text.replace("\n", " ").strip()

    async def generate_embeddings(self, texts: Sequence[str]) -> EmbeddingResponse:
        """
        Calls Azure OpenAI asynchronously to create vector embeddings.
        Returns a structured EmbeddingResponse.
        """
        if not texts:
            return EmbeddingResponse(
                data=[],
                model=self.deployment_name,
                dimension=0,
                usage=EmbeddingUsage()
            )

        sanitized_inputs = [self._sanitize_text(t) for t in texts]

        try:
            response = await self.client.embeddings.create(
                input=sanitized_inputs,
                model=self.deployment_name,
            )

            # Sort items by their reported index to guarantee input alignment
            sorted_data = sorted(response.data, key=lambda item: item.index)

            items = [
                EmbeddingItem(index=item.index, embedding=item.embedding)
                for item in sorted_data
            ]

            dimension = len(items[0].embedding) if items else 0

            usage = None
            if response.usage:
                usage = EmbeddingUsage(
                    prompt_tokens=response.usage.prompt_tokens,
                    total_tokens=response.usage.total_tokens,
                )

            return EmbeddingResponse(
                data=items,
                model=response.model or self.deployment_name,
                dimension=dimension,
                usage=usage,
            )

        except NotFoundError as e:
            logger.exception("Azure OpenAI embedding endpoint or deployment was not found")
            raise EmbeddingServiceError(
                detail="Azure OpenAI embedding resource was not found. Check the configured endpoint, deployment name, and API version.",
            ) from e
        except APITimeoutError as e:
            logger.exception("Azure OpenAI embedding request timed out")
            raise EmbeddingServiceError(
                detail="Azure OpenAI embedding request timed out.", status_code=504,
            ) from e
        except RateLimitError as e:
            logger.exception("Azure OpenAI embedding rate limit exceeded")
            raise EmbeddingServiceError(
                detail="Embedding provider rate limit exceeded. Try again later.", status_code=503,
            ) from e
        except APIError as e:
            logger.exception("Azure OpenAI embedding API request failed")
            raise EmbeddingServiceError(
                detail="Azure OpenAI embedding request failed. Check the server logs for details.",
            ) from e
        except Exception as e:
            logger.exception("Unexpected error in embedding generation")
            raise EmbeddingServiceError(
                detail="An unexpected error occurred while generating embeddings.", status_code=500,
            ) from e