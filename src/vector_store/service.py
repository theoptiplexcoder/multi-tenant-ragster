"""One shared Pinecone document index; verified enterprise/department keys are namespaces.

The existing schema embeds ``chunk_text`` in Pinecone. Azure embeddings are
only used by the standalone embeddings API, not this storage path.
"""

import hashlib
import json

from starlette.concurrency import run_in_threadpool

from .schemas import Chunk, SearchMatch


class VectorStoreService:
    TEXT_FIELD = "chunk_text"
    METADATA_FIELD = "ragster_metadata"

    def __init__(self, index):
        self.index = index

    @staticmethod
    def _namespace(tenant_id: str) -> str:
        if not tenant_id or not tenant_id.strip():
            raise ValueError("A non-empty tenant_id is required")
        return tenant_id

    @staticmethod
    def _chunk_id(chunk: Chunk, tenant_id: str) -> str:
        identity = [tenant_id, chunk.metadata.get("source", ""),
                    chunk.metadata.get("page", ""), chunk.page_content]
        if chunk.metadata.get("document_id"):
            identity.insert(1, chunk.metadata["document_id"])
            identity.insert(2, chunk.metadata.get("document_revision", 1))
            identity.insert(3, chunk.metadata.get("evidence_id", ""))
            identity.insert(4, chunk.metadata.get("unit_number", 0))
        payload = json.dumps(
            identity,
            ensure_ascii=False, separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    async def index_chunks(self, chunks: list[Chunk], tenant_id: str) -> list[str]:
        namespace = self._namespace(tenant_id)
        if not chunks:
            return []
        ids = [self._chunk_id(chunk, tenant_id) for chunk in chunks]
        # Keep caller metadata inside a JSON string: no collisions with schema
        # fields, document IDs, or the authoritative tenant identity.
        documents = []
        for chunk_id, chunk in dict(zip(ids, chunks)).items():
            metadata = dict(chunk.metadata)
            metadata.pop("tenant_id", None)
            document = {
                "_id": chunk_id,
                self.TEXT_FIELD: chunk.page_content,
                self.METADATA_FIELD: json.dumps(metadata, ensure_ascii=False),
            }
            if len(json.dumps({self.METADATA_FIELD: document[self.METADATA_FIELD]},
                              ensure_ascii=False).encode("utf-8")) > 40000:
                raise ValueError("Chunk metadata exceeds Pinecone's 40 KB limit")
            documents.append(document)
        # Bound both count (integrated embedding max 96) and encoded payload.
        # Measure ASCII-escaped JSON conservatively, including Unicode expansion.
        batches = []
        batch = []
        batch_bytes = 0
        for document in documents:
            size = len(json.dumps(document).encode("utf-8")) + 2
            if batch and (len(batch) >= 16 or batch_bytes + size > 1_500_000):
                batches.append(batch)
                batch, batch_bytes = [], 0
            batch.append(document)
            batch_bytes += size
        if batch:
            batches.append(batch)
        for batch in batches:
            result = await run_in_threadpool(
                self.index.documents.upsert, documents=batch, namespace=namespace,
            )
            if result.upserted_count != len(batch):
                raise RuntimeError("Pinecone did not accept every document in the batch")
        return ids

    async def search(self, query: str, tenant_id: str, k: int = 4) -> list[SearchMatch]:
        namespace = self._namespace(tenant_id)
        if not 1 <= k <= 100:
            raise ValueError("k must be between 1 and 100")
        result = await run_in_threadpool(
            self.index.documents.search,
            namespace=namespace, top_k=k,
            score_by=[{"type": "embed", "fields": [self.TEXT_FIELD], "query": query}],
            include_fields=[self.TEXT_FIELD, self.METADATA_FIELD],
        )
        matches = []
        for match in result.matches or []:
            fields = match.to_dict()
            metadata = json.loads(fields.get(self.METADATA_FIELD, "{}"))
            matches.append(SearchMatch(
                id=match.id, score=match.score,
                chunk=Chunk(page_content=fields[self.TEXT_FIELD], metadata=metadata),
            ))
        return matches

    async def count(self, tenant_id: str) -> int:
        namespace = self._namespace(tenant_id)
        stats = await run_in_threadpool(self.index.describe_index_stats)
        summary = stats.namespaces.get(namespace)
        return summary.vector_count if summary else 0

    async def delete_ids(self, ids: list[str], tenant_id: str) -> None:
        """Delete known document chunk IDs from a verified namespace."""
        namespace = self._namespace(tenant_id)
        if not ids:
            return
        for offset in range(0, len(ids), 1000):
            await run_in_threadpool(
                self.index.documents.delete,
                namespace=namespace, ids=ids[offset:offset + 1000],
            )
