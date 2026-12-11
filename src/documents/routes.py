from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import Response

from src.auth.dependencies import CurrentPrincipal
from src.vector_store.dependencies import get_vector_store_service
from src.vector_store.service import VectorStoreService
from .schemas import DocumentRename, DocumentResponse
from .service import DocumentService, MAX_UPLOAD_BYTES


documents_router = APIRouter()


@documents_router.get("", response_model=list[DocumentResponse])
async def list_documents(
    principal: CurrentPrincipal,
    department_id: str | None = Query(default=None, min_length=1, max_length=64),
    include_deleted: bool = False,
):
    return await DocumentService().list(principal, department_id, include_deleted)


@documents_router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    principal: CurrentPrincipal,
    department_id: str = Form(min_length=1, max_length=64),
    file: UploadFile = File(...),
    store: VectorStoreService = Depends(get_vector_store_service),
):
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "PDFs may not exceed 5 MB")
    return await DocumentService(store).upload(principal, department_id, file.filename or "upload.pdf", data)


@documents_router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: str,
    principal: CurrentPrincipal,
):
    return await DocumentService().get(principal, document_id)


@documents_router.get("/{document_id}/download")
async def download_document(
    document_id: str,
    principal: CurrentPrincipal,
):
    data, row = await DocumentService().download(principal, document_id)
    filename = quote(row["original_filename"], safe="")
    return Response(data, media_type="application/pdf", headers={
        "Content-Disposition": f"attachment; filename*=UTF-8''{filename}",
        "Cache-Control": "private, no-store",
        "X-Content-Type-Options": "nosniff",
    })


@documents_router.patch("/{document_id}", response_model=DocumentResponse)
async def rename_document(
    document_id: str,
    body: DocumentRename,
    principal: CurrentPrincipal,
):
    return await DocumentService().rename(principal, document_id, body.title)


@documents_router.post("/{document_id}/replace", response_model=DocumentResponse)
async def replace_document(
    document_id: str,
    principal: CurrentPrincipal,
    file: UploadFile = File(...),
    store: VectorStoreService = Depends(get_vector_store_service),
):
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "PDFs may not exceed 5 MB")
    return await DocumentService(store).replace(principal, document_id, file.filename or "replacement.pdf", data)


@documents_router.delete("/{document_id}", response_model=DocumentResponse)
async def delete_document(
    document_id: str,
    principal: CurrentPrincipal,
    store: VectorStoreService = Depends(get_vector_store_service),
):
    return await DocumentService(store).delete(principal, document_id)


@documents_router.post("/{document_id}/restore", response_model=DocumentResponse)
async def restore_document(
    document_id: str,
    principal: CurrentPrincipal,
    store: VectorStoreService = Depends(get_vector_store_service),
):
    return await DocumentService(store).restore(principal, document_id)


@documents_router.post("/{document_id}/retry", response_model=DocumentResponse)
async def retry_document(
    document_id: str,
    principal: CurrentPrincipal,
    store: VectorStoreService = Depends(get_vector_store_service),
):
    return await DocumentService(store).retry(principal, document_id)
