import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from pydantic import ValidationError
from app.main import app
from app.services.auth_service import AuthUser, require_user
from app.schemas.research import (
    ComparisonContent,
    ComparisonRequest,
    DocumentFindings,
    DocumentResearchRequest,
    IndexedDocument,
    InsightsContent,
    ResearchCitation,
    ResearchReportRequest,
    ResearchStatement,
)
from app.services import research_service
from app.rag_pipeline.qdrant_service import QdrantVectorStore
from app.services.gemini_provider import GeminiTimeoutError


DOC_A = "11111111-1111-4111-8111-111111111111"
DOC_B = "22222222-2222-4222-8222-222222222222"


def citation(source_id: str, document_id: str, filename: str, page: int) -> ResearchCitation:
    return ResearchCitation(
        source_id=source_id,
        document_id=document_id,
        filename=filename,
        page_number=page,
        chunk_id=f"chunk-{source_id}",
        chunk_index=page - 1,
        retrieval_score=0.8,
        excerpt=f"Evidence from {filename}, page {page}.",
    )


class ResearchSchemaTests(unittest.TestCase):
    def test_document_selection_requires_unique_valid_ids_and_bounds(self) -> None:
        with self.assertRaises(ValidationError):
            ComparisonRequest(document_ids=[DOC_A])
        with self.assertRaises(ValidationError):
            DocumentResearchRequest(document_ids=[DOC_A, DOC_A])
        with self.assertRaises(ValidationError):
            DocumentResearchRequest(document_ids=["not-a-uuid"])
        with self.assertRaises(ValidationError):
            DocumentResearchRequest(document_ids=[str(uuid.uuid4()) for _ in range(9)])
        with self.assertRaises(ValidationError):
            ResearchReportRequest(document_ids=[DOC_A], title="   ")


class IndexedDocumentListingTests(unittest.TestCase):
    def test_lists_unique_documents_and_counts_chunks_without_vectors(self) -> None:
        client = MagicMock()
        client.scroll.return_value = (
            [
                SimpleNamespace(payload={"document_id": DOC_A, "filename": "a.pdf"}),
                SimpleNamespace(payload={"document_id": DOC_A, "filename": "a.pdf"}),
                SimpleNamespace(payload={"document_id": DOC_B, "filename": "b.pdf"}),
            ],
            None,
        )
        store = QdrantVectorStore("unused", client=client)
        with patch.object(store, "ensure_collection"):
            result = store.list_documents()
        self.assertEqual(result, [
            {"document_id": DOC_A, "filename": "a.pdf", "indexed_chunk_count": 2},
            {"document_id": DOC_B, "filename": "b.pdf", "indexed_chunk_count": 1},
        ])
        self.assertEqual(client.scroll.call_args.kwargs["with_payload"], ["document_id", "filename"])
        self.assertFalse(client.scroll.call_args.kwargs["with_vectors"])


class ResearchServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.documents = [
            IndexedDocument(document_id=DOC_A, filename="a.pdf", indexed_chunk_count=2),
            IndexedDocument(document_id=DOC_B, filename="b.pdf", indexed_chunk_count=1),
        ]
        self.sources = [citation("S1", DOC_A, "a.pdf", 1), citation("S2", DOC_B, "b.pdf", 3)]
        self.inputs = {"selected": self.documents, "retrieved": {}, "context": "[S1] A\n\n[S2] B", "sources": self.sources}

    def test_retrieval_filters_each_hybrid_search_to_selected_documents(self) -> None:
        results = [
            {"document_id": DOC_A, "chunk_text": "A evidence", "page_number": 1, "chunk_index": 0, "chunk_id": "a1", "score": 0.7},
            {"document_id": DOC_B, "chunk_text": "B evidence", "page_number": 3, "chunk_index": 2, "chunk_id": "b1", "score": 0.8},
        ]
        with patch.object(research_service, "embed_question", return_value=[0.1] * 384), \
             patch.object(research_service.settings, "hybrid_search_enabled", True), \
             patch.object(research_service.settings, "reranking_enabled", False), \
             patch.object(research_service, "hybrid_search", side_effect=[[results[0]], [results[1]]]) as retrieve:
            result = research_service._retrieve_by_document("focus", self.documents, 2)
        self.assertEqual(retrieve.call_count, 2)
        self.assertEqual([call.kwargs["document_id"] for call in retrieve.call_args_list], [DOC_A, DOC_B])
        self.assertEqual(result[DOC_A][0]["chunk_id"], "a1")
        self.assertEqual(result[DOC_B][0]["chunk_id"], "b1")

    def test_comparison_preserves_valid_citations_and_rejects_untraceable_claims(self) -> None:
        draft = ComparisonContent(
            summary=[ResearchStatement(statement="Both documents discuss learning.", evidence_status="supported", source_ids=["S1", "S2"])],
            document_findings=[
                DocumentFindings(document_id=DOC_A, filename="invented.pdf", findings=[ResearchStatement(statement="A says this.", evidence_status="supported", source_ids=["S1", "not-real"])]),
                DocumentFindings(document_id=DOC_B, filename="wrong.pdf", findings=[ResearchStatement(statement="B says this.", evidence_status="supported", source_ids=["S2"])]),
            ],
            similarities=[ResearchStatement(statement="Both describe training.", evidence_status="supported", source_ids=["S1", "S2"])],
            differences=[ResearchStatement(statement="Unsupported comparison.", evidence_status="supported", source_ids=["S1"])],
        )
        request = ComparisonRequest(document_ids=[DOC_A, DOC_B], focus="learning")
        with patch.object(research_service, "_research_inputs", return_value=(self.documents, {}, "ctx", self.sources)), \
             patch.object(research_service, "_generate", return_value=draft):
            result = research_service.compare_documents(request)
        self.assertEqual([item["filename"] for item in result["sources"]], ["a.pdf", "b.pdf"])
        self.assertEqual(result["document_findings"][0]["filename"], "a.pdf")
        self.assertEqual(result["document_findings"][0]["findings"][0]["source_ids"], ["S1"])
        self.assertEqual(result["similarities"][0]["source_ids"], ["S1", "S2"])
        self.assertEqual(result["differences"][0]["evidence_status"], "insufficient")

    def test_insights_empty_retrieval_does_not_call_gemini(self) -> None:
        request = DocumentResearchRequest(document_ids=[DOC_A])
        with patch.object(research_service, "_research_inputs", return_value=([self.documents[0]], {}, "", [])), \
             patch.object(research_service, "_generate") as generate:
            result = research_service.generate_insights(request)
        generate.assert_not_called()
        self.assertEqual(result["sources"], [])
        self.assertEqual(result["research_gaps"][0]["evidence_status"], "insufficient")

    def test_insights_preserve_supported_citations_and_label_cross_document_limits(self) -> None:
        draft = InsightsContent(
            themes=[ResearchStatement(statement="A theme in document A.", evidence_status="supported", source_ids=["S1", "fake"])],
            key_findings=[], important_concepts=[],
            similarities=[ResearchStatement(statement="Unsupported similarity.", evidence_status="supported", source_ids=["S1"])],
            differences=[], research_gaps=[],
        )
        request = DocumentResearchRequest(document_ids=[DOC_A, DOC_B])
        with patch.object(research_service, "_research_inputs", return_value=(self.documents, {}, "ctx", self.sources)), \
             patch.object(research_service, "_generate", return_value=draft):
            result = research_service.generate_insights(request)
        self.assertEqual(result["themes"][0]["source_ids"], ["S1"])
        self.assertEqual(result["similarities"][0]["evidence_status"], "insufficient")
        self.assertEqual(result["sources"][1]["filename"], "b.pdf")

    def test_report_generation_uses_requested_title_and_valid_sources(self) -> None:
        from app.schemas.research import ReportContent

        draft = ReportContent(
            title="Model title",
            executive_summary=[ResearchStatement(statement="A supported finding.", evidence_status="supported", source_ids=["S1"])],
            main_findings=[ResearchStatement(statement="A finding.", evidence_status="supported", source_ids=["unknown"])],
            detailed_analysis=[],
            cross_document_comparisons=[ResearchStatement(statement="Uncited comparison.", evidence_status="supported", source_ids=["S1"])],
            limitations=[],
        )
        request = ResearchReportRequest(document_ids=[DOC_A, DOC_B], title="Requested title")
        with patch.object(research_service, "_research_inputs", return_value=(self.documents, {}, "ctx", self.sources)), \
             patch.object(research_service, "_generate", return_value=draft):
            result = research_service.generate_report(request)
        self.assertEqual(result["title"], "Requested title")
        self.assertEqual(result["executive_summary"][0]["source_ids"], ["S1"])
        self.assertEqual(result["main_findings"], [])
        self.assertEqual(result["cross_document_comparisons"][0]["evidence_status"], "insufficient")

    def test_document_selection_rejects_missing_and_unindexed_documents(self) -> None:
        request = DocumentResearchRequest(document_ids=[DOC_A])
        with tempfile.TemporaryDirectory(prefix="knowledgex-research-test-") as temporary:
            Path(temporary, f"{DOC_A}.pdf").write_bytes(b"test placeholder")
            with patch.object(research_service, "list_indexed_documents", return_value=[]), \
                 patch.object(research_service.settings, "upload_dir", temporary):
                with self.assertRaises(research_service.SelectedDocumentNotIndexedError):
                    research_service._selected_documents(request.document_ids)
        with patch.object(research_service, "list_indexed_documents", return_value=[]), \
             patch.object(research_service.settings, "upload_dir", "C:\\nonexistent-knowledgex-test-dir"):
            with self.assertRaises(research_service.SelectedDocumentNotFoundError):
                research_service._selected_documents(request.document_ids)

    def test_structured_gemini_json_is_validated(self) -> None:
        payload = '{"themes":[{"statement":"A theme.","evidence_status":"supported","source_ids":["S1"]}]}'
        with patch.object(research_service, "generate_answer", return_value=payload):
            result = research_service._generate(InsightsContent, "themes", "[S1] evidence", "insights")
        self.assertEqual(result.themes[0].source_ids, ["S1"])
        with patch.object(research_service, "generate_answer", return_value="not json"):
            with self.assertRaises(research_service.ResearchGenerationError):
                research_service._generate(InsightsContent, "themes", "[S1] evidence", "insights")


