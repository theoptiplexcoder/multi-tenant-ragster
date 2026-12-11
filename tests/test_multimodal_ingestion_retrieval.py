import asyncio
import json
import os
import re
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import pymupdf

from src.documents.service import DocumentService
from src.ingestion.schemas import Modality
from src.ingestion.service import chunk_document, extract_document
from src.retrieval.schemas import AccessScope, RetrievalRequest
from src.retrieval.service import RetrievalService
from src.vector_store.schemas import Chunk, SearchMatch
from src.vector_store.service import VectorStoreService


def make_text_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), text, fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


class MemoryVectorStore:
    def __init__(self):
        self.rows = {}

    @staticmethod
    def _chunk_id(chunk: Chunk, namespace: str) -> str:
        return VectorStoreService._chunk_id(chunk, namespace)

    async def index_chunks(self, chunks: list[Chunk], namespace: str) -> list[str]:
        ids = []
        for chunk in chunks:
            chunk_id = self._chunk_id(chunk, namespace)
            self.rows[(namespace, chunk_id)] = chunk
            ids.append(chunk_id)
        return ids

    async def search(self, query: str, namespace: str, k: int = 4) -> list[SearchMatch]:
        query_terms = set(re.findall(r"\w+", query.lower()))
        scored = []
        for (row_namespace, chunk_id), chunk in self.rows.items():
            if namespace != row_namespace:
                continue
            terms = set(re.findall(r"\w+", chunk.page_content.lower()))
            overlap = len(query_terms & terms)
            if overlap:
                scored.append(SearchMatch(id=chunk_id, score=overlap / max(1, len(query_terms)), chunk=chunk))
        return sorted(scored, key=lambda item: (-item.score, item.id))[:k]

    async def delete_ids(self, ids: list[str], namespace: str) -> None:
        for chunk_id in ids:
            self.rows.pop((namespace, chunk_id), None)


class MemoryDocumentService(DocumentService):
    def __init__(self, vector_store):
        super().__init__(vector_store)
        self.tables = {"documents": [], "document_evidence": []}
        self.objects = {}

    async def _db(self, method, path, *, params=None, body=None, representation=False):
        return self._run_db(method, path, params=params, body=body, representation=representation)

    def _run_db(self, method, path, *, params=None, body=None, representation=False):
        table = self.tables[path]
        if method == "POST":
            row = dict(body)
            if path == "documents":
                row.update({"created_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-01T00:00:00Z",
                            "deleted_at": None, "warnings": [], "error_code": None,
                            "chunk_ids": [], "retired_storage_paths": []})
            table.append(row)
            return [row] if representation else []
        if method == "DELETE":
            matches = [row for row in table if self._matches(row, params or {})]
            table[:] = [row for row in table if row not in matches]
            return matches if representation else []
        matches = [row for row in table if self._matches(row, params or {})]
        if method == "PATCH":
            for row in matches:
                row.update(body or {})
            return matches if representation else []
        return matches

    @staticmethod
    def _matches(row, params):
        for key, value in params.items():
            if key in {"select", "order", "limit"}:
                continue
            actual = row.get(key)
            if value.startswith("eq.") and actual != value[3:]:
                if not (key in {"revision", "document_revision"} and str(actual) == value[3:]):
                    return False
            elif value == "is.null" and actual is not None:
                return False
            elif value.startswith("in.("):
                choices = value[4:-1].split(",")
                if str(actual) not in choices:
                    return False
        return True

    async def _store(self, path, data):
        self.objects[("tenant-pdfs", path)] = data

    async def _store_evidence(self, path, data, media_type):
        self.objects[("tenant-evidence", path)] = data

    async def _remove_file(self, path, bucket="tenant-pdfs"):
        self.objects.pop((bucket, path), None)

    async def _read_file(self, path, bucket="tenant-pdfs"):
        return self.objects[(bucket, path)]


def test_pdf_ingestion_indexes_document_and_evidence(monkeypatch):
    async def direct(func, *args, **kwargs):
        return func(*args, **kwargs)

    # This environment's AnyIO worker portal blocks on run_in_threadpool; keep
    # this integration test focused on ingestion/retrieval contracts.
    monkeypatch.setattr("src.documents.service.run_in_threadpool", direct)

    async def no_summary(extracted):
        return extracted

    monkeypatch.setattr("src.documents.service.summarize_evidence", no_summary)

    async def run():
        store = MemoryVectorStore()
        docs = MemoryDocumentService(store)
        enterprise_id, department_id, user_id = (str(uuid4()) for _ in range(3))
        principal = {
            "enterprise_id": enterprise_id, "tenant_id": enterprise_id,
            "department_ids": [department_id], "role": "admin", "user_id": user_id,
        }
        sem6_path = os.environ.get("RAGSTER_SEM6_PDF")
        if sem6_path and Path(sem6_path).is_file():
            pdf = Path(sem6_path).read_bytes()
            filename = Path(sem6_path).name
        else:
            pdf = make_text_pdf("Semester six networks final examination. TCP congestion control and routing protocols.")
            filename = "synthetic-sem6.pdf"
        extracted = extract_document(filename, pdf)

        uploaded = await docs.upload(principal, department_id, filename, pdf)
        assert uploaded["page_count"] == extracted.pages
        assert uploaded["evidence_count"] >= 1
        assert bool(uploaded["chunk_ids"]) == bool(chunk_document(extracted, filename, uploaded["id"]))
        if uploaded["chunk_ids"]:
            assert uploaded["status"] in {"ready", "needs_review"}
        else:
            assert uploaded["status"] == "needs_review"
        assert len(store.rows) == len(uploaded["chunk_ids"])
        assert all(row["enterprise_id"] == enterprise_id for row in docs.tables["documents"])

    asyncio.run(run())


