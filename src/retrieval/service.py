"""Authorized Pinecone search followed by authoritative catalog/evidence checks."""

from __future__ import annotations

import asyncio
import json
import logging
from uuid import uuid4

from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from src.auth.service import _database_request
from src.documents.service import DocumentService, EVIDENCE_BUCKET
from src.retrieval.schemas import (
    AccessScope, EvidenceCandidate, RetrievalRequest, RetrievalResult, RetrievalStatus,
)
from src.vector_store.service import VectorStoreService

logger = logging.getLogger(__name__)


class RetrievalServiceError(RuntimeError):
    """All authorized provider searches failed."""


def _in_filter(values: list[str]) -> str:
    # IDs come from validated UUID principals/catalog rows or generated evidence
    # IDs; reject PostgREST filter syntax rather than interpolating arbitrary text.
    if not values or any(not value or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_" for ch in value) for value in values):
        raise ValueError("Invalid catalog identifier")
    return f"in.({','.join(values)})"


class RetrievalService:
    def __init__(self, vector_store: VectorStoreService, evidence_reader=None):
        self.vector_store = vector_store
        self.evidence_reader = evidence_reader

    async def _db(self, path: str, params: dict):
        return await run_in_threadpool(_database_request, "GET", path, params=params)

    async def _read_original(self, evidence_row: dict) -> str:
        if self.evidence_reader is not None:
            value = self.evidence_reader(evidence_row)
            if hasattr(value, "__await__"):
                value = await value
        else:
            raw = await run_in_threadpool(
                DocumentService._storage_request, "GET", evidence_row["storage_path"],
                bucket=EVIDENCE_BUCKET,
            )
            value = json.loads(raw.decode("utf-8")).get("content")
        if not isinstance(value, str) or not value:
            raise ValueError("Invalid stored evidence payload")
        return value

    async def retrieve(self, request: RetrievalRequest, scope: AccessScope) -> RetrievalResult:
        trace_id = str(uuid4())
        departments = tuple(dict.fromkeys(scope.departments))
        if not departments:
            raise HTTPException(403, "No authorized department is available")

        semaphore = asyncio.Semaphore(4)

        async def search_department(department_id: str):
            async with semaphore:
                return department_id, await self.vector_store.search(
                    request.query, f"{scope.tenant_id}/{department_id}", request.k,
                )

        results = await asyncio.gather(*(search_department(dep) for dep in departments), return_exceptions=True)
        warnings: list[str] = []
        candidates = []
        success_count = 0
        for department_id, result in zip(departments, results):
            if isinstance(result, Exception):
                logger.warning("Retrieval search failed for authorized department (trace_id=%s)", trace_id)
                warnings.append("Search was unavailable for one or more authorized departments")
                continue
            success_count += 1
            for match in result[1]:
                metadata = match.chunk.metadata
                document_id = metadata.get("document_id")
                evidence_id = metadata.get("evidence_id")
                revision = metadata.get("document_revision", 1)
                page = metadata.get("page", metadata.get("page_number", 1))
                try:
                    revision, page = int(revision), int(page)
                except (TypeError, ValueError):
                    warnings.append("A malformed search reference was ignored")
                    continue
                if not isinstance(document_id, str) or not isinstance(evidence_id, str):
                    warnings.append("An untracked Pinecone result was ignored")
                    continue
                candidates.append({
                    "match": match, "department_id": department_id,
                    "document_id": document_id, "evidence_id": evidence_id,
                    "revision": revision, "page": page,
                })

        if success_count == 0:
            raise RetrievalServiceError("Search failed for every authorized department")
        candidates.sort(key=lambda item: (-float(item["match"].score), item["department_id"], item["match"].id))

        # Resolve through rows filtered by both verified enterprise and
        # authorized department. Pinecone metadata alone never grants access.
        resolved: list[EvidenceCandidate] = []
        for department_id in departments:
            department_candidates = [c for c in candidates if c["department_id"] == department_id]
            if not department_candidates:
                continue
            try:
                docs = await self._db("documents", {
                    "select": "id,enterprise_id,department_id,title,revision,status,deleted_at",
                    "enterprise_id": f"eq.{scope.tenant_id}",
                    "department_id": f"eq.{department_id}",
                    "id": _in_filter(list(dict.fromkeys(c["document_id"] for c in department_candidates))),
                    "status": "in.(ready,needs_review)", "deleted_at": "is.null", "limit": "200",
                })
                doc_by_revision = {(row["id"], int(row["revision"])): row for row in docs}
                valid = [c for c in department_candidates if (c["document_id"], c["revision"]) in doc_by_revision]
                if not valid:
                    warnings.append("Search results without an active catalog revision were ignored")
                    continue
                evidence_rows = await self._db("document_evidence", {
                    "select": "evidence_id,document_id,document_revision,modality,page_number,content,storage_path",
                    "enterprise_id": f"eq.{scope.tenant_id}",
                    "department_id": f"eq.{department_id}",
                    "document_id": _in_filter(list(dict.fromkeys(c["document_id"] for c in valid))),
                    "evidence_id": _in_filter(list(dict.fromkeys(c["evidence_id"] for c in valid))),
                    "limit": "500",
                })
                evidence_by_key = {
                    (r["document_id"], int(r["document_revision"]), r["evidence_id"]): r
                    for r in evidence_rows
                }
                for candidate in valid:
                    key = (candidate["document_id"], candidate["revision"], candidate["evidence_id"])
                    original = evidence_by_key.get(key)
                    if original is None:
                        warnings.append("A stale or missing evidence reference was ignored")
                        continue
                    doc = doc_by_revision[(candidate["document_id"], candidate["revision"])]
                    match = candidate["match"]
                    modality = original["modality"]
                    if modality == "image":
                        # Raw image bytes remain in private Storage. Until a
                        # vision summary provider is configured, return the
                        # indexed descriptive text without exposing bytes.
                        content = match.chunk.page_content
                    else:
                        try:
                            content = await self._read_original(original)
                        except (ValueError, TypeError, KeyError, HTTPException):
                            warnings.append("An invalid or unavailable evidence object was ignored")
                            continue
                    resolved.append(EvidenceCandidate(
                        chunk_id=match.id, document_id=doc["id"],
                        document_title=doc["title"], department_id=department_id,
                        evidence_id=original["evidence_id"], document_revision=candidate["revision"],
                        modality=modality, page_number=int(original["page_number"]),
                        score=float(match.score), matched_text=match.chunk.page_content,
                        content=content[:20000],
                    ))
            except HTTPException:
                logger.exception("Catalog validation failed during retrieval (trace_id=%s)", trace_id)
                warnings.append("Some search results could not be validated against the document catalog")

        # A page/evidence may have several matching chunks; retain its best rank.
        unique: dict[tuple[str, str, int, str], EvidenceCandidate] = {}
        for candidate in resolved:
            key = (candidate.department_id, candidate.document_id,
                   candidate.document_revision, candidate.evidence_id)
            previous = unique.get(key)
            if previous is None or candidate.score > previous.score:
                unique[key] = candidate
        final = sorted(unique.values(), key=lambda item: (-item.score, item.department_id, item.chunk_id))[:request.k]
        status = RetrievalStatus.NO_RESULTS if not final else (RetrievalStatus.PARTIAL if warnings else RetrievalStatus.COMPLETE)
        return RetrievalResult(evidence=final, status=status, trace_id=trace_id,
                               warnings=list(dict.fromkeys(warnings)))
