import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.rag_pipeline.qdrant_service import (
    EmbeddingFileError,
    QdrantConfigurationError,
    QdrantVectorStore,
    read_embedding_file,
    stable_point_id,
    validate_vector,
)
from qdrant_client import models


def make_vector(position: int = 0) -> list[float]:
    vector = [0.0] * 384
    vector[position] = 1.0
    return vector


class QdrantServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.document_id = str(uuid.uuid4())

    def tearDown(self) -> None:
        self.temp.cleanup()

    def fixture(self, document_id: str | None = None, chunk_id: str = "chunk-a", position: int = 0) -> Path:
        document_id = document_id or self.document_id
        path = self.root / f"{document_id}.json"
        path.write_text(json.dumps({
            "document_id": document_id,
            "filename": "research.pdf",
            "model_name": "all-MiniLM-L6-v2",
            "embedding_dimension": 384,
            "chunks": [{"chunk_id": chunk_id, "chunk_index": 0, "page_number": 2,
                        "chunk_text": "Evidence from the source.", "character_count": 25,
                        "embedding": make_vector(position)}],
        }), encoding="utf-8")
        return path

    def test_collection_created_and_configuration_validated(self) -> None:
        store = QdrantVectorStore(self.root / "db")
        store.ensure_collection()
        info = store.client.get_collection(store.collection_name)
        self.assertEqual(info.config.params.vectors.size, 384)
        self.assertEqual(info.config.params.vectors.distance.value, "Cosine")
        store.client.close()

    def test_incompatible_collection_is_preserved_and_rejected(self) -> None:
        store = QdrantVectorStore(self.root / "db")
        store.client.create_collection(
            store.collection_name,
            vectors_config=models.VectorParams(size=10, distance=models.Distance.COSINE),
        )
        with self.assertRaises(QdrantConfigurationError):
            store.ensure_collection()
        self.assertTrue(store.client.collection_exists(store.collection_name))
        store.client.close()

    def test_vector_dimension_and_finiteness_validation(self) -> None:
        with self.assertRaises(EmbeddingFileError):
            validate_vector([1.0])
        with self.assertRaises(EmbeddingFileError):
            validate_vector([float("nan")] + [0.0] * 383)

    def test_metadata_indexing_and_repeated_index_without_duplicates(self) -> None:
        path = self.fixture()
        with QdrantVectorStore(self.root / "db") as store:
            self.assertEqual(store.index_file(path, self.document_id), 1)
            self.assertEqual(store.index_file(path, self.document_id), 1)
            self.assertEqual(store.count(), 1)
            points, _ = store.client.scroll(store.collection_name, limit=10, with_payload=True)
            self.assertEqual(points[0].payload["filename"], "research.pdf")
            self.assertEqual(points[0].payload["chunk_id"], "chunk-a")
            self.assertEqual(points[0].payload["page_number"], 2)
            self.assertEqual(points[0].id, stable_point_id(self.document_id, "chunk-a"))

    def test_search_and_document_filter(self) -> None:
        other_id = str(uuid.uuid4())
        with QdrantVectorStore(self.root / "db") as store:
            store.index_file(self.fixture(position=0), self.document_id)
            store.index_file(self.fixture(other_id, chunk_id="chunk-b", position=1), other_id)
            matches = store.search(make_vector(0), limit=5)
            filtered = store.search(make_vector(0), limit=5, document_id=other_id)
            self.assertEqual(len(matches), 2)
            self.assertEqual(filtered[0]["document_id"], other_id)
            self.assertGreater(matches[0]["score"], 0.99)

    def test_missing_and_malformed_files(self) -> None:
        with self.assertRaises(FileNotFoundError):
            read_embedding_file(self.root / "missing.json", self.document_id)
        path = self.root / "bad.json"
        path.write_text("{no", encoding="utf-8")
        with self.assertRaises(EmbeddingFileError):
            read_embedding_file(path, self.document_id)

    def test_empty_collection_search(self) -> None:
        with QdrantVectorStore(self.root / "db") as store:
            self.assertEqual(store.search(make_vector(), 5), [])

    def test_persistent_storage_reopens(self) -> None:
        path = self.fixture()
        storage = self.root / "persistent"
        with QdrantVectorStore(storage) as store:
            store.index_file(path, self.document_id)
        with QdrantVectorStore(storage) as reopened:
            self.assertEqual(reopened.count_document(self.document_id), 1)
            self.assertEqual(len(reopened.search(make_vector())), 1)

    def test_scroll_chunks_returns_payloads_without_vectors(self) -> None:
        with QdrantVectorStore(self.root / "db") as store:
            store.index_file(self.fixture(), self.document_id)
            chunks = store.scroll_chunks(batch_size=1)
        self.assertEqual(len(chunks), 1)
        self.assertEqual(chunks[0]["document_id"], self.document_id)
        self.assertEqual(chunks[0]["chunk_text"], "Evidence from the source.")
        self.assertEqual(chunks[0]["filename"], "research.pdf")


if __name__ == "__main__":
    unittest.main()
