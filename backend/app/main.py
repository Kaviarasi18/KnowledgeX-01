from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import parse_cors_origins, settings
from .routes.documents import router as documents_router
from .routes.embeddings import router as embeddings_router
from .routes.vector_search import router as vector_search_router
from .routes.rag import router as rag_router
from .routes.research import router as research_router


app = FastAPI(
    title=settings.app_name,
    description=settings.app_description,
    version=settings.app_version,
)

cors_origins = parse_cors_origins(settings.cors_allowed_origins)
if cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
    )

app.include_router(documents_router, prefix="/api/v1/documents")
app.include_router(embeddings_router, prefix="/api/v1/documents")
app.include_router(vector_search_router, prefix="/api/v1")
app.include_router(rag_router, prefix="/api/v1")
app.include_router(research_router, prefix="/api/v1")


@app.get("/")
async def root() -> dict[str, Any]:
    """Return a welcome message and application status."""
    return {
        "message": "Welcome to KnowledgeX",
        "status": "running",
        "version": settings.app_version,
    }


@app.get("/health")
async def health() -> dict[str, str]:
    """Return application health status."""
    return {"status": "healthy"}
