"""Opt-in live smoke test: creates two Supabase users and temporary documents.

Run: uv run python -m scripts.smoke_documents
Costs: Pinecone integrated embedding/search. Test documents are deleted in finally;
remove printed test users in Supabase dashboard (anon credentials cannot do this).
Never uses dependency overrides. Never prints passwords or session tokens.
"""
import logging
import secrets
import time
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from src import app
from src.config import settings
from src.vector_store.dependencies import get_pinecone_index
from src.vector_store.schemas import Chunk
from src.vector_store.service import VectorStoreService


def main():
    logging.disable(logging.CRITICAL)
    run = uuid4().hex[:12]
    index = get_pinecone_index()
    writes = []
    accounts = []

    def checked(label, response, status=200):
        print(f"{label}: HTTP {response.status_code}", flush=True)
        if response.status_code != status:
            raise RuntimeError(f"{label} failed (HTTP {response.status_code})")
        return response.json()

    try:
        with TestClient(app) as client:
            checked("No bearer token", client.get('/api/v1/vector-store/count'), 401)
            checked("Forged bearer token", client.get('/api/v1/vector-store/count',
                    headers={'Authorization': 'Bearer invalid-test-token'}), 401)
            for suffix in ('a', 'b'):
                email = f'ragster-e2e-{run}-{suffix}@example.com'
                password = secrets.token_urlsafe(32) + 'aA1!'
                checked('Signup ' + suffix, client.post('/api/v1/auth/signup',
                        json={'email': email, 'password': password}), 202)
                print('Remove test user in Supabase dashboard:', email, flush=True)
                tokens = checked('Login ' + suffix, client.post('/api/v1/auth/token',
                                 data={'username': email, 'password': password}))
                tokens = checked('Refresh ' + suffix, client.post('/api/v1/auth/refresh',
                                 json={'refresh_token': tokens['refresh_token']}))
                headers = {'Authorization': 'Bearer ' + tokens['access_token']}
                user = httpx.get(settings.SUPABASE_URL.rstrip('/') + '/auth/v1/user',
                                 headers={'apikey': settings.SUPABASE_ANON_KEY, **headers}, timeout=20)
                if user.status_code != 200:
                    raise RuntimeError('Unable to resolve verified user')
                accounts.append((user.json()['id'], headers))
            a, b = accounts
            marker = f'Synthetic smoke test {run}: cobalt lighthouse holds seven paper cranes.'
            for account, text in [(a, marker), (b, 'Tenant B private document ' + run)]:
                namespace, headers = account
                chunk = Chunk(page_content=text, metadata={'source': 'smoke-' + run, 'page': 1})
                expected = VectorStoreService._chunk_id(chunk, namespace)
                writes.append((namespace, [expected]))
                result = checked('Index document', client.post('/api/v1/vector-store/index',
                                 headers=headers, json={'chunks': [chunk.model_dump()]}))
                assert result['ids'] == [expected]
                # Upsert acknowledgement precedes search visibility.
                for attempt in range(30):
                    result = checked('Search own document', client.post('/api/v1/vector-store/search',
                                     headers=headers, json={'query': text, 'k': 4}))
                    if any(m['id'] == expected for m in result['matches']):
                        own = next(m for m in result['matches'] if m['id'] == expected)
                        assert own['chunk'] == chunk.model_dump()
                        break
                    time.sleep(2)
                else:
                    raise RuntimeError('Document never became searchable')
            for (namespace, headers), (_, own_ids) in zip(accounts, writes):
                result = checked('Tenant isolation', client.post('/api/v1/vector-store/search',
                                 headers=headers, json={'query': marker, 'k': 10}))
                assert {m['id'] for m in result['matches']} == set(own_ids)
                for attempt in range(30):
                    count = checked('Tenant count', client.get('/api/v1/vector-store/count', headers=headers))
                    if count['count'] == 1:
                        break
                    time.sleep(2)
                else:
                    raise RuntimeError('Tenant count never reached one')
            checked('Tenant override rejected', client.post('/api/v1/vector-store/search',
                    headers=b[1], json={'query': marker, 'tenant_id': a[0]}), 422)
            print('LIVE DOCUMENTS API ROUND-TRIP AND TENANT ISOLATION: PASS', flush=True)
    finally:
        cleanup_failed = False
        for namespace, ids in writes:
            try:
                index.documents.delete(namespace=namespace, ids=ids)
                for attempt in range(30):
                    result = index.documents.fetch(namespace=namespace, ids=ids, include_fields=[])
                    if not result.documents:
                        print('Test documents deleted and verified:', namespace, flush=True)
                        break
                    time.sleep(2)
                else:
                    raise RuntimeError('Deletion not yet visible')
            except Exception as exc:
                cleanup_failed = True
                print('CLEANUP FAILED:', namespace, type(exc).__name__, flush=True)
        if cleanup_failed:
            raise RuntimeError('Test document cleanup requires attention')


if __name__ == '__main__':
    main()
