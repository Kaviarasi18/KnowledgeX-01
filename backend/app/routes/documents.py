import os
import json
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from ..config import settings
from ..schemas.document import (
    DocumentMetadata,
    DocumentUploadResponse,
    ExtractedPage,
)
from ..schemas.research import IndexedDocumentList
from ..rag_pipeline.qdrant_service import QdrantConfigurationError, open_store
from ..rag_pipeline.pdf_extractor import (
    CorruptedPdfError,
    PasswordProtectedPdfError,
    SUPPORTED_DOCUMENT_EXTENSIONS,
    extract_document,
)
from ..services.auth_service import AuthUser, require_user, resolve_direct_user
from ..services.supabase_storage import document_object_path, fetch_document, store_document
from ..rag_pipeline.text_cleaner import clean_text
from ..rag_pipeline.text_chunker import chunk_text, validate_chunk_configuration


router = APIRouter(tags=["documents"])


@router.get("/indexed", response_model=IndexedDocumentList)
def list_indexed_documents(current_user: AuthUser = Depends(require_user)) -> IndexedDocumentList:
    current_user = resolve_direct_user(current_user)
    try:
        with open_store() as store:
            documents = (
                store.list_documents()
                if current_user.id is None
                else store.list_documents(owner_id=current_user.id)
            )
    except QdrantConfigurationError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except (OSError, RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="Indexed document listing is unavailable.") from exc
    return IndexedDocumentList(documents=documents)


def sanitize_filename(filename: str) -> str:
    basename = Path(filename or "").name.replace("\\", "_").replace("/", "_")
    basename = re.sub(r"[^\w.\- ()]", "_", basename, flags=re.UNICODE)
    basename = basename.strip(" .")
    return basename or "document.pdf"


def unique_upload_path(upload_dir: Path, extension: str = ".pdf") -> tuple[str, Path]:
    for _ in range(100):
        document_id = str(uuid.uuid4())
        destination = upload_dir / f"{document_id}{extension}"
        if not destination.exists():
            return document_id, destination
    raise RuntimeError("Unable to allocate a unique document identifier.")


