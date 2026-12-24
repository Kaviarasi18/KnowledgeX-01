from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-based application settings."""

    app_name: str = "KnowledgeX API"
    app_description: str = "Intelligent Multi-Document Research Assistant"
    app_version: str = "0.1.0"
    environment: str = "development"
    max_upload_size_bytes: int = 20 * 1024 * 1024
    upload_dir: str = str(
        Path(__file__).resolve().parents[2] / "data" / "uploads"
    )
    processed_dir: str = str(
        Path(__file__).resolve().parents[2] / "data" / "processed"
    )
    embeddings_dir: str = str(
        Path(__file__).resolve().parents[2] / "data" / "embeddings"
    )
    qdrant_storage_path: str = str(
        Path(__file__).resolve().parents[2] / "data" / "qdrant_storage"
    )
    qdrant_collection_name: str = "knowledgex_chunks"
    cors_allowed_origins: str = ""
    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-4-hydrogen"
    gemini_timeout_seconds: float = 120.0
    gemini_max_output_tokens: int = 1024
    rag_top_k_default: int = 5
    rag_top_k_max: int = 10
    rag_max_context_chars: int = 12000
    hybrid_search_enabled: bool = True
    bm25_candidate_count: int = 20
    semantic_candidate_count: int = 20
    rrf_k: int = 60
    reranking_enabled: bool = True
    cross_encoder_model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_candidate_limit: int = 20
    bm25_cache_ttl_seconds: int = 300
    embedding_model_name: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_dimension: int = 384
    embedding_batch_size: int = 32
    embedding_normalize: bool = True
    chunk_size: int = 1000
    chunk_overlap: int = 150

    @model_validator(mode="after")
    def validate_chunk_configuration(self) -> "Settings":
        if self.chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if self.chunk_overlap < 0:
            raise ValueError("chunk_overlap cannot be negative")
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("chunk_overlap must be smaller than chunk_size")
        if self.gemini_timeout_seconds <= 0:
            raise ValueError("gemini_timeout_seconds must be positive")
        if self.gemini_max_output_tokens <= 0:
            raise ValueError("gemini_max_output_tokens must be positive")
        if self.rag_top_k_default <= 0 or self.rag_top_k_max < self.rag_top_k_default:
            raise ValueError("RAG top_k settings must be positive and max must be >= default")
        if self.rag_max_context_chars <= 0:
            raise ValueError("rag_max_context_chars must be positive")
        if min(self.bm25_candidate_count, self.semantic_candidate_count, self.rrf_k,
               self.rerank_candidate_limit, self.bm25_cache_ttl_seconds) <= 0:
            raise ValueError("Advanced retrieval counts, RRF parameter and cache TTL must be positive")
        if max(self.bm25_candidate_count, self.semantic_candidate_count, self.rerank_candidate_limit) > 50:
            raise ValueError("Advanced retrieval candidate counts must not exceed 50")
        if not self.cross_encoder_model_name.strip():
            raise ValueError("cross_encoder_model_name must not be blank")
        return self

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


settings = Settings()


def parse_cors_origins(value: str) -> list[str]:
    """Parse a comma-separated list of exact browser origins."""
    return list(dict.fromkeys(origin.strip().rstrip("/") for origin in value.split(",") if origin.strip()))
