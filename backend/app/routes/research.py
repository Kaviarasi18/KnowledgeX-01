from fastapi import APIRouter, Depends, HTTPException

from ..schemas.research import (
    ComparisonRequest,
    ComparisonResponse,
    DocumentResearchRequest,
    InsightsResponse,
    ResearchReportRequest,
    ResearchReportResponse,
)
from ..services.auth_service import AuthUser, require_user, resolve_direct_user
from ..rag_pipeline.embedding_service import EmbeddingModelError
from ..services.gemini_provider import (
    GeminiApiKeyMissingError,
    GeminiAuthenticationError,
    GeminiProviderError,
    GeminiRateLimitError,
    GeminiTimeoutError,
)
from ..rag_pipeline.qdrant_service import QdrantConfigurationError
from ..services.research_service import (
    ResearchGenerationError,
    SelectedDocumentNotFoundError,
    SelectedDocumentNotIndexedError,
    compare_documents,
    generate_insights,
    generate_report,
)

router = APIRouter(prefix="/research", tags=["research"])


def _research_error(exc: Exception) -> HTTPException:
    if isinstance(exc, SelectedDocumentNotFoundError):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, SelectedDocumentNotIndexedError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, QdrantConfigurationError):
        return HTTPException(status_code=409, detail=str(exc))
    if isinstance(exc, GeminiTimeoutError):
        return HTTPException(status_code=504, detail=str(exc))
    if isinstance(exc, (GeminiApiKeyMissingError, GeminiAuthenticationError, EmbeddingModelError)):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, GeminiRateLimitError):
        return HTTPException(status_code=429, detail=str(exc))
    if isinstance(exc, (ResearchGenerationError, GeminiProviderError)):
        return HTTPException(status_code=502, detail=str(exc))
    if isinstance(exc, (OSError, RuntimeError, ValueError)):
        return HTTPException(status_code=503, detail="Document retrieval is unavailable.")
    return HTTPException(status_code=500, detail="Research generation failed.")


@router.post("/compare", response_model=ComparisonResponse)
def compare(request: ComparisonRequest,
            current_user: AuthUser = Depends(require_user)) -> ComparisonResponse:
    current_user = resolve_direct_user(current_user)
    try:
        if current_user.id is None:
            return ComparisonResponse(**compare_documents(request))
        return ComparisonResponse(**compare_documents(request, owner_id=current_user.id))
    except Exception as exc:
        raise _research_error(exc) from exc


@router.post("/insights", response_model=InsightsResponse)
def insights(request: DocumentResearchRequest,
             current_user: AuthUser = Depends(require_user)) -> InsightsResponse:
    current_user = resolve_direct_user(current_user)
    try:
        if current_user.id is None:
            return InsightsResponse(**generate_insights(request))
        return InsightsResponse(**generate_insights(request, owner_id=current_user.id))
    except Exception as exc:
        raise _research_error(exc) from exc


@router.post("/report", response_model=ResearchReportResponse)
def report(request: ResearchReportRequest,
            current_user: AuthUser = Depends(require_user)) -> ResearchReportResponse:
    current_user = resolve_direct_user(current_user)
    try:
        if current_user.id is None:
             return ResearchReportResponse(**generate_report(request))
        return ResearchReportResponse(**generate_report(request, owner_id=current_user.id))
    except Exception as exc:
        raise _research_error(exc) from exc
