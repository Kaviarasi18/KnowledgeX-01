import math
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from ..config import settings
from ..services.auth_service import AuthUser, require_user, resolve_direct_user
from .documents import ensure_document_owner
from ..schemas.search import SearchRequest, SearchResult
from ..rag_pipeline.qdrant_service import (
    EmbeddingFileError,
    QdrantConfigurationError,
    open_store,
    validate_vector,
)
from ..rag_pipeline.bm25_service import invalidate_bm25_cache

router = APIRouter(tags=["vector search"])


@router.post("/documents/{document_id}/index")
def index_document(document_id: str,
                   current_user: AuthUser = Depends(require_user)) -> dict:
    current_user = resolve_direct_user(current_user)
    try:
        uuid.UUID(document_id)
    except (ValueError, AttributeError):
        raise HTTPException(status_code=400, detail="Invalid document ID.")
    ensure_document_owner(Path(settings.upload_dir), document_id, current_user.id)
    path = Path(settings.embeddings_dir) / f"{document_id}.json"
    try:
        with open_store() as store:
            if current_user.id is None:
                indexed = store.index_file(path, document_id)
            else:
                indexed = store.index_file(path, document_id, owner_id=current_user.id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EmbeddingFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except QdrantConfigurationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail="Qdrant indexing failed.") from exc
    invalidate_bm25_cache()
    return {"document_id": document_id, "collection_name": settings.qdrant_collection_name,
            "total_chunks": indexed, "indexed_chunks": indexed,
            "vector_dimension": 384, "status": "completed"}


@router.post("/search", response_model=list[SearchResult])
def search(request: SearchRequest,
           current_user: AuthUser = Depends(require_user)) -> list[dict]:
    current_user = resolve_direct_user(current_user)
    if request.document_id is not None:
        try:
            uuid.UUID(request.document_id)
        except (ValueError, AttributeError):
            raise HTTPException(status_code=400, detail="Invalid document ID.")
    try:
        vector = validate_vector(request.query_embedding)
    except EmbeddingFileError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if any(not math.isfinite(value) for value in vector):
        raise HTTPException(status_code=422, detail="Query vector values must be finite.")
    try:
        with open_store() as store:
            if current_user.id is None:
                return store.search(vector, request.limit, request.document_id)
            return store.search(vector, request.limit, request.document_id, owner_id=current_user.id)
    except QdrantConfigurationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=500, detail="Qdrant search failed.") from exc
