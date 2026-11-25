from unittest.mock import AsyncMock, patch

import httpx
import pytest
from openai import APIError, APITimeoutError, NotFoundError, RateLimitError

from src import app
from src.embeddings.dependencies import get_embedding_service
from src.embeddings.service import AzureEmbeddingService
from src.config import settings


def test_service_uses_v1_client_configuration():
    with patch("src.embeddings.service.AsyncOpenAI") as client:
        service = AzureEmbeddingService()
    client.assert_called_once_with(
        api_key=settings.AZURE_OPENAI_API_KEY,
        base_url=settings.AZURE_OPENAI_ENDPOINT,
    )
    assert service.deployment_name == settings.AZURE_OPENAI_EMBEDDING_DEPLOYMENT


@pytest.mark.parametrize(
    "error_type,expected_status,expected_detail",
    [
        (NotFoundError, 502, "resource was not found"),
        (APITimeoutError, 504, "timed out"),
        (RateLimitError, 503, "rate limit exceeded"),
        (APIError, 502, "request failed"),
        (RuntimeError, 500, "unexpected error"),
    ],
)
def test_provider_errors_return_safe_http_response(
    test_client, error_type, expected_status, expected_detail
):
    request = httpx.Request("POST", "https://example.com/embeddings")
    if error_type in (NotFoundError, RateLimitError):
        status = 404 if error_type is NotFoundError else 429
        error = error_type(
            "private provider details",
            response=httpx.Response(status, request=request),
            body=None,
        )
    elif error_type is APITimeoutError:
        error = error_type(request=request)
    elif error_type is APIError:
        error = error_type("private provider details", request=request, body=None)
    else:
        error = error_type("private provider details")

    service = AzureEmbeddingService.__new__(AzureEmbeddingService)
    service.deployment_name = "test-embedding"
    service.client = AsyncMock()
    service.client.embeddings.create.side_effect = error
    app.dependency_overrides[get_embedding_service] = lambda: service
    try:
        response = test_client.post(
            "/api/v1/embeddings/single", json={"text": "hello"}
        )
        assert response.status_code == expected_status
        assert expected_detail in response.json()["detail"]
        assert "private provider details" not in response.text
    finally:
        app.dependency_overrides.pop(get_embedding_service, None)
