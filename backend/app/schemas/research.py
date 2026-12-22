from typing import Literal
import uuid

from pydantic import BaseModel, Field, field_validator


class DocumentResearchRequest(BaseModel):
    document_ids: list[str] = Field(min_length=1, max_length=8)
    focus: str = Field(default="", max_length=2000)
    chunks_per_document: int = Field(default=3, ge=1, le=5)

    @field_validator("document_ids")
    @classmethod
    def validate_document_ids(cls, values: list[str]) -> list[str]:
        normalized: list[str] = []
        for value in values:
            try:
                normalized.append(str(uuid.UUID(value)))
            except (ValueError, AttributeError, TypeError) as exc:
                raise ValueError("Each document ID must be a valid UUID.") from exc
        if len(set(normalized)) != len(normalized):
            raise ValueError("Document IDs must be unique.")
        return normalized


class ComparisonRequest(DocumentResearchRequest):
    document_ids: list[str] = Field(min_length=2, max_length=8)


class ResearchReportRequest(DocumentResearchRequest):
    title: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("title")
    @classmethod
    def normalize_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("Report title must not be blank.")
        return value


class ResearchStatement(BaseModel):
    statement: str = Field(min_length=1, max_length=3000)
    evidence_status: Literal["supported", "insufficient"]
    source_ids: list[str] = Field(default_factory=list, max_length=16)


class DocumentFindings(BaseModel):
    document_id: str
    filename: str
    findings: list[ResearchStatement] = Field(default_factory=list, max_length=12)


class ResearchCitation(BaseModel):
    source_id: str
    document_id: str
    filename: str
    page_number: int
    chunk_id: str
    chunk_index: int
    retrieval_score: float
    excerpt: str = Field(max_length=1500)


class IndexedDocument(BaseModel):
    document_id: str
    filename: str
    indexed_chunk_count: int = Field(ge=1)


class IndexedDocumentList(BaseModel):
    documents: list[IndexedDocument]


class ComparisonContent(BaseModel):
    summary: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    document_findings: list[DocumentFindings] = Field(default_factory=list, max_length=8)
    similarities: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    differences: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    research_gaps: list[ResearchStatement] = Field(default_factory=list, max_length=12)


class ComparisonResponse(ComparisonContent):
    sources: list[ResearchCitation]


class InsightsContent(BaseModel):
    themes: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    key_findings: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    important_concepts: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    similarities: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    differences: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    research_gaps: list[ResearchStatement] = Field(default_factory=list, max_length=12)


class InsightsResponse(InsightsContent):
    sources: list[ResearchCitation]


class ReportContent(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    executive_summary: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    main_findings: list[ResearchStatement] = Field(default_factory=list, max_length=16)
    detailed_analysis: list[ResearchStatement] = Field(default_factory=list, max_length=20)
    cross_document_comparisons: list[ResearchStatement] = Field(default_factory=list, max_length=12)
    limitations: list[ResearchStatement] = Field(default_factory=list, max_length=12)


class ResearchReportResponse(ReportContent):
    sources: list[ResearchCitation]
