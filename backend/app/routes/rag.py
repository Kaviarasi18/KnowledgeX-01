import uuid

from fastapi import APIRouter, Depends, HTTPException

from ..config import settings
from ..services.auth_service import AuthUser, require_user, resolve_direct_user
from ..schemas.rag import AskRequest, AskResponse
from ..rag_pipeline.embedding_service import EmbeddingModelError
from ..services.gemini_provider import (
    GeminiApiKeyMissingError,
    GeminiAuthenticationError,
    GeminiProviderError,
    GeminiRateLimitError,
    GeminiTimeoutError,
)
from ..rag_pipeline.rag_service import (
    answer_question,
)

router = APIRouter(tags=["RAG"])


@router.post("/ask", response_model=AskResponse)
def ask(request: AskRequest,
        current_user: AuthUser = Depends(require_user)) -> AskResponse:
    current_user = resolve_direct_user(current_user)
    if request.document_id is not None:
        try:
            uuid.UUID(request.document_id)
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="Invalid document ID.")
    top_k = request.top_k if request.top_k is not None else settings.rag_top_k_default
    if top_k > settings.rag_top_k_max:
        raise HTTPException(status_code=422, detail=f"top_k must not exceed {settings.rag_top_k_max}.")
    try:
        if current_user.id is None:
            result = answer_question(request.question, top_k, request.document_id)
        else:
            result = answer_question(request.question, top_k, request.document_id, owner_id=current_user.id)
    except GeminiTimeoutError as exc:
        raise HTTPException(status_code=504, detail=str(exc)) from exc
    except GeminiApiKeyMissingError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiAuthenticationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except GeminiRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except GeminiProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except EmbeddingModelError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503, detail="Document retrieval is unavailable.") from exc
    return AskResponse(**result)
