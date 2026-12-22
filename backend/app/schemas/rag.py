from pydantic import BaseModel, Field, field_validator

from ..config import settings


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    top_k: int | None = Field(default=None, ge=1, le=settings.rag_top_k_max)
    document_id: str | None = None

    @field_validator("question")
    @classmethod
    def normalize_question(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("question must not be blank")
        return value


class AskSource(BaseModel):
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    chunk_index: int
    retrieval_score: float


class AskResponse(BaseModel):
    question: str
    answer: str
    sources: list[AskSource]
