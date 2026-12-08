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
    index.documents.upsert.side_effect = lambda **kw: SimpleNamespace(upserted_count=len(kw['documents']))
    return VectorStoreService(index), index


def test_index_stable_ids_and_isolation():
    service, index = make_service()
    chunk = Chunk(page_content="hello", metadata={"source": "a", "tenant_id": "forged"})
    first = asyncio.run(service.index_chunks([chunk, chunk], "alice"))
    second = asyncio.run(service.index_chunks([chunk], "alice"))
    other = asyncio.run(service.index_chunks([chunk], "bob"))
    assert first == [second[0], second[0]]
    assert other != second
    call = index.documents.upsert.call_args_list[0].kwargs
    assert call["namespace"] == "alice"
    assert len(call["documents"]) == 1
    assert call['documents'][0]['chunk_text'] == 'hello'
    assert 'tenant_id' not in call['documents'][0]['ragster_metadata']
    index.upsert.assert_not_called()
    assert chunk.metadata["tenant_id"] == "forged"


def test_search_and_count_are_namespaced():
    service, index = make_service()
    index.documents.search.return_value = SimpleNamespace(matches=[SimpleNamespace(
        id="id", score=0.9,
        to_dict=lambda: {'chunk_text': 'hello', 'ragster_metadata': '{"page": 1}'},
    )])
    matches = asyncio.run(service.search("hello", "alice"))
    assert matches[0].chunk.page_content == "hello"
    assert matches[0].score == 0.9
    assert matches[0].chunk.metadata == {'page': 1}
    call = index.documents.search.call_args.kwargs
    assert call['namespace'] == 'alice'
    assert call['score_by'] == [{'type': 'embed', 'fields': ['chunk_text'], 'query': 'hello'}]
    assert call['include_fields'] == ['chunk_text', 'ragster_metadata']
    index.query.assert_not_called()
    index.describe_index_stats.return_value = SimpleNamespace(
        namespaces={"alice": SimpleNamespace(vector_count=2), "bob": SimpleNamespace(vector_count=9)}
    )
    assert asyncio.run(service.count("alice")) == 2
    assert asyncio.run(service.count("missing")) == 0


def test_empty_index_and_invalid_k():
    service, index = make_service()
    assert asyncio.run(service.index_chunks([], "alice")) == []
    index.documents.upsert.assert_not_called()
    with pytest.raises(ValueError):
        asyncio.run(service.search("hello", "alice", 0))


def test_document_batches_respect_integrated_embedding_limits():
    service, index = make_service()
    chunks = [Chunk(page_content=f'chunk {i}') for i in range(200)]
    assert len(asyncio.run(service.index_chunks(chunks, 'alice'))) == 200
    calls = index.documents.upsert.call_args_list
    assert len(calls) == 13
    assert all(len(call.kwargs['documents']) <= 16 for call in calls)
    assert all(call.kwargs['namespace'] == 'alice' for call in calls)


def test_partial_acceptance_is_not_reported_as_success():
    service, index = make_service()
    index.documents.upsert.side_effect = None
    index.documents.upsert.return_value = SimpleNamespace(upserted_count=0)
    with pytest.raises(RuntimeError, match='did not accept every document'):
        asyncio.run(service.index_chunks([Chunk(page_content='hello')], 'alice'))


def test_metadata_cannot_replace_document_fields():
    import json
    service, index = make_service()
    chunk = Chunk(page_content='real text', metadata={
        '_id': 'forged', 'chunk_text': 'forged', 'ragster_metadata': 'forged',
        'tags': ['one', 'two'], 'active': True,
    })
    ids = asyncio.run(service.index_chunks([chunk], 'alice'))
    doc = index.documents.upsert.call_args.kwargs['documents'][0]
    assert doc['_id'] == ids[0] != 'forged'
    assert doc['chunk_text'] == 'real text'
    assert json.loads(doc['ragster_metadata']) == chunk.metadata


@pytest.mark.parametrize('tenant', ['', '  '])
def test_all_operations_reject_empty_namespace(tenant):
    service, index = make_service()
    for operation in [service.index_chunks([], tenant), service.search('q', tenant), service.count(tenant)]:
        with pytest.raises(ValueError, match='non-empty tenant_id'):
            asyncio.run(operation)
    index.documents.upsert.assert_not_called()
    index.documents.search.assert_not_called()
    index.describe_index_stats.assert_not_called()


def test_oversized_metadata_is_rejected_before_write():
    service, index = make_service()
    with pytest.raises(ValueError, match='40 KB'):
        asyncio.run(service.index_chunks([Chunk(page_content='hello', metadata={'large': 'x' * 40000})], 'alice'))
    index.documents.upsert.assert_not_called()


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
