import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from ..config import settings
from ..services.auth_service import AuthUser, require_user, resolve_direct_user
from .documents import ensure_document_owner
from ..rag_pipeline.embedding_service import (
    EmbeddingError,
    EmbeddingModelError,
    ProcessedDocumentError,
    generate_embeddings,
)


router = APIRouter(tags=["embeddings"])


@router.post("/{document_id}/embed")
async def embed_document(document_id: str,
                         current_user: AuthUser = Depends(require_user)) -> dict:
    current_user = resolve_direct_user(current_user)
    try:
        uuid.UUID(document_id)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid document ID.",
        )

    ensure_document_owner(Path(settings.upload_dir), document_id, current_user.id)
    processed_path = Path(settings.processed_dir) / f"{document_id}.json"
    if not processed_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Processed document not found. Run the document processing endpoint first.",
        )

    embeddings_dir = Path(settings.embeddings_dir)
    output_path = embeddings_dir / f"{document_id}.json"
    try:
        result = generate_embeddings(
            processed_path=processed_path,
            output_path=output_path,
            model_name=settings.embedding_model_name,
            batch_size=settings.embedding_batch_size,
            normalize=settings.embedding_normalize,
        )
    except ProcessedDocumentError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except EmbeddingModelError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except EmbeddingError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return {
        "document_id": result["document_id"],
        "filename": result["filename"],
        "model_name": result["model_name"],
        "embedding_dimension": result["embedding_dimension"],
        "total_chunks": len(result["chunks"]),
        "embedded_chunks": len(result["chunks"]),
        "status": "completed",
        "output_file": f"data/embeddings/{document_id}.json",
    }