class ResearchApiTests(unittest.TestCase):
    def setUp(self) -> None:
        app.dependency_overrides[require_user] = lambda: AuthUser(id=None)
        self.client = TestClient(app)

    def tearDown(self) -> None:
        self.client.close()
        app.dependency_overrides.pop(require_user, None)

    def test_selection_validation_and_structured_route_response(self) -> None:
        bad = self.client.post("/api/v1/research/compare", json={"document_ids": [DOC_A]})
        self.assertEqual(bad.status_code, 422)
        valid_result = {
            "summary": [], "document_findings": [], "similarities": [], "differences": [], "research_gaps": [], "sources": [],
        }
        with patch("app.routes.research.compare_documents", return_value=valid_result):
            response = self.client.post("/api/v1/research/compare", json={"document_ids": [DOC_A, DOC_B]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"], [])

    def test_maps_missing_index_and_gemini_failures(self) -> None:
        request = {"document_ids": [DOC_A, DOC_B]}
        with patch("app.routes.research.compare_documents", side_effect=research_service.SelectedDocumentNotIndexedError("not indexed")):
            self.assertEqual(self.client.post("/api/v1/research/compare", json=request).status_code, 409)
        with patch("app.routes.research.generate_insights", side_effect=GeminiTimeoutError("timed out")):
            self.assertEqual(self.client.post("/api/v1/research/insights", json={"document_ids": [DOC_A]}).status_code, 504)

    def test_indexed_document_listing_route_returns_actual_index_records(self) -> None:
        store = MagicMock()
        store.__enter__.return_value = store
        store.list_documents.return_value = [{"document_id": DOC_A, "filename": "actual.pdf", "indexed_chunk_count": 4}]
        with patch("app.routes.documents.open_store", return_value=store):
            response = self.client.get("/api/v1/documents/indexed")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["documents"][0]["filename"], "actual.pdf")


if __name__ == "__main__":
    unittest.main()
