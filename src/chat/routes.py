from fastapi import APIRouter, Depends, HTTPException

from src.auth.dependencies import CurrentPrincipal
from src.chat.schemas import ChatRequest, ChatResponse
from src.chat.service import ChatConfigurationError, ChatGenerationError, ChatRetrievalError, ChatService
from src.retrieval.dependencies import get_retrieval_service
from src.retrieval.schemas import AccessScope
from src.retrieval.service import RetrievalService


chat_router = APIRouter()


@chat_router.post("", response_model=ChatResponse)
async def chat(
    payload: ChatRequest,
    principal: CurrentPrincipal,
    retrieval: RetrievalService = Depends(get_retrieval_service),
) -> ChatResponse:
    departments = tuple(sorted(set(principal["department_ids"])))
    if not departments:
        raise HTTPException(status_code=403, detail="No authorized department is available")
    scope = AccessScope(
        tenant_id=principal["enterprise_id"], user_id=principal["user_id"],
        roles=(principal["role"],), departments=departments,
    )
    try:
        return await ChatService(retrieval).answer(payload.query, payload.conversation_context, scope)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail="Retrieval authorization failed") from exc
    except ChatConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ChatRetrievalError as exc:
        raise HTTPException(status_code=502, detail="Evidence retrieval failed") from exc
    except ChatGenerationError as exc:
        raise HTTPException(status_code=502, detail="Chat answer generation failed") from exc
