"""Pinecone storage using Azure embeddings and one namespace per tenant."""

import hashlib
import json

from starlette.concurrency import run_in_threadpool

from src.embeddings.service import AzureEmbeddingService
from .schemas import Chunk, SearchMatch


class VectorStoreService:
    def __init__(self, index, embedding_service: AzureEmbeddingService):
        self.index = index
        self.embedding_service = embedding_service

    @staticmethod
    def _namespace(tenant_id: str) -> str:
        if not tenant_id or not tenant_id.strip():
            raise ValueError("A non-empty tenant_id is required")
        return tenant_id

    @staticmethod
    def _chunk_id(chunk: Chunk, tenant_id: str) -> str:
        payload = json.dumps(
            [tenant_id, chunk.metadata.get("source", ""),
             chunk.metadata.get("page", ""), chunk.page_content],
            ensure_ascii=False, separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    async def _embed(self, texts: list[str]) -> list[list[float]]:
        response = await self.embedding_service.generate_embeddings(texts)
        items = sorted(response.data, key=lambda item: item.index)
        if [item.index for item in items] != list(range(len(texts))):
            raise ValueError("Embedding provider returned misaligned embeddings")
        if any(not item.embedding for item in items):
            raise ValueError("Embedding provider returned an empty vector")
        return [item.embedding for item in items]

    async def index_chunks(self, chunks: list[Chunk], tenant_id: str) -> list[str]:
        namespace = self._namespace(tenant_id)
        if not chunks:
            return []
        ids = [self._chunk_id(chunk, tenant_id) for chunk in chunks]
        # Deduplicate identical chunks before sending a batch to Pinecone.
        unique = dict(zip(ids, chunks))
        entries = list(unique.items())
        for start in range(0, len(entries), 100):
            batch = entries[start:start + 100]
            vectors = await self._embed([chunk.page_content for _, chunk in batch])
            records = []
            for (chunk_id, chunk), vector in zip(batch, vectors):
                metadata = dict(chunk.metadata)
                metadata.update(text=chunk.page_content, tenant_id=tenant_id)
                if len(json.dumps(metadata, ensure_ascii=False).encode("utf-8")) > 40000:
                    raise ValueError("Chunk metadata exceeds Pinecone's 40 KB limit")
                records.append({"id": chunk_id, "values": vector, "metadata": metadata})
            await run_in_threadpool(self.index.upsert, vectors=records, namespace=namespace)
        return ids

    async def search(self, query: str, tenant_id: str, k: int = 4) -> list[SearchMatch]:
        namespace = self._namespace(tenant_id)
        if not 1 <= k <= 100:
            raise ValueError("k must be between 1 and 100")
        vector = (await self._embed([query]))[0]
        result = await run_in_threadpool(
            self.index.query, vector=vector, top_k=k, namespace=namespace,
            include_metadata=True, include_values=False,
        )
        matches = []
        for match in result.matches or []:
            metadata = dict(match.metadata or {})
            text = metadata.pop("text", "")
            metadata.pop("tenant_id", None)
            matches.append(SearchMatch(
                id=match.id, score=match.score,
                chunk=Chunk(page_content=text, metadata=metadata),
            ))
        return matches

    async def count(self, tenant_id: str) -> int:
        namespace = self._namespace(tenant_id)
        stats = await run_in_threadpool(self.index.describe_index_stats)
        summary = stats.namespaces.get(namespace)
        return summary.vector_count if summary else 0
