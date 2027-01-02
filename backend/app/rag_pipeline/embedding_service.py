import json
import threading
import uuid
from pathlib import Path
from typing import Any


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
EMBEDDING_DIMENSION = 384

_model: Any | None = None
_model_lock = threading.Lock()


class EmbeddingError(Exception):
    """Base exception for embedding failures."""


class EmbeddingModelError(EmbeddingError):
    """Raised when the embedding model cannot be loaded or used."""


class ProcessedDocumentError(EmbeddingError):
    """Raised for invalid or missing processed document data."""


def get_embedding_model(model_name: str = MODEL_NAME) -> Any:
    global _model
    if _model is not None:
        return _model

    with _model_lock:
        if _model is None:
            try:
                from sentence_transformers import SentenceTransformer

                _model = SentenceTransformer(model_name, device="cpu")
            except Exception as exc:
                raise EmbeddingModelError(
                    f"Unable to load embedding model '{model_name}'."
                ) from exc
    return _model


def read_processed_document(processed_path: Path) -> dict:
    if not processed_path.is_file():
        raise ProcessedDocumentError("Processed document not found.")
    try:
        payload = json.loads(processed_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        raise ProcessedDocumentError("Processed document data is invalid.") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("chunks"), list):
        raise ProcessedDocumentError("Processed document has no valid chunks array.")
    return payload


def generate_embeddings(
    processed_path: Path,
    output_path: Path,
    model_name: str = MODEL_NAME,
    batch_size: int = 32,
    normalize: bool = True,
    model: Any | None = None,
) -> dict:
    payload = read_processed_document(processed_path)
    chunks = payload["chunks"]
    if not chunks:
        raise ProcessedDocumentError("Processed document contains no chunks.")

    texts: list[str] = []
    for index, chunk in enumerate(chunks):
        if not isinstance(chunk, dict):
            raise ProcessedDocumentError(f"Chunk {index} is invalid.")
        text = chunk.get("chunk_text")
        if not isinstance(text, str) or not text.strip():
            raise ProcessedDocumentError(
                f"Chunk {index} has empty or invalid text."
            )
        texts.append(text)

    encoder = model if model is not None else get_embedding_model(model_name)
    try:
        vectors = encoder.encode(
            texts,
            batch_size=batch_size,
            convert_to_numpy=True,
            normalize_embeddings=normalize,
            show_progress_bar=False,
        )
    except Exception as exc:
        raise EmbeddingModelError("Embedding inference failed.") from exc

    try:
        vector_count = len(vectors)
        dimensions = [len(vector) for vector in vectors]
    except (TypeError, AttributeError) as exc:
        raise EmbeddingModelError("Embedding model returned invalid vectors.") from exc

    if vector_count != len(chunks):
        raise EmbeddingError(
            "Embedding count does not match processed chunk count."
        )
    if any(dimension != EMBEDDING_DIMENSION for dimension in dimensions):
        raise EmbeddingError(
            f"Expected {EMBEDDING_DIMENSION}-dimensional embeddings."
        )

    embedded_chunks: list[dict] = []
    for chunk, vector in zip(chunks, vectors):
        try:
            embedding = [float(value) for value in vector]
        except (TypeError, ValueError) as exc:
            raise EmbeddingError("Embedding vector contains invalid values.") from exc
        embedded_chunks.append(
            {
                "chunk_id": chunk.get("chunk_id"),
                "chunk_index": chunk.get("chunk_index"),
                "page_number": chunk.get("page_number"),
                "chunk_text": chunk["chunk_text"],
                "character_count": chunk.get("character_count"),
                "embedding": embedding,
                "document_id": payload.get("document_id"),
                "original_filename": payload.get("filename"),
            }
        )

    result = {
        "document_id": payload.get("document_id"),
        "filename": payload.get("filename"),
        "model_name": model_name,
        "embedding_dimension": EMBEDDING_DIMENSION,
        "normalization": "L2-normalized" if normalize else "not normalized",
        "chunks": embedded_chunks,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.parent / f".{output_path.stem}.{uuid.uuid4().hex}.tmp"
    try:
        temporary_path.write_text(
            json.dumps(result, ensure_ascii=False),
            encoding="utf-8",
        )
        temporary_path.replace(output_path)
    except OSError as exc:
        temporary_path.unlink(missing_ok=True)
        raise EmbeddingError("Embedding output could not be written.") from exc
    return result
