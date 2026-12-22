"""Persistent Qdrant indexing and search for existing Phase 4 embeddings."""

import json
import math
import uuid
from pathlib import Path
from typing import Any

from qdrant_client import QdrantClient, models

from ..config import settings

VECTOR_DIMENSION = 384
COLLECTION_NAME = "knowledgex_chunks"
REQUIRED_METADATA = (
    "document_id", "filename", "chunk_id", "chunk_index", "page_number",
    "chunk_text", "character_count", "model_name",
)


class EmbeddingFileError(ValueError):
    """Embedding JSON is missing or does not match the expected format."""


class QdrantConfigurationError(RuntimeError):
    """The existing collection is incompatible with KnowledgeX."""


def stable_point_id(document_id: str, chunk_id: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, f"knowledgex:{document_id}:{chunk_id}"))


def validate_vector(vector: Any) -> list[float]:
    if not isinstance(vector, list) or len(vector) != VECTOR_DIMENSION:
        raise EmbeddingFileError(f"Each embedding must contain exactly {VECTOR_DIMENSION} values.")
    values: list[float] = []
    for value in vector:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise EmbeddingFileError("Embedding vectors must contain only numbers.")
        number = float(value)
        if not math.isfinite(number):
            raise EmbeddingFileError("Embedding vectors must contain finite numbers.")
        values.append(number)
    return values


