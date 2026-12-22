from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile
import xml.etree.ElementTree as ET

SUPPORTED_DOCUMENT_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}

import fitz


class PdfProcessingError(Exception):
    """Base exception for PDF processing failures."""


class CorruptedPdfError(PdfProcessingError):
    """Raised when a PDF cannot be parsed."""


class PasswordProtectedPdfError(PdfProcessingError):
    """Raised when a PDF requires a password."""


@dataclass
class ExtractedPage:
    page_number: int
    text: str
    character_count: int
    requires_ocr: bool


@dataclass
class ExtractedDocument:
    page_count: int
    total_extracted_character_count: int
    pages: list[ExtractedPage]


def extract_pdf(path: str) -> ExtractedDocument:
    try:
        document = fitz.open(path)
    except (RuntimeError, fitz.FileDataError) as exc:
        raise CorruptedPdfError("The uploaded PDF is corrupted or invalid.") from exc

    try:
        if document.needs_pass or document.is_encrypted:
            raise PasswordProtectedPdfError(
                "Password-protected PDFs are not supported."
            )

        pages: list[ExtractedPage] = []
        for page_index in range(document.page_count):
            page = document.load_page(page_index)
            text = page.get_text("text").strip()
            requires_ocr = not bool(text)
            pages.append(
                ExtractedPage(
                    page_number=page_index + 1,
                    text=text,
                    character_count=len(text),
                    requires_ocr=requires_ocr,
                )
            )

        total_characters = sum(page.character_count for page in pages)
        return ExtractedDocument(
            page_count=document.page_count,
            total_extracted_character_count=total_characters,
            pages=pages,
        )
    except (PasswordProtectedPdfError, PdfProcessingError):
        raise
    except (RuntimeError, ValueError) as exc:
        raise CorruptedPdfError("The uploaded PDF could not be processed.") from exc
    finally:
        document.close()


def extract_document(path: str, extension: str | None = None) -> ExtractedDocument:
    """Extract text from supported research document formats.

    Non-paginated formats are represented as one logical page so the existing
    chunk, embedding, indexing, and citation contracts remain consistent.
    """
    suffix = (extension or Path(path).suffix).lower()
    if suffix == ".pdf":
        return extract_pdf(path)
    if suffix in {".txt", ".md"}:
        try:
            text = Path(path).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CorruptedPdfError("Text documents must use UTF-8 encoding.") from exc
        except OSError as exc:
            raise CorruptedPdfError("The document could not be read.") from exc
        text = text.strip()
        page = ExtractedPage(1, text, len(text), False)
        return ExtractedDocument(1, len(text), [page])
    if suffix == ".docx":
        return _extract_docx(path)
    raise CorruptedPdfError("Unsupported document format.")


def _extract_docx(path: str) -> ExtractedDocument:
    try:
        with ZipFile(path) as archive:
            try:
                entry = archive.getinfo("word/document.xml")
            except KeyError as exc:
                raise CorruptedPdfError("The DOCX file is missing its document content.") from exc
            if entry.file_size > 50 * 1024 * 1024:
                raise CorruptedPdfError("The DOCX document content is too large to process.")
            root = ET.fromstring(archive.read(entry))
    except (BadZipFile, OSError, RuntimeError, ET.ParseError) as exc:
        raise CorruptedPdfError("The DOCX file is corrupted or invalid.") from exc

    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    paragraphs: list[str] = []
    for paragraph in root.iter(f"{ns}p"):
        pieces: list[str] = []
        for element in paragraph.iter():
            if element.tag == f"{ns}t" and element.text:
                pieces.append(element.text)
            elif element.tag == f"{ns}tab":
                pieces.append("\t")
            elif element.tag == f"{ns}br":
                pieces.append("\n")
        paragraphs.append("".join(pieces))
    text = "\n".join(paragraphs).strip()
    page = ExtractedPage(1, text, len(text), False)
    return ExtractedDocument(1, len(text), [page])
