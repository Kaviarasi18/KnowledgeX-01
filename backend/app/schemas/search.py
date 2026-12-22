from pydantic import BaseModel, Field


class SearchRequest(BaseModel):
    query_embedding: list[float]
    limit: int = Field(default=5, ge=1, le=50)
    document_id: str | None = None


class SearchResult(BaseModel):
    score: float
    document_id: str
    filename: str
    chunk_id: str
    chunk_index: int
    page_number: int
    chunk_text: str
    character_count: int
    model_name: str
