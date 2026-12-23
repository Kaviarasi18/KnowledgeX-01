import asyncio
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
BACKEND_DIR = PROJECT_ROOT / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.config import settings
from app.routes.documents import upload_document
from app.services.auth_service import AuthUser

TEST_USER = AuthUser("11111111-1111-4111-8111-111111111111", "test@example.com", "test-token")


def make_upload(filename: str, content: bytes) -> UploadFile:
    return UploadFile(filename=filename, file=BytesIO(content))


def make_pdf() -> bytes:
    document = fitz.open()
    for text in ("First page", "Second page"):
        page = document.new_page()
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


class DocumentApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_upload_dir = settings.upload_dir
        settings.upload_dir = self.temp_dir.name
        self.storage_patch = patch("app.routes.documents.store_document", new_callable=AsyncMock)
        self.storage_patch.start()

    def tearDown(self) -> None:
        settings.upload_dir = self.original_upload_dir
        self.storage_patch.stop()
        self.temp_dir.cleanup()

    def upload(self, filename: str, content: bytes):
        return asyncio.run(upload_document(make_upload(filename, content), current_user=TEST_USER))

    def test_successful_multipage_pdf_upload(self) -> None:
        response = self.upload("research.pdf", make_pdf())
        self.assertEqual(response.document.page_count, 2)
        self.assertEqual(len(response.pages), 2)
        self.assertIn("First page", response.pages[0].text)
        self.assertIn("Second page", response.pages[1].text)
        self.assertEqual(
            response.document.total_extracted_character_count,
            sum(page.character_count for page in response.pages),
        )

    def test_invalid_extension_and_misleading_extension(self) -> None:
        pdf = make_pdf()
        with self.assertRaises(HTTPException) as invalid:
            self.upload("report.exe", pdf)
        self.assertEqual(invalid.exception.status_code, 415)

        with self.assertRaises(HTTPException) as misleading:
            self.upload("report.pdf.txt", b"%PDF-1.4\nnot really")
        self.assertEqual(misleading.exception.status_code, 415)

    def test_accepts_docx_txt_and_markdown(self) -> None:
        files = (
            ("research.docx", make_docx("Neural networks learn from examples.")),
            ("notes.txt", "Python supports research.".encode("utf-8")),
            ("notes.md", "# Notes\n\nMachine learning uses data.".encode("utf-8")),
        )
        for filename, content in files:
            with self.subTest(filename=filename):
                response = self.upload(filename, content)
                self.assertEqual(response.document.original_filename, filename)
                self.assertTrue(response.pages[0].text.strip())
                self.assertFalse(response.pages[0].requires_ocr)

    def test_rejects_invalid_docx_archive(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self.upload("broken.docx", b"not a zip file")
        self.assertEqual(error.exception.status_code, 422)

    def test_corrupted_pdf(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self.upload("corrupt.pdf", b"%PDF-1.4\nbroken")
        self.assertEqual(error.exception.status_code, 422)

    def test_empty_pdf(self) -> None:
        empty_pdf = (
            b"%PDF-1.4\n"
            b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
            b"2 0 obj\n<< /Type /Pages /Kids [] /Count 0 >>\nendobj\n"
            b"trailer\n<< /Root 1 0 R >>\n%%EOF\n"
        )
        response = self.upload("empty.pdf", empty_pdf)
        self.assertEqual(response.document.page_count, 0)

    def test_scanned_pdf_page_requires_ocr(self) -> None:
        document = fitz.open()
        document.new_page()
        path = tempfile.mktemp(suffix=".pdf")
        document.save(path)
        document.close()
        response = self.upload("scanned.pdf", Path(path).read_bytes())
        self.assertTrue(response.pages[0].requires_ocr)
        self.assertFalse(response.ocr_supported)

    def test_oversized_upload(self) -> None:
        with self.assertRaises(HTTPException) as error:
            self.upload("large.pdf", b"%PDF-" + b"x" * (20 * 1024 * 1024))
        self.assertEqual(error.exception.status_code, 413)

    def test_duplicate_filenames_get_unique_documents(self) -> None:
        pdf = make_pdf()
        first = self.upload("same.pdf", pdf)
        second = self.upload("same.pdf", pdf)
        self.assertNotEqual(first.document.document_id, second.document.document_id)
        self.assertEqual(len(list(Path(self.temp_dir.name).glob("*.pdf"))), 2)

    def test_password_protected_pdf(self) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((72, 72), "Secret")
        path = tempfile.mktemp(suffix=".pdf")
        document.save(
            path,
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw="owner",
            user_pw="user",
        )
        document.close()
        with self.assertRaises(HTTPException) as error:
            self.upload("protected.pdf", Path(path).read_bytes())
        self.assertEqual(error.exception.status_code, 422)


if __name__ == "__main__":
    unittest.main()