def write_upload_metadata(upload_dir: Path, document_id: str, filename: str,
                          user_id: str, storage_path: str) -> None:
    metadata_path = upload_dir / f"{document_id}.json"
    metadata_path.write_text(
        json.dumps(
            {"document_id": document_id, "original_filename": filename,
             "owner_id": user_id, "storage_path": storage_path},
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def read_upload_filename(upload_dir: Path, document_id: str) -> str:
    metadata_path = upload_dir / f"{document_id}.json"
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        filename = metadata.get("original_filename")
        if isinstance(filename, str) and filename:
            return filename
    return f"{document_id}.pdf"


def ensure_document_owner(upload_dir: Path, document_id: str, user_id: str | None) -> dict:
    if user_id is None:
        metadata_path = upload_dir / f"{document_id}.json"
        if metadata_path.is_file():
            try:
                return json.loads(metadata_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return {}
        return {}
    metadata_path = upload_dir / f"{document_id}.json"
    if not metadata_path.is_file():
        raise HTTPException(status_code=404, detail="Uploaded document not found.")
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise HTTPException(status_code=404, detail="Uploaded document not found.") from exc
    if metadata.get("owner_id") != user_id:
        raise HTTPException(status_code=404, detail="Uploaded document not found.")
    return metadata


@router.post("/upload", response_model=DocumentUploadResponse)
async def upload_document(file: UploadFile = File(...),
                          current_user: AuthUser = Depends(require_user)) -> DocumentUploadResponse:
    current_user = resolve_direct_user(current_user)
    filename = sanitize_filename(file.filename or "")
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_DOCUMENT_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Supported formats are PDF, DOCX, TXT, and Markdown.",
        )

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)

    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temporary:
            temporary_path = temporary.name
            size = 0
            signature = b""
            while chunk := await file.read(1024 * 1024):
                size += len(chunk)
                if size > settings.max_upload_size_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"Document exceeds the maximum upload size of {settings.max_upload_size_bytes} bytes.",
                    )
                if len(signature) < 8:
                    signature += chunk[: 8 - len(signature)]
                temporary.write(chunk)

        if extension == ".pdf" and not signature.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The file is not a valid PDF.",
            )
        if extension in {".txt", ".md"} and signature.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="The file content does not match its text document extension.",
            )

        try:
            extracted = extract_document(temporary_path, extension)
        except CorruptedPdfError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
        document_id, destination = unique_upload_path(upload_dir, extension)
        storage_path = document_object_path(current_user.id, document_id, filename)
        try:
            shutil.copyfile(temporary_path, destination)
        except OSError as exc:
            if destination.exists():
                destination.unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="The document could not be stored.",
            ) from exc
        try:
            write_upload_metadata(upload_dir, document_id, filename, current_user.id, storage_path)
        except (OSError, RuntimeError) as exc:
            destination.unlink(missing_ok=True)
            (upload_dir / f"{document_id}.json").unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="The document metadata could not be stored.",
            ) from exc

        mime_types = {
            ".pdf": "application/pdf",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".txt": "text/plain",
            ".md": "text/markdown",
        }
        try:
            await store_document(current_user, storage_path,
                                 Path(temporary_path).read_bytes(), mime_types[extension])
        except Exception:
            destination.unlink(missing_ok=True)
            (upload_dir / f"{document_id}.json").unlink(missing_ok=True)
            raise

        file_size = destination.stat().st_size
        has_pages_requiring_ocr = any(page.requires_ocr for page in extracted.pages)
        processing_status = (
            "completed_with_ocr_required"
            if has_pages_requiring_ocr
            else "completed"
        )
        message = (
            "OCR is not supported yet; pages marked requires_ocr need OCR."
            if has_pages_requiring_ocr
            else "Document text extracted successfully."
        )

        return DocumentUploadResponse(
            document=DocumentMetadata(
                document_id=document_id,
                original_filename=filename,
                file_size_bytes=file_size,
                page_count=extracted.page_count,
                total_extracted_character_count=(
                    extracted.total_extracted_character_count
                ),
                processing_status=processing_status,
            ),
            storage_path=storage_path,
            pages=[
                ExtractedPage(
                    page_number=page.page_number,
                    text=page.text,
                    character_count=page.character_count,
                    requires_ocr=page.requires_ocr,
                )
                for page in extracted.pages
            ],
            ocr_supported=False,
            message=message,
        )
    except (CorruptedPdfError, PasswordProtectedPdfError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except HTTPException:
        raise
    except (OSError, RuntimeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="The document could not be processed.",
        ) from exc
    finally:
        await file.close()
        if temporary_path:
            try:
                os.unlink(temporary_path)
            except FileNotFoundError:
                pass


@router.post("/{document_id}/process")
async def process_document(document_id: str, storage_path: str | None = None,
                           current_user: AuthUser = Depends(require_user)) -> dict:
    current_user = resolve_direct_user(current_user)
    try:
        uuid.UUID(document_id)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid document ID.",
        )

    try:
        validate_chunk_configuration(settings.chunk_size, settings.chunk_overlap)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    upload_dir = Path(settings.upload_dir)
    metadata_path = upload_dir / f"{document_id}.json"
    if metadata_path.exists():
        metadata = ensure_document_owner(upload_dir, document_id, current_user.id)
    elif storage_path and storage_path.startswith(f"{current_user.id}/{document_id}/"):
        filename = Path(storage_path).name
        if not filename:
            raise HTTPException(status_code=404, detail="Uploaded document not found.")
        content = await fetch_document(current_user, storage_path)
        upload_dir.mkdir(parents=True, exist_ok=True)
        try:
            (upload_dir / f"{document_id}{Path(filename).suffix.lower()}").write_bytes(content)
            write_upload_metadata(upload_dir, document_id, filename, current_user.id, storage_path)
        except OSError as exc:
            raise HTTPException(status_code=503, detail="Stored document could not be restored to the API workspace.") from exc
        metadata = {"original_filename": filename, "owner_id": current_user.id, "storage_path": storage_path}
    else:
        raise HTTPException(status_code=404, detail="Uploaded document not found.")
    filename = metadata.get("original_filename") or read_upload_filename(upload_dir, document_id)
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_DOCUMENT_EXTENSIONS:
        extension = ".pdf"
    document_path = upload_dir / f"{document_id}{extension}"
    if not document_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Uploaded document not found.",
        )

    try:
        extracted = extract_document(str(document_path), extension)
    except CorruptedPdfError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except PasswordProtectedPdfError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    all_cleaned_pages = [
        (page.page_number, clean_text(page.text))
        for page in extracted.pages
    ]
    non_empty_pages = [
        (page_number, text)
        for page_number, text in all_cleaned_pages
        if text
    ]
    if not non_empty_pages:
        raise HTTPException(
status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No extractable text found. OCR is not supported yet.",
        )

    chunks: list[dict] = []
    for page_number, text in non_empty_pages:
        chunks.extend(
            chunk_text(
                text=text,
                document_id=document_id,
                filename=filename,
                page_number=page_number,
                chunk_size=settings.chunk_size,
                overlap=settings.chunk_overlap,
                starting_index=len(chunks),
            )
        )

    processed_dir = Path(settings.processed_dir)
    processed_dir.mkdir(parents=True, exist_ok=True)
    output_path = processed_dir / f"{document_id}.json"
    temporary_output = processed_dir / f".{document_id}.{uuid.uuid4().hex}.tmp"
    payload = {
        "document_id": document_id,
        "filename": filename,
        "total_pages": extracted.page_count,
        "total_chunks": len(chunks),
        "processing_status": (
            "completed_with_empty_pages"
            if len(non_empty_pages) < extracted.page_count
            else "completed"
        ),
        "chunks": chunks,
    }
    try:
        temporary_output.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_output.replace(output_path)
    except OSError as exc:
        temporary_output.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Processed output could not be written.",
        ) from exc

    return {
        "document_id": document_id,
        "filename": filename,
        "total_pages": extracted.page_count,
        "total_chunks": len(chunks),
        "processing_status": payload["processing_status"],
        "processed_output": f"data/processed/{document_id}.json",
    }
