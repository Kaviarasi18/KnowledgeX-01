from pydantic import BaseModel


class ExtractedPage(BaseModel):
    page_number: int
    text: str
    character_count: int
    requires_ocr: bool


class DocumentMetadata(BaseModel):
    document_id: str
    original_filename: str
    file_size_bytes: int
    page_count: int
    total_extracted_character_count: int
    processing_status: str


class DocumentUploadResponse(BaseModel):
    document: DocumentMetadata
    storage_path: str
    pages: list[ExtractedPage]
    ocr_supported: bool
    message: str