def test_retrieval_resolves_only_active_authorized_evidence(monkeypatch):
    async def direct(func, *args, **kwargs):
        return func(*args, **kwargs)

    monkeypatch.setattr("src.retrieval.service.run_in_threadpool", direct)

    async def run():
        store = MemoryVectorStore()
        docs = MemoryDocumentService(store)
        enterprise_id, department_id, user_id, document_id = (str(uuid4()) for _ in range(4))
        pdf = make_text_pdf("Semester six networks final examination. TCP congestion control and routing protocols.")
        extracted = extract_document("sem6.pdf", pdf)
        chunks = [Chunk.model_validate(x) for x in chunk_document(extracted, "sem6.pdf", document_id)]
        docs.tables["documents"].append({
            "id": document_id, "enterprise_id": enterprise_id, "department_id": department_id,
            "title": "sem6", "revision": 1, "status": "ready", "deleted_at": None,
        })
        for evidence in extracted.evidence:
            if evidence.modality == Modality.IMAGE:
                continue
            path = f"{enterprise_id}/{department_id}/{document_id}/1/{evidence.evidence_id}.json"
            docs.objects[("tenant-evidence", path)] = json.dumps(
                {"content": evidence.content}, ensure_ascii=False,
            ).encode("utf-8")
            docs.tables["document_evidence"].append({
                "enterprise_id": enterprise_id, "department_id": department_id,
                "document_id": document_id, "document_revision": 1,
                "evidence_id": evidence.evidence_id, "modality": evidence.modality.value,
                "page_number": evidence.page_number, "content": None,
                "storage_path": path, "media_type": "application/json",
            })
        await store.index_chunks(chunks, f"{enterprise_id}/{department_id}")

        def database_request(method, path, *, params=None, body=None, return_representation=False):
            return docs._run_db(method, path, params=params, body=body,
                                representation=return_representation)

        async def read_evidence(row):
            raw = docs.objects[("tenant-evidence", row["storage_path"])]
            return json.loads(raw.decode("utf-8"))["content"]

        scope = AccessScope(tenant_id=enterprise_id, user_id=user_id,
                            roles=("member",), departments=(department_id,))
        with patch("src.retrieval.service._database_request", side_effect=database_request):
            result = await RetrievalService(store, evidence_reader=read_evidence).retrieve(
                RetrievalRequest(query="TCP congestion control"), scope,
            )
        assert result.evidence
        assert result.evidence[0].document_id == document_id
        assert result.evidence[0].department_id == department_id
        assert result.evidence[0].modality == "text"
        assert "congestion control" in result.evidence[0].content.lower()

        # A stale catalog state removes a result even while a Pinecone copy remains.
        docs.tables["documents"][0]["status"] = "deleted"
        with patch("src.retrieval.service._database_request", side_effect=database_request):
            stale = await RetrievalService(store, evidence_reader=read_evidence).retrieve(
                RetrievalRequest(query="TCP congestion control"), scope,
            )
        assert not stale.evidence
        assert stale.status.value == "NO_RESULTS"

        no_access = AccessScope(tenant_id=enterprise_id, user_id=user_id,
                                roles=("member",), departments=())
        try:
            await RetrievalService(store, evidence_reader=read_evidence).retrieve(
                RetrievalRequest(query="TCP"), no_access,
            )
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 403
        else:
            raise AssertionError("empty department scope must fail closed")

    asyncio.run(run())


def test_available_kannada_pdf_extracts_and_stores_image_only_evidence(monkeypatch):
    pdf_path = Path(__file__).resolve().parents[1] / "kannada.pdf"
    if not pdf_path.is_file():
        return
    async def direct(func, *args, **kwargs):
        return func(*args, **kwargs)

    async def no_summary(extracted):
        return extracted

    async def fake_ocr(filename, data, page_count):
        from src.ingestion.schemas import Evidence
        return [Evidence(
            evidence_id="p1-text-sarvam-test", modality=Modality.TEXT,
            page_number=1, content="Kannada OCR sample text for retrieval",
        )]

    monkeypatch.setattr("src.documents.service.run_in_threadpool", direct)
    monkeypatch.setattr("src.documents.service.summarize_evidence", no_summary)
    monkeypatch.setattr("src.documents.service.ocr_pdf", fake_ocr)
    monkeypatch.setattr("src.documents.service.settings.sarvam_api_key", "test-key")
    extracted = extract_document(pdf_path.name, pdf_path.read_bytes())
    assert extracted.pages == 6
    assert any(item.modality == Modality.IMAGE for item in extracted.evidence)
    assert any("OCR" in warning or "image-only" in warning for warning in extracted.warnings)
    assert not chunk_document(extracted, pdf_path.name, "fixture-document")

    async def run_upload():
        store = MemoryVectorStore()
        documents = MemoryDocumentService(store)
        principal = {
            "enterprise_id": str(uuid4()), "tenant_id": str(uuid4()),
            "department_ids": [str(uuid4())], "role": "admin", "user_id": str(uuid4()),
        }
        # Keep the tenant ID and department ID consistent with their source rows.
        principal["tenant_id"] = principal["enterprise_id"]
        result = await documents.upload(principal, principal["department_ids"][0],
                                        pdf_path.name, pdf_path.read_bytes())
        assert result["status"] in {"ready", "needs_review"}
        assert result["evidence_count"] == len(extracted.evidence) + 1
        assert result["chunk_ids"]
        assert len([key for key in documents.objects if key[0] == "tenant-evidence"]) == len(extracted.evidence) + 1

    asyncio.run(run_upload())
