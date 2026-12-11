"""Private PDF lifecycle: catalog, storage, extraction and vector cleanup."""

from __future__ import annotations

import hashlib
import base64
import json
from datetime import UTC, datetime
from pathlib import PurePath
from urllib.parse import quote
from uuid import uuid4

import httpx
from fastapi import HTTPException
from starlette.concurrency import run_in_threadpool

from src.auth.service import _database_request
from src.config import settings
from src.ingestion.schemas import Evidence, Modality
from src.ingestion.sarvam import ocr_pdf
from src.ingestion.service import (
    MAX_UPLOAD_BYTES, PIPELINE_VERSION, chunk_document, extract_document, summarize_evidence,
)
from src.vector_store.schemas import Chunk
from src.vector_store.service import VectorStoreService


BUCKET = "tenant-pdfs"
EVIDENCE_BUCKET = "tenant-evidence"
SELECT_FIELDS = "id,enterprise_id,department_id,title,original_filename,mime_type,byte_size,page_count,revision,status,warnings,error_code,evidence_count,pipeline_version,created_at,updated_at,deleted_at"


class DocumentService:
    def __init__(self, vector_store: VectorStoreService | None = None):
        self.vector_store = vector_store

    @property
    def vectors(self) -> VectorStoreService:
        if self.vector_store is None:
            raise HTTPException(503, "Pinecone document index is not configured")
        return self.vector_store

    async def _db(self, method: str, path: str, *, params=None, body=None, representation=False):
        return await run_in_threadpool(
            _database_request, method, path, params=params, body=body,
            return_representation=representation,
        )

    @staticmethod
    def _storage_request(method: str, path: str, *, data: bytes | None = None,
                         bucket: str = BUCKET, media_type: str = "application/pdf"):
        key = settings.SUPABASE_SERVICE_ROLE_KEY
        if not key:
            raise HTTPException(503, "Private document storage is not configured")
        url = f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}/{quote(path, safe='/')}"
        headers = {"apikey": key, "Authorization": f"Bearer {key}"}
        if method == "POST":
            headers["Content-Type"] = media_type
        try:
            with httpx.Client(timeout=45.0) as client:
                response = client.request(method, url, headers=headers, content=data)
        except httpx.RequestError:
            raise HTTPException(503, "Private document storage is unavailable") from None
        if response.is_error:
            raise HTTPException(502, "Private document storage operation failed")
        return response.content

    async def _store(self, path: str, data: bytes) -> None:
        await run_in_threadpool(self._storage_request, "POST", path, data=data)

    async def _store_evidence(self, path: str, data: bytes, media_type: str) -> None:
        await run_in_threadpool(
            self._storage_request, "POST", path, data=data,
            bucket=EVIDENCE_BUCKET, media_type=media_type,
        )

    async def _read_file(self, path: str, bucket: str = BUCKET) -> bytes:
        return await run_in_threadpool(self._storage_request, "GET", path, bucket=bucket)

    async def _remove_file(self, path: str, bucket: str = BUCKET) -> None:
        # Storage's remove endpoint accepts object paths in a JSON array.
        key = settings.SUPABASE_SERVICE_ROLE_KEY
        if not key:
            raise HTTPException(503, "Private document storage is not configured")
        try:
            with httpx.Client(timeout=30.0) as client:
                response = client.delete(
                    f"{settings.SUPABASE_URL.rstrip('/')}/storage/v1/object/{bucket}",
                    headers={"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                    json={"prefixes": [path]},
                )
        except httpx.RequestError:
            raise HTTPException(503, "Private document storage is unavailable") from None
        if response.is_error:
            raise HTTPException(502, "Private document storage cleanup failed")

    @staticmethod
    def _namespace(enterprise_id: str, department_id: str) -> str:
        return f"{enterprise_id}/{department_id}"

    async def _row(self, document_id: str, enterprise_id: str, *, include_deleted=False) -> dict:
        params = {
            "select": "*", "id": f"eq.{document_id}",
            "enterprise_id": f"eq.{enterprise_id}", "limit": "1",
        }
        if not include_deleted:
            params["deleted_at"] = "is.null"
        rows = await self._db("GET", "documents", params=params)
        if not rows:
            raise HTTPException(404, "Document not found")
        return rows[0]

    @staticmethod
    def _require_department(principal: dict, department_id: str):
        if department_id not in principal["department_ids"]:
            raise HTTPException(404, "Department not found")

    @staticmethod
    def _require_admin(principal: dict):
        if principal["role"] != "admin":
            raise HTTPException(403, "Tenant admin access required")

    async def list(self, principal: dict, department_id: str | None, include_deleted: bool = False) -> list[dict]:
        if include_deleted:
            self._require_admin(principal)
        if department_id:
            self._require_department(principal, department_id)
        params = {
            "select": SELECT_FIELDS,
            "enterprise_id": f"eq.{principal['enterprise_id']}",
            "order": "created_at.desc", "limit": "200",
        }
        if department_id:
            params["department_id"] = f"eq.{department_id}"
        elif principal["role"] != "admin":
            if not principal["department_ids"]:
                return []
            params["department_id"] = f"in.({','.join(principal['department_ids'])})"
        if not include_deleted:
            params["deleted_at"] = "is.null"
        return await self._db("GET", "documents", params=params)

    async def get(self, principal: dict, document_id: str) -> dict:
        row = await self._row(document_id, principal["enterprise_id"])
        self._require_department(principal, row["department_id"])
        return row

    async def download(self, principal: dict, document_id: str) -> tuple[bytes, dict]:
        row = await self.get(principal, document_id)
        if row["status"] not in {"ready", "needs_review"}:
            raise HTTPException(409, "This PDF is not ready to download")
        return await self._read_file(row["storage_path"]), row

    async def rename(self, principal: dict, document_id: str, title: str) -> dict:
        self._require_admin(principal)
        row = await self._row(document_id, principal["enterprise_id"])
        body = {"title": title.strip()}
        result = await self._db("PATCH", "documents", params={
            "id": f"eq.{document_id}", "enterprise_id": f"eq.{principal['enterprise_id']}",
            "deleted_at": "is.null", "select": SELECT_FIELDS,
        }, body=body, representation=True)
        if not result:
            raise HTTPException(404, "Document not found")
        return result[0]

    async def _extract(self, data: bytes, filename: str, document_id: str,
                       title: str | None = None, revision: int = 1
                       ) -> tuple[list[Chunk], int, list[str], list[Evidence]]:
        extracted = await run_in_threadpool(extract_document, filename, data)
        has_text = any(item.modality == Modality.TEXT and item.content for item in extracted.evidence)
        if not has_text and settings.sarvam_api_key:
            ocr_evidence = await ocr_pdf(filename, data, extracted.pages)
            extracted.evidence.extend(ocr_evidence)
            extracted.warnings = [
                warning for warning in extracted.warnings
                if "image-only" not in warning.lower() and "ocr" not in warning.lower()
            ]
            extracted.warnings.append("Scanned page text was extracted with Sarvam Document AI OCR")
        extracted = await summarize_evidence(extracted)
        raw_chunks = await run_in_threadpool(
            chunk_document, extracted, filename, document_id, title, revision,
        )
        if not extracted.evidence:
            raise HTTPException(422, "No text, table, or image evidence was extracted from this PDF")
        validated = [Chunk.model_validate(chunk) for chunk in raw_chunks]
        if not validated:
            extracted.warnings.append(
                "No selectable text or table content was available for semantic indexing"
            )
        return validated, extracted.pages, list(dict.fromkeys(extracted.warnings)), extracted.evidence

    async def _delete_evidence_revision(self, document_id: str, enterprise_id: str,
                                        revision: int) -> None:
        rows = await self._db("GET", "document_evidence", params={
            "select": "storage_path", "document_id": f"eq.{document_id}",
            "enterprise_id": f"eq.{enterprise_id}", "document_revision": f"eq.{revision}",
        })
        for row in rows:
            if row.get("storage_path"):
                await self._remove_file(row["storage_path"], EVIDENCE_BUCKET)
        await self._db("DELETE", "document_evidence", params={
            "document_id": f"eq.{document_id}", "enterprise_id": f"eq.{enterprise_id}",
            "document_revision": f"eq.{revision}",
        })

    async def _persist_evidence(self, evidence: list[Evidence], enterprise_id: str,
                                department_id: str, document_id: str, revision: int) -> int:
        await self._delete_evidence_revision(document_id, enterprise_id, revision)
        inserted: list[str] = []
        try:
            for item in evidence:
                if item.modality == Modality.IMAGE:
                    payload = base64.b64decode(item.image_base64 or "", validate=True)
                    extension = {"image/jpeg": "jpg", "image/png": "png", "image/tiff": "tiff"}[item.media_type]
                    media_type = item.media_type
                else:
                    payload = json.dumps({"content": item.content}, ensure_ascii=False).encode("utf-8")
                    extension = "json"
                    media_type = "application/json"
                path = f"{enterprise_id}/{department_id}/{document_id}/{revision}/{item.evidence_id}.{extension}"
                await self._store_evidence(path, payload, media_type)
                inserted.append(path)
                await self._db("POST", "document_evidence", body={
                    "enterprise_id": enterprise_id, "department_id": department_id,
                    "document_id": document_id, "document_revision": revision,
                    "evidence_id": item.evidence_id, "modality": item.modality.value,
                    "page_number": item.page_number, "content": None,
                    "storage_path": path, "media_type": media_type,
                })
        except Exception:
            for path in inserted:
                try:
                    await self._remove_file(path, EVIDENCE_BUCKET)
                except Exception:
                    pass
            try:
                await self._db("DELETE", "document_evidence", params={
                    "document_id": f"eq.{document_id}", "enterprise_id": f"eq.{enterprise_id}",
                    "document_revision": f"eq.{revision}",
                })
            except Exception:
                pass
            raise
        return len(evidence)

    async def _index(self, chunks: list[Chunk], enterprise_id: str, department_id: str) -> list[str]:
        return await self.vectors.index_chunks(chunks, self._namespace(enterprise_id, department_id))

    async def _set_status(self, document_id: str, enterprise_id: str, status: str, **fields):
        return await self._db("PATCH", "documents", params={
            "id": f"eq.{document_id}", "enterprise_id": f"eq.{enterprise_id}",
            "select": SELECT_FIELDS,
        }, body={"status": status, **fields}, representation=True)

    async def upload(self, principal: dict, department_id: str, filename: str, data: bytes) -> dict:
        self._require_admin(principal)
        self._require_department(principal, department_id)
        self._validate_pdf(filename, data)
        enterprise_id = principal["enterprise_id"]
        document_id = str(uuid4())
        filename = PurePath(filename).name[:200]
        path = f"{enterprise_id}/{department_id}/{document_id}/1.pdf"
        title = PurePath(filename).stem[:200] or "Untitled PDF"
        sha = hashlib.sha256(data).hexdigest()
        rows = await self._db("POST", "documents", params={"select": "id"}, body={
            "id": document_id, "enterprise_id": enterprise_id, "department_id": department_id,
            "title": title, "original_filename": filename, "storage_path": path,
            "byte_size": len(data), "page_count": 0, "revision": 1,
            "content_sha256": sha, "status": "processing", "created_by": principal["user_id"],
        }, representation=True)
        indexed_ids: list[str] = []
        try:
            await self._store(path, data)
            chunks, pages, warnings, evidence = await self._extract(data, filename, document_id, title, 1)
            evidence_count = await self._persist_evidence(
                evidence, enterprise_id, department_id, document_id, 1,
            )
            indexed_ids = [self.vectors._chunk_id(chunk, self._namespace(enterprise_id, department_id)) for chunk in chunks]
            await self._index(chunks, enterprise_id, department_id)
            result = await self._set_status(
                document_id, enterprise_id, "needs_review" if warnings else "ready",
                chunk_ids=indexed_ids, page_count=pages, evidence_count=evidence_count,
                pipeline_version=PIPELINE_VERSION, warnings=warnings, error_code=None,
            )
            if not result:
                raise HTTPException(502, "Document catalog update failed")
            return result[0]
        except Exception as exc:
            try:
                if indexed_ids:
                    await self.vectors.delete_ids(indexed_ids, self._namespace(enterprise_id, department_id))
                await self._set_status(document_id, enterprise_id, "failed", error_code="ingestion_failed")
            except Exception:
                pass
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(502, "PDF ingestion failed") from exc

    async def replace(self, principal: dict, document_id: str, filename: str, data: bytes) -> dict:
        self._require_admin(principal)
        old = await self._row(document_id, principal["enterprise_id"])
        self._require_department(principal, old["department_id"])
        self._validate_pdf(filename, data)
        filename = PurePath(filename).name[:200]
        revision = int(old["revision"]) + 1
        path = f"{old['enterprise_id']}/{old['department_id']}/{document_id}/{revision}.pdf"
        started = await self._db("PATCH", "documents", params={
            "id": f"eq.{document_id}", "enterprise_id": f"eq.{old['enterprise_id']}",
            "deleted_at": "is.null", "status": "in.(ready,needs_review,failed)",
            "select": SELECT_FIELDS,
        }, body={"status": "processing"}, representation=True)
        if not started:
            raise HTTPException(409, "This PDF is already being changed or needs cleanup")
        new_ids: list[str] = []
        try:
            await self._store(path, data)
            new_title = PurePath(filename).stem[:200] or "Untitled PDF"
            chunks, pages, warnings, evidence = await self._extract(data, filename, document_id, new_title, revision)
            evidence_count = await self._persist_evidence(
                evidence, old["enterprise_id"], old["department_id"], document_id, revision,
            )
            new_ids = [self.vectors._chunk_id(chunk, self._namespace(old["enterprise_id"], old["department_id"])) for chunk in chunks]
            await self._index(chunks, old["enterprise_id"], old["department_id"])
            result = await self._set_status(
                document_id, old["enterprise_id"], "processing",
                title=new_title, original_filename=filename,
                storage_path=path, byte_size=len(data), page_count=pages, revision=revision,
                content_sha256=hashlib.sha256(data).hexdigest(), chunk_ids=new_ids,
                evidence_count=evidence_count, pipeline_version=PIPELINE_VERSION,
                warnings=warnings, error_code=None,
            )
            if not result:
                raise HTTPException(502, "Document catalog update failed")
            try:
                await self.vectors.delete_ids(old["chunk_ids"], self._namespace(old["enterprise_id"], old["department_id"]))
                await self._remove_file(old["storage_path"])
                await self._delete_evidence_revision(document_id, old["enterprise_id"], int(old["revision"]))
            except Exception as exc:
                await self._set_status(
                    document_id, old["enterprise_id"], "delete_failed",
                    chunk_ids=list(set(old["chunk_ids"] + new_ids)), error_code="previous_revision_cleanup_failed",
                    retired_storage_paths=list(set(old.get("retired_storage_paths", []) + [old["storage_path"]])),
                )
                raise HTTPException(502, "New PDF saved, but previous indexed revision needs cleanup") from exc
            completed = await self._set_status(
                document_id, old["enterprise_id"], "needs_review" if warnings else "ready",
                chunk_ids=new_ids, error_code=None, retired_storage_paths=[],
            )
            if not completed:
                raise HTTPException(502, "Document catalog update failed")
            return completed[0]
        except Exception as exc:
            # Keep the previous active index if the catalog still points to it.
            current = await self._row(document_id, old["enterprise_id"], include_deleted=True)
            if current["storage_path"] == old["storage_path"]:
                if new_ids:
                    try:
                        await self.vectors.delete_ids(new_ids, self._namespace(old["enterprise_id"], old["department_id"]))
                    except Exception:
                        pass
                try:
                    await self._delete_evidence_revision(document_id, old["enterprise_id"], revision)
                except Exception:
                    pass
                await self._set_status(document_id, old["enterprise_id"], old["status"], error_code=old.get("error_code"))
                try:
                    await self._remove_file(path)
                except Exception:
                    pass
            elif current["status"] == "processing":
                if new_ids:
                    try:
                        await self.vectors.delete_ids(new_ids, self._namespace(old["enterprise_id"], old["department_id"]))
                    except Exception:
                        pass
                await self._set_status(document_id, old["enterprise_id"], "failed", error_code="replacement_catalog_update_failed")
            if isinstance(exc, HTTPException):
                raise
            raise HTTPException(502, "PDF replacement failed") from exc

    async def delete(self, principal: dict, document_id: str) -> dict:
        self._require_admin(principal)
        row = await self._row(document_id, principal["enterprise_id"])
        self._require_department(principal, row["department_id"])
        started = await self._db("PATCH", "documents", params={
            "id": f"eq.{document_id}", "enterprise_id": f"eq.{row['enterprise_id']}",
            "deleted_at": "is.null", "status": "in.(ready,needs_review,failed,delete_failed)",
            "select": SELECT_FIELDS,
        }, body={"status": "deleting"}, representation=True)
        if not started:
            raise HTTPException(409, "This PDF is already being changed or needs cleanup")
        try:
            await self.vectors.delete_ids(row["chunk_ids"], self._namespace(row["enterprise_id"], row["department_id"]))
            for old_path in row.get("retired_storage_paths", []):
                await self._remove_file(old_path)
        except Exception as exc:
            await self._set_status(
                document_id, row["enterprise_id"], "delete_failed",
                deleted_at=datetime.now(UTC).isoformat(), error_code="index_or_storage_cleanup_failed",
            )
            raise HTTPException(502, "PDF hidden, but indexed chunks need cleanup") from exc
        try:
            rows = await self._set_status(
                document_id, row["enterprise_id"], "deleted", deleted_at=datetime.now(UTC).isoformat(),
                error_code=None, retired_storage_paths=[],
            )
            return rows[0]
        except Exception as exc:
            try:
                await self._set_status(
                    document_id, row["enterprise_id"], "delete_failed", chunk_ids=[],
                    deleted_at=datetime.now(UTC).isoformat(), error_code="catalog_update_failed",
                    retired_storage_paths=[],
                )
            except Exception:
                pass
            raise HTTPException(502, "Indexed chunks were removed, but the PDF catalog needs repair") from exc

    async def restore(self, principal: dict, document_id: str) -> dict:
        self._require_admin(principal)
        row = await self._row(document_id, principal["enterprise_id"], include_deleted=True)
        self._require_department(principal, row["department_id"])
        if row["status"] != "deleted":
            raise HTTPException(409, "Only deleted PDFs can be restored")
        data = await self._read_file(row["storage_path"])
        chunks, pages, warnings, evidence = await self._extract(
            data, row["original_filename"], document_id, row["title"], int(row["revision"]),
        )
        evidence_count = await self._persist_evidence(
            evidence, row["enterprise_id"], row["department_id"], document_id, int(row["revision"]),
        )
        indexed_ids = await self._index(chunks, row["enterprise_id"], row["department_id"])
        try:
            results = await self._db("PATCH", "documents", params={
                "id": f"eq.{document_id}", "enterprise_id": f"eq.{row['enterprise_id']}",
                "status": "eq.deleted", "select": SELECT_FIELDS,
            }, body={
                "status": "needs_review" if warnings else "ready", "deleted_at": None,
                "page_count": pages, "warnings": warnings, "chunk_ids": indexed_ids,
                "evidence_count": evidence_count, "pipeline_version": PIPELINE_VERSION,
                "error_code": None,
            }, representation=True)
            if not results:
                raise HTTPException(409, "Document changed while it was being restored")
            return results[0]
        except Exception:
            await self.vectors.delete_ids(indexed_ids, self._namespace(row["enterprise_id"], row["department_id"]))
            try:
                await self._delete_evidence_revision(document_id, row["enterprise_id"], int(row["revision"]))
            except Exception:
                pass
            raise

    async def retry(self, principal: dict, document_id: str) -> dict:
        self._require_admin(principal)
        row = await self._row(document_id, principal["enterprise_id"], include_deleted=True)
        self._require_department(principal, row["department_id"])
        if row["status"] not in {"failed", "delete_failed"}:
            raise HTTPException(409, "Only failed PDF operations can be retried")
        if row["status"] == "delete_failed":
            try:
                await self.vectors.delete_ids(row["chunk_ids"], self._namespace(row["enterprise_id"], row["department_id"]))
                if row["deleted_at"]:
                    for old_path in row.get("retired_storage_paths", []):
                        await self._remove_file(old_path)
                    return (await self._set_status(document_id, row["enterprise_id"], "deleted", chunk_ids=[], error_code=None, deleted_at=row["deleted_at"], retired_storage_paths=[]))[0]
                for old_path in row.get("retired_storage_paths", []):
                    await self._remove_file(old_path)
            except Exception as exc:
                raise HTTPException(502, "Previous PDF cleanup is still incomplete") from exc
        data = await self._read_file(row["storage_path"])
        chunks, pages, warnings, evidence = await self._extract(
            data, row["original_filename"], document_id, row["title"], int(row["revision"]),
        )
        evidence_count = await self._persist_evidence(
            evidence, row["enterprise_id"], row["department_id"], document_id, int(row["revision"]),
        )
        ids = await self._index(chunks, row["enterprise_id"], row["department_id"])
        result = await self._set_status(
            document_id, row["enterprise_id"], "needs_review" if warnings else "ready",
            deleted_at=None, page_count=pages, warnings=warnings, chunk_ids=ids,
            evidence_count=evidence_count, pipeline_version=PIPELINE_VERSION, error_code=None,
            retired_storage_paths=[],
        )
        return result[0]

    @staticmethod
    def _validate_pdf(filename: str, data: bytes):
        if PurePath(filename).suffix.lower() != ".pdf" or not data.startswith(b"%PDF-"):
            raise HTTPException(422, "Upload a valid PDF file")
        if not data or len(data) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "PDFs may not exceed 5 MB")
