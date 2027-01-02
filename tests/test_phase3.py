import asyncio
import json
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import AsyncMock, patch
from io import BytesIO
from pathlib import Path

import fitz
from fastapi import HTTPException
from starlette.datastructures import UploadFile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.config import settings
from app.routes.documents import process_document, upload_document
from app.services.auth_service import AuthUser

TEST_USER = AuthUser("11111111-1111-4111-8111-111111111111", "test@example.com", "test-token")
from app.rag_pipeline.text_cleaner import clean_text
from app.rag_pipeline.text_chunker import chunk_text, validate_chunk_configuration


def make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


def make_pdf(pages: list[str]) -> bytes:
    document = fitz.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    path = tempfile.mktemp(suffix=".pdf")
    document.save(path)
    document.close()
    return Path(path).read_bytes()


def make_docx(text: str) -> bytes:
    buffer = BytesIO()
    xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body><w:p><w:r><w:t>{text}</w:t></w:r></w:p><w:sectPr/></w:body></w:document>"
    )
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", xml)
    return buffer.getvalue()


class TextCleaningTests(unittest.TestCase):
    def test_normal_cleaning_and_whitespace(self) -> None:
        cleaned = clean_text("  Heading   text  \n\n\nParagraph text.\n")
        self.assertEqual(cleaned, "Heading text\n\nParagraph text.")

    def test_multiple_paragraphs_unicode_and_code(self) -> None:
        cleaned = clean_text("R\u00e9sum\u00e9\n\n```python\nx  = 1\n```\n\n\u6570\u5b66")
        self.assertIn("R\u00e9sum\u00e9", cleaned)
        self.assertIn("x  = 1", cleaned)
        self.assertIn("\u6570\u5b66", cleaned)
        self.assertIn("\n\n", cleaned)

    def test_empty_text(self) -> None:
        self.assertEqual(clean_text(""), "")
        self.assertEqual(clean_text(" \n\t "), "")


class TextChunkingTests(unittest.TestCase):
    def test_short_text_one_chunk(self) -> None:
        chunks = chunk_text("short text", "doc", "a.pdf", 1, 1000, 150)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["chunk_text"], "short text")
        self.assertEqual(chunks[0]["chunk_index"], 0)

    def test_long_text_overlap_and_no_lost_characters(self) -> None:
        text = "".join(str(i % 10) for i in range(2300))
        chunks = chunk_text(text, "doc", "a.pdf", 2, 1000, 150)
        self.assertGreater(len(chunks), 1)
        for left, right in zip(chunks, chunks[1:]):
            self.assertEqual(
                left["chunk_text"][-150:],
                right["chunk_text"][:150],
            )

        reconstructed = chunks[0]["chunk_text"]
        for chunk in chunks[1:]:
            reconstructed += chunk["chunk_text"][150:]
        self.assertEqual(reconstructed, text)

    def test_empty_pages_and_invalid_configuration(self) -> None:
        self.assertEqual(chunk_text("", "doc", "a.pdf", 1, 100, 10), [])
        with self.assertRaises(ValueError):
            validate_chunk_configuration(0, 0)
        with self.assertRaises(ValueError):
            validate_chunk_configuration(100, 100)
        with self.assertRaises(ValueError):
            validate_chunk_configuration(100, -1)


class ProcessingApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.processed_dir = tempfile.TemporaryDirectory()
        self.original_upload_dir = settings.upload_dir
        self.original_processed_dir = settings.processed_dir
        settings.upload_dir = self.temp_dir.name
        settings.processed_dir = self.processed_dir.name
        self.storage_patch = patch("app.routes.documents.store_document", new_callable=AsyncMock)
        self.storage_patch.start()

    def tearDown(self) -> None:
        settings.upload_dir = self.original_upload_dir
        settings.processed_dir = self.original_processed_dir
        self.storage_patch.stop()
        self.temp_dir.cleanup()
        self.processed_dir.cleanup()

    def upload(self, filename: str, content: bytes):
        return asyncio.run(upload_document(make_upload(filename, content), current_user=TEST_USER))

    def test_process_and_processed_json(self) -> None:
        response = self.upload("pages.pdf", make_pdf(["Page one", "Page two"]))
        document_id = response.document.document_id
        summary = asyncio.run(process_document(document_id, current_user=TEST_USER))
        self.assertEqual(summary["document_id"], document_id)
        self.assertEqual(summary["total_pages"], 2)
        self.assertGreater(summary["total_chunks"], 0)

        output = Path(self.processed_dir.name) / f"{document_id}.json"
        payload = json.loads(output.read_text(encoding="utf-8"))
        self.assertEqual(payload["document_id"], document_id)
        self.assertEqual(payload["filename"], "pages.pdf")
        self.assertEqual({chunk["page_number"] for chunk in payload["chunks"]}, {1, 2})
        self.assertEqual(
            [chunk["chunk_index"] for chunk in payload["chunks"]],
            list(range(len(payload["chunks"]))),
        )

    def test_process_docx_txt_and_markdown(self) -> None:
        documents = (
            ("research.docx", make_docx("Neural networks learn from examples.")),
            ("notes.txt", "Python supports machine learning.".encode("utf-8")),
            ("notes.md", "# Research\n\nEmbeddings map text to vectors.".encode("utf-8")),
        )
        for filename, content in documents:
            with self.subTest(filename=filename):
                uploaded = self.upload(filename, content)
                result = asyncio.run(process_document(uploaded.document.document_id, current_user=TEST_USER))
                self.assertEqual(result["total_chunks"], 1)
                processed = Path(self.processed_dir.name) / f"{uploaded.document.document_id}.json"
                payload = json.loads(processed.read_text(encoding="utf-8"))
                self.assertEqual(payload["filename"], filename)
                self.assertIn("chunk_text", payload["chunks"][0])

    def test_repeated_processing_is_consistent(self) -> None:
        response = self.upload("repeat.pdf", make_pdf(["Repeated text"]))
        document_id = response.document.document_id
        first = asyncio.run(process_document(document_id, current_user=TEST_USER))
        output = Path(self.processed_dir.name) / f"{document_id}.json"
        first_json = output.read_bytes()
        second = asyncio.run(process_document(document_id, current_user=TEST_USER))
        self.assertEqual(first, second)
        self.assertEqual(first_json, output.read_bytes())

    def test_missing_document_and_invalid_id(self) -> None:
        with self.assertRaises(HTTPException) as missing:
            asyncio.run(process_document("12345678-1234-1234-1234-123456789012", current_user=TEST_USER))
        self.assertEqual(missing.exception.status_code, 404)

        with self.assertRaises(HTTPException) as invalid:
            asyncio.run(process_document("../bad", current_user=TEST_USER))
        self.assertEqual(invalid.exception.status_code, 400)

    def test_empty_pages(self) -> None:
        response = self.upload("empty-page.pdf", make_pdf([""]))
        with self.assertRaises(HTTPException) as error:
            asyncio.run(process_document(response.document.document_id, current_user=TEST_USER))
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