def read_embedding_file(path: Path, expected_document_id: str) -> tuple[str, str, list[dict]]:
    if not path.is_file():
        raise FileNotFoundError("Embeddings not found. Run the document embedding endpoint first.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise EmbeddingFileError("Embedding JSON is malformed or unreadable.") from exc
    if not isinstance(payload, dict) or payload.get("document_id") != expected_document_id:
        raise EmbeddingFileError("Embedding file document_id does not match the requested document.")
    filename, model_name, chunks = payload.get("filename"), payload.get("model_name"), payload.get("chunks")
    if not isinstance(filename, str) or not filename.strip() or not isinstance(model_name, str) or not model_name.strip():
        raise EmbeddingFileError("Embedding file is missing filename or model_name.")
    if not isinstance(chunks, list) or not chunks:
        raise EmbeddingFileError("Embedding file has no chunks to index.")
    seen: set[str] = set()
    normalized = []
    for index, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            raise EmbeddingFileError(f"Chunk {index} is malformed.")
        record = {"document_id": expected_document_id, "filename": filename,
                  "chunk_id": chunk.get("chunk_id"), "chunk_index": chunk.get("chunk_index"),
                  "page_number": chunk.get("page_number"), "chunk_text": chunk.get("chunk_text"),
                  "character_count": chunk.get("character_count"), "model_name": model_name}
        if any(record[key] is None for key in REQUIRED_METADATA):
            raise EmbeddingFileError(f"Chunk {index} is missing required metadata.")
        if not isinstance(record["chunk_id"], str) or not record["chunk_id"] or record["chunk_id"] in seen:
            raise EmbeddingFileError(f"Chunk {index} has an invalid or duplicate chunk_id.")
        seen.add(record["chunk_id"])
        if not isinstance(record["chunk_text"], str) or not record["chunk_text"].strip():
            raise EmbeddingFileError(f"Chunk {index} has invalid chunk_text.")
        for key in ("chunk_index", "page_number", "character_count"):
            if isinstance(record[key], bool) or not isinstance(record[key], int):
                raise EmbeddingFileError(f"Chunk {index} has invalid {key}.")
        record["embedding"] = validate_vector(chunk.get("embedding"))
        normalized.append(record)
    return filename, model_name, normalized


class QdrantVectorStore:
    def __init__(self, storage_path: str | Path, collection_name: str = COLLECTION_NAME,
                 client: QdrantClient | None = None):
        self.storage_path = str(storage_path)
        self.collection_name = collection_name
        self._owns_client = client is None
        self.client = client or QdrantClient(path=self.storage_path)

    def ensure_collection(self) -> None:
        if not self.client.collection_exists(self.collection_name):
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=models.VectorParams(size=VECTOR_DIMENSION, distance=models.Distance.COSINE),
            )
        info = self.client.get_collection(self.collection_name)
        config = info.config.params.vectors
        if not isinstance(config, models.VectorParams) or config.size != VECTOR_DIMENSION or config.distance != models.Distance.COSINE:
            raise QdrantConfigurationError(
                f"Collection '{self.collection_name}' must use one {VECTOR_DIMENSION}-dimensional COSINE vector; existing data was preserved."
            )

    def index_file(self, path: Path, document_id: str, owner_id: str | None = None) -> int:
        _, _, chunks = read_embedding_file(path, document_id)
        self.ensure_collection()
        points = []
        for chunk in chunks:
            if owner_id is not None:
                chunk["owner_id"] = owner_id
            points.append(models.PointStruct(
                id=stable_point_id(document_id, chunk["chunk_id"]),
                vector=chunk.pop("embedding"), payload=chunk,
            ))
        self.client.upsert(collection_name=self.collection_name, points=points, wait=True)
        return len(points)

    def count(self) -> int:
        self.ensure_collection()
        return self.client.count(self.collection_name, exact=True).count

    def count_document(self, document_id: str, owner_id: str | None = None) -> int:
        self.ensure_collection()
        conditions = [models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id))]
        if owner_id is not None:
            conditions.append(models.FieldCondition(key="owner_id", match=models.MatchValue(value=owner_id)))
        result = self.client.count(self.collection_name, count_filter=models.Filter(
            must=conditions), exact=True)
        return result.count

    def list_documents(self, batch_size: int = 512, owner_id: str | None = None) -> list[dict[str, Any]]:
        """Return indexed document metadata without loading chunk text or vectors."""
        if isinstance(batch_size, bool) or not isinstance(batch_size, int) or not 1 <= batch_size <= 4096:
            raise ValueError("batch_size must be an integer between 1 and 4096.")
        self.ensure_collection()
        summaries: dict[str, dict[str, Any]] = {}
        offset = None
        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection_name,
                limit=batch_size,
                offset=offset,
                scroll_filter=None if owner_id is None else models.Filter(must=[
                    models.FieldCondition(key="owner_id", match=models.MatchValue(value=owner_id))
                ]),
                with_payload=(
                    ["document_id", "filename"]
                    if owner_id is None
                    else ["document_id", "filename", "owner_id"]
                ),
                with_vectors=False,
            )
            for point in points:
                payload = point.payload or {}
                document_id = payload.get("document_id")
                filename = payload.get("filename")
                if not isinstance(document_id, str) or not isinstance(filename, str):
                    continue
                try:
                    document_id = str(uuid.UUID(document_id))
                except ValueError:
                    continue
                summary = summaries.setdefault(document_id, {
                    "document_id": document_id,
                    "filename": filename,
                    "indexed_chunk_count": 0,
                })
                summary["indexed_chunk_count"] += 1
            if offset is None:
                break
        return sorted(summaries.values(), key=lambda item: (item["filename"].casefold(), item["document_id"]))

    def scroll_chunks(self, document_id: str | None = None, batch_size: int = 512,
                      owner_id: str | None = None) -> list[dict]:
        """Read payload chunks in bounded pages for a local lexical index build."""
        self.ensure_collection()
        conditions = []
        if document_id is not None:
            conditions.append(models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)))
        if owner_id is not None:
            conditions.append(models.FieldCondition(key="owner_id", match=models.MatchValue(value=owner_id)))
        query_filter = models.Filter(must=conditions) if conditions else None
        output: list[dict] = []
        offset = None
        while True:
            points, offset = self.client.scroll(
                collection_name=self.collection_name,
                scroll_filter=query_filter,
                limit=batch_size,
                offset=offset,
                with_payload=True,
                with_vectors=False,
            )
            output.extend({"point_id": point.id, **(point.payload or {})} for point in points)
            if offset is None:
                return output

    def search(self, vector: list[float], limit: int = 5, document_id: str | None = None,
               owner_id: str | None = None) -> list[dict]:
        vector = validate_vector(vector)
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 50:
            raise ValueError("limit must be an integer between 1 and 50.")
        self.ensure_collection()
        conditions = []
        if document_id is not None:
            conditions.append(models.FieldCondition(key="document_id", match=models.MatchValue(value=document_id)))
        if owner_id is not None:
            conditions.append(models.FieldCondition(key="owner_id", match=models.MatchValue(value=owner_id)))
        query_filter = models.Filter(must=conditions) if conditions else None
        hits = self.client.query_points(collection_name=self.collection_name, query=vector,
                                        query_filter=query_filter, limit=limit, with_payload=True).points
        return [{"score": hit.score, **(hit.payload or {})} for hit in hits]

    def close(self) -> None:
        if self._owns_client:
            self.client.close()

    def __enter__(self) -> "QdrantVectorStore":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()


def open_store() -> QdrantVectorStore:
    return QdrantVectorStore(settings.qdrant_storage_path, settings.qdrant_collection_name)
