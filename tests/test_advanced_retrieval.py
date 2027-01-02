import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.rag_pipeline.bm25_service import BM25Retriever
from app.rag_pipeline import hybrid_search_service
from app.rag_pipeline import rag_service
from app.rag_pipeline import reranker_service
from app.routes import vector_search
from app.services.auth_service import AuthUser

TEST_USER = AuthUser("11111111-1111-4111-8111-111111111111", "test@example.com", "test-token")


def item(doc: str, chunk_id: str, text: str, score: float = 0.8, index: int = 0) -> dict:
    return {
        "document_id": doc,
        "filename": f"{doc}.pdf",
        "chunk_id": chunk_id,
        "chunk_index": index,
        "page_number": index + 1,
        "chunk_text": text,
        "character_count": len(text),
        "model_name": "miniLM",
        "score": score,
    }


class BM25Tests(unittest.TestCase):
    def setUp(self) -> None:
        self.corpus = [
            item("doc-a", "a-1", "Neural networks learn weights from training data."),
            item("doc-b", "b-1", "Python is useful for ordinary programming."),
            item("doc-c", "c-1", "Garden plants need water and sunlight."),
        ]

    def test_keyword_retrieval_and_metadata_preservation(self) -> None:
        retriever = BM25Retriever(lambda: self.corpus)
        results = retriever.search("neural networks", 5)
        self.assertEqual(results[0]["document_id"], "doc-a")
        self.assertEqual(results[0]["filename"], "doc-a.pdf")
        self.assertEqual(results[0]["page_number"], 1)
        self.assertEqual(results[0]["chunk_id"], "a-1")
        self.assertIn("bm25_score", results[0])

    def test_empty_corpus_and_empty_query_are_safe(self) -> None:
        calls = MagicMock(return_value=[])
        retriever = BM25Retriever(calls)
        self.assertEqual(retriever.search("neural", 5), [])
        self.assertEqual(retriever.search("keyword", 5), [])
        self.assertEqual(retriever.search("   ", 5), [])
        self.assertEqual(calls.call_count, 1)

    def test_document_filter_and_cache_refresh(self) -> None:
        loader = MagicMock(return_value=self.corpus)
        retriever = BM25Retriever(loader, ttl_seconds=300)
        filtered = retriever.search("neural", 5, document_id="doc-b")
        self.assertEqual(filtered, [])
        retriever.search("neural", 5)
        self.assertEqual(loader.call_count, 1)
        refreshed = [item("doc-z", "z-1", "Neural network ranking result.")]
        loader.return_value = refreshed
        retriever.invalidate()
        result = retriever.search("neural", 5)
        self.assertEqual(loader.call_count, 2)
        self.assertEqual(result[0]["document_id"], "doc-z")


class HybridSearchTests(unittest.TestCase):
    def test_rrf_ranks_overlap_and_removes_duplicate_chunks(self) -> None:
        semantic = [item("doc", "a", "A", 0.92), item("doc", "b", "B", 0.81)]
        lexical = [
            {**item("doc", "b", "B"), "bm25_score": 2.0},
            {**item("doc", "b", "B"), "bm25_score": 1.8},
            {**item("doc", "c", "C"), "bm25_score": 1.0},
        ]
        fused = hybrid_search_service.reciprocal_rank_fusion([semantic, lexical], rrf_k=1)
        self.assertEqual([entry["chunk_id"] for entry in fused], ["b", "a", "c"])
        self.assertEqual(len(fused), 3)
        self.assertEqual(fused[0]["semantic_score"], 0.81)
        self.assertEqual(fused[0]["bm25_score"], 2.0)
        self.assertEqual(fused[0]["page_number"], 1)

    def test_hybrid_search_uses_semantic_bm25_filter_and_fusion(self) -> None:
        store = MagicMock()
        store.__enter__.return_value = store
        store.search.return_value = [item("doc-a", "a", "neural evidence", 0.9)]
        lexical = [{**item("doc-a", "a", "neural evidence"), "bm25_score": 1.5}]
        with patch.object(hybrid_search_service, "open_store", return_value=store), \
             patch.object(hybrid_search_service, "search_bm25", return_value=lexical) as bm25:
            results = hybrid_search_service.hybrid_search("neural", [0.1] * 384, 12, 13, 40, "doc-a")
        store.search.assert_called_once_with([0.1] * 384, limit=12, document_id="doc-a")
        bm25.assert_called_once_with("neural", limit=13, document_id="doc-a")
        self.assertEqual(results[0]["chunk_id"], "a")
        self.assertIn("semantic_score", results[0])
        self.assertIn("bm25_score", results[0])

    def test_index_api_invalidates_bm25_cache_after_upsert(self) -> None:
        import uuid

        document_id = str(uuid.uuid4())
        store = MagicMock()
        store.__enter__.return_value = store
        store.index_file.return_value = 2
        with patch.object(vector_search, "ensure_document_owner"), \
             patch.object(vector_search, "open_store", return_value=store), \
             patch.object(vector_search, "invalidate_bm25_cache") as invalidate:
            response = vector_search.index_document(document_id, current_user=TEST_USER)
        self.assertEqual(response["indexed_chunks"], 2)
        invalidate.assert_called_once()

    def test_bm25_failure_falls_back_to_semantic_results(self) -> None:
        store = MagicMock()
        store.__enter__.return_value = store
        semantic = [item("doc-a", "a", "neural evidence", 0.9)]
        store.search.return_value = semantic
        with patch.object(hybrid_search_service, "open_store", return_value=store), \
             patch.object(hybrid_search_service, "search_bm25", side_effect=RuntimeError("lexical error")):
            results = hybrid_search_service.hybrid_search("neural", [0.1] * 384, 10, 10, 60)
        self.assertEqual(results, semantic)


