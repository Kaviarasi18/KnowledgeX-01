import json
import sys
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT / "backend"))

from app.rag_pipeline.embedding_service import generate_embeddings


class FakeEncoder:
    def encode(self, texts, **kwargs):
        import numpy as np

        return np.array([[float(index + 1)] * 384 for index, _ in enumerate(texts)])


class EmbeddingServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.processed = self.root / "processed.json"
        self.output = self.root / "embeddings.json"
        self.processed.write_text(
            json.dumps(
                {
                    "document_id": "12345678-1234-1234-1234-123456789012",
                    "filename": "test.pdf",
                    "chunks": [
                        {
                            "chunk_id": "chunk-a",
                            "chunk_index": 0,
                            "page_number": 1,
                            "chunk_text": "First chunk",
                            "character_count": 11,
                        },
                        {
                            "chunk_id": "chunk-b",
                            "chunk_index": 1,
                            "page_number": 2,
                            "chunk_text": "Second chunk",
                            "character_count": 12,
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_generates_384_dimension_embeddings_and_preserves_metadata(self) -> None:
        result = generate_embeddings(
            self.processed,
            self.output,
            model=FakeEncoder(),
        )
        self.assertEqual(len(result["chunks"]), 2)
        self.assertEqual(result["embedding_dimension"], 384)
        for chunk in result["chunks"]:
            self.assertEqual(len(chunk["embedding"]), 384)
            self.assertTrue(all(isinstance(value, float) for value in chunk["embedding"]))
            self.assertIn("page_number", chunk)
        saved = json.loads(self.output.read_text(encoding="utf-8"))
        self.assertEqual(saved["chunks"][0]["chunk_id"], "chunk-a")

    def test_empty_chunk_text_rejected(self) -> None:
        payload = json.loads(self.processed.read_text(encoding="utf-8"))
        payload["chunks"][0]["chunk_text"] = "   "
        self.processed.write_text(json.dumps(payload), encoding="utf-8")
        with self.assertRaises(Exception):
            generate_embeddings(self.processed, self.output, model=FakeEncoder())

    def test_repeated_output_replaced(self) -> None:
        generate_embeddings(self.processed, self.output, model=FakeEncoder())
        first = self.output.read_bytes()
        generate_embeddings(self.processed, self.output, model=FakeEncoder())
        self.assertEqual(first, self.output.read_bytes())


if __name__ == "__main__":
    unittest.main()
