from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from src.auth.dependencies import CurrentPrincipal
from src.documents.service import DocumentService
from src.ingestion.dependencies import get_ingestion_dependencies
from src.vector_store.service import VectorStoreService

ingestion_router = APIRouter()


@ingestion_router.post("/ingest", status_code=status.HTTP_201_CREATED)
async def ingest_pdf(
    principal: CurrentPrincipal,
    department_id: str = Form(min_length=1, max_length=64),
    file: UploadFile = File(...),
    store: VectorStoreService = Depends(get_ingestion_dependencies),
):
    from src.ingestion.service import MAX_UPLOAD_BYTES

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "PDFs may not exceed 5 MB")
    return await DocumentService(store).upload(
        principal, department_id, file.filename or "upload.pdf", data,
    )