class RerankerTests(unittest.TestCase):
    def test_cross_encoder_is_loaded_lazily_and_reused(self) -> None:
        first, second = MagicMock(), MagicMock()
        previous_model, previous_name = reranker_service._model, reranker_service._model_name
        try:
            reranker_service._model = None
            reranker_service._model_name = None
            with patch.object(reranker_service, "_load_model", return_value=first) as loader:
                self.assertIs(reranker_service.get_cross_encoder("test-model"), first)
                self.assertIs(reranker_service.get_cross_encoder("test-model"), first)
            loader.assert_called_once_with("test-model")
        finally:
            reranker_service._model = previous_model
            reranker_service._model_name = previous_name

    def test_mocked_cross_encoder_orders_candidates_and_preserves_metadata(self) -> None:
        candidates = [item("doc-a", "a", "First", 0.2), item("doc-b", "b", "Second", 0.7)]
        model = MagicMock()
        model.predict.return_value = [0.1, 0.95]
        results = reranker_service.rerank("question", candidates, limit=2, model=model)
        model.predict.assert_called_once_with([("question", "First"), ("question", "Second")],
                                              batch_size=2, show_progress_bar=False)
        self.assertEqual(results[0]["chunk_id"], "b")
        self.assertEqual(results[0]["rerank_score"], 0.95)
        self.assertEqual(results[0]["document_id"], "doc-b")
        self.assertEqual(results[0]["page_number"], 1)
        self.assertEqual(results[1]["semantic_score"], 0.2)

    def test_empty_candidates_do_not_load_model(self) -> None:
        with patch.object(reranker_service, "get_cross_encoder") as load:
            self.assertEqual(reranker_service.rerank("question", [], 10), [])
        load.assert_not_called()

    def test_scoring_errors_are_wrapped(self) -> None:
        model = MagicMock()
        model.predict.side_effect = RuntimeError("prediction failed")
        with self.assertRaises(reranker_service.RerankingError):
            reranker_service.rerank("question", [item("doc", "a", "text")], 10, model=model)


class RagAdvancedIntegrationTests(unittest.TestCase):
    def test_pipeline_uses_hybrid_then_rerank_and_returns_final_citations(self) -> None:
        candidate = item("doc-a", "a", "Neural evidence", score=0.33)
        reranked = {**candidate, "rrf_score": 0.04, "semantic_score": 0.9,
                    "bm25_score": 1.2, "rerank_score": 4.3, "score": 4.3}
        encoder = MagicMock()
        encoder.encode.return_value = [[0.2] * 384]
        with patch.object(rag_service, "get_embedding_model", return_value=encoder), \
             patch.object(rag_service.settings, "hybrid_search_enabled", True), \
             patch.object(rag_service.settings, "reranking_enabled", True), \
             patch.object(rag_service, "hybrid_search", return_value=[candidate]) as hybrid, \
             patch.object(rag_service, "rerank", return_value=[reranked]) as rerank, \
             patch.object(rag_service, "generate_answer", return_value="Grounded [S1]."):
            result = rag_service.answer_question("question", 1, "doc-a")
        hybrid.assert_called_once()
        self.assertEqual(hybrid.call_args.kwargs["document_id"], "doc-a")
        rerank.assert_called_once_with("question", [candidate], limit=rag_service.settings.rerank_candidate_limit)
        self.assertEqual(result["sources"][0]["chunk_id"], "a")
        self.assertEqual(result["sources"][0]["retrieval_score"], 4.3)

    def test_reranker_failure_preserves_hybrid_results(self) -> None:
        candidate = item("doc-a", "a", "Neural evidence", score=0.33)
        encoder = MagicMock()
        encoder.encode.return_value = [[0.2] * 384]
        with patch.object(rag_service, "get_embedding_model", return_value=encoder), \
             patch.object(rag_service.settings, "hybrid_search_enabled", True), \
             patch.object(rag_service.settings, "reranking_enabled", True), \
             patch.object(rag_service, "hybrid_search", return_value=[candidate]), \
             patch.object(rag_service, "rerank", side_effect=reranker_service.RerankingError("offline")), \
             patch.object(rag_service, "generate_answer", return_value="Grounded [S1]."):
            result = rag_service.answer_question("question", 1)
        self.assertEqual(result["sources"][0]["chunk_id"], "a")
        self.assertEqual(result["sources"][0]["retrieval_score"], 0.33)

    def test_disabled_hybrid_and_reranking_fall_back_to_semantic(self) -> None:
        store = MagicMock()
        store.__enter__.return_value = store
        store.search.return_value = [item("doc", "chunk", "semantic result", score=0.87)]
        encoder = MagicMock()
        encoder.encode.return_value = [[0.2] * 384]
        with patch.object(rag_service, "get_embedding_model", return_value=encoder), \
             patch.object(rag_service.settings, "hybrid_search_enabled", False), \
             patch.object(rag_service.settings, "reranking_enabled", False), \
             patch.object(rag_service, "open_store", return_value=store), \
             patch.object(rag_service, "hybrid_search") as hybrid, \
             patch.object(rag_service, "rerank") as rerank, \
             patch.object(rag_service, "generate_answer", return_value="Answer [S1]."):
            result = rag_service.answer_question("question", 1)
        store.search.assert_called_once_with([0.2] * 384,
                                             limit=rag_service.settings.semantic_candidate_count,
                                             document_id=None)
        hybrid.assert_not_called()
        rerank.assert_not_called()
        self.assertEqual(result["sources"][0]["retrieval_score"], 0.87)


if __name__ == "__main__":
    unittest.main()
