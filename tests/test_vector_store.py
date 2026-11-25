import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient

from src import app
from src.auth.dependencies import get_current_principal
from src.vector_store.dependencies import get_vector_store_service
from src.vector_store.schemas import Chunk
from src.vector_store.service import VectorStoreService


def make_service():
    index = Mock()
    embeddings = Mock()
    embeddings.generate_embeddings = AsyncMock(side_effect=lambda texts: SimpleNamespace(
        data=[SimpleNamespace(index=i, embedding=[0.1, 0.2]) for i, _ in enumerate(texts)]
    ))
    return VectorStoreService(index, embeddings), index


def test_index_stable_ids_and_isolation():
    service, index = make_service()
    chunk = Chunk(page_content="hello", metadata={"source": "a", "tenant_id": "forged"})
    first = asyncio.run(service.index_chunks([chunk, chunk], "alice"))
    second = asyncio.run(service.index_chunks([chunk], "alice"))
    other = asyncio.run(service.index_chunks([chunk], "bob"))
    assert first == [second[0], second[0]]
    assert other != second
    call = index.upsert.call_args_list[0].kwargs
    assert call["namespace"] == "alice"
    assert len(call["vectors"]) == 1
    assert call["vectors"][0]["metadata"]["tenant_id"] == "alice"
    assert chunk.metadata["tenant_id"] == "forged"


def test_search_and_count_are_namespaced():
    service, index = make_service()
    index.query.return_value = SimpleNamespace(matches=[SimpleNamespace(
        id="id", score=0.9, metadata={"text": "hello", "tenant_id": "alice", "page": 1},
    )])
    matches = asyncio.run(service.search("hello", "alice"))
    assert matches[0].chunk.page_content == "hello"
    assert matches[0].score == 0.9
    assert index.query.call_args.kwargs["namespace"] == "alice"
    index.describe_index_stats.return_value = SimpleNamespace(
        namespaces={"alice": SimpleNamespace(vector_count=2), "bob": SimpleNamespace(vector_count=9)}
    )
    assert asyncio.run(service.count("alice")) == 2
    assert asyncio.run(service.count("missing")) == 0


def test_empty_index_and_invalid_k():
    service, index = make_service()
    assert asyncio.run(service.index_chunks([], "alice")) == []
    index.upsert.assert_not_called()
    with pytest.raises(ValueError):
        asyncio.run(service.search("hello", "alice", 0))


def test_routes_use_principal_and_validate_payloads():
    service = Mock()
    service.index_chunks = AsyncMock(return_value=["id"])
    service.count = AsyncMock(return_value=1)
    app.dependency_overrides[get_vector_store_service] = lambda: service
    try:
        with TestClient(app) as client:
            assert client.get("/api/v1/vector-store/count").status_code == 401
            app.dependency_overrides[get_current_principal] = lambda: {
                "username": "alice", "tenant_id": "verified-tenant",
            }
            response = client.post("/api/v1/vector-store/index", json={
                "chunks": [{"page_content": "hello"}],
            })
            assert response.status_code == 200
            assert service.index_chunks.call_args.args[1] == "verified-tenant"
            assert client.post("/api/v1/vector-store/search", json={
                "query": "hello", "tenant_id": "forged",
            }).status_code == 422
            assert client.post("/api/v1/vector-store/search", json={
                "query": "hello", "k": 0,
            }).status_code == 422
    finally:
        app.dependency_overrides.clear()
