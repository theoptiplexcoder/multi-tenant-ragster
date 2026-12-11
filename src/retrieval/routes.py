from fastapi import APIRouter, Depends, HTTPException

from src.auth.dependencies import CurrentPrincipal
from .dependencies import get_retrieval_service
from .schemas import AccessScope, RetrievalRequest, RetrievalResult
from .service import RetrievalService, RetrievalServiceError

retrieval_router = APIRouter()


@retrieval_router.post("", response_model=RetrievalResult)
async def retrieve(
    payload: RetrievalRequest,
    principal: CurrentPrincipal,
    service: RetrievalService = Depends(get_retrieval_service),
) -> RetrievalResult:
    departments = tuple(sorted(set(principal["department_ids"])))
    if not departments:
        raise HTTPException(403, "No authorized department is available")
    scope = AccessScope(
        tenant_id=principal["enterprise_id"], user_id=principal["user_id"],
        roles=(principal["role"],), departments=departments,
    )
    try:
        return await service.retrieve(payload, scope)
    except RetrievalServiceError as exc:
        raise HTTPException(502, "Evidence retrieval failed") from exc
