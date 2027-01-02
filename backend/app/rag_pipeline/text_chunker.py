import hashlib


def validate_chunk_configuration(chunk_size: int, overlap: int) -> None:
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    if overlap < 0:
        raise ValueError("chunk_overlap cannot be negative")
    if overlap >= chunk_size:
        raise ValueError("chunk_overlap must be smaller than chunk_size")


def chunk_text(
    text: str,
    document_id: str,
    filename: str,
    page_number: int,
    chunk_size: int,
    overlap: int,
    starting_index: int = 0,
) -> list[dict]:
    validate_chunk_configuration(chunk_size, overlap)
    if not text:
        return []

    chunks: list[dict] = []
    start = 0
    page_chunk_index = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk_text_value = text[start:end]
        if chunk_text_value:
            chunk_index = starting_index + page_chunk_index
            deterministic_source = (
                f"{document_id}:{filename}:{page_number}:{chunk_index}"
            )
            chunk_id = hashlib.sha256(deterministic_source.encode("utf-8")).hexdigest()
            chunks.append(
                {
                    "document_id": document_id,
                    "original_filename": filename,
                    "chunk_id": chunk_id,
                    "chunk_index": chunk_index,
                    "page_number": page_number,
                    "chunk_text": chunk_text_value,
                    "character_count": len(chunk_text_value),
                }
            )
            page_chunk_index += 1
        if end == len(text):
            break
        start = end - overlap
    return chunks
