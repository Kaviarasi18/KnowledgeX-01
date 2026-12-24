import asyncio
import sys
import unittest
from pathlib import Path


BACKEND_DIR = Path(__file__).resolve().parents[1] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.config import parse_cors_origins
from app.main import app, health, root


class KnowledgeXApiTests(unittest.TestCase):
    def test_application_metadata(self) -> None:
        self.assertEqual(app.title, "KnowledgeX API")
        self.assertEqual(app.description, "Intelligent Multi-Document Research Assistant")
        self.assertEqual(app.version, "0.1.0")

    def test_root_response(self) -> None:
        response = asyncio.run(root())
        self.assertEqual(response["status"], "running")
        self.assertEqual(response["message"], "Welcome to KnowledgeX")

    def test_health_response(self) -> None:
        response = asyncio.run(health())
        self.assertEqual(response, {"status": "healthy"})

    def test_swagger_route_is_registered(self) -> None:
        paths = {getattr(route, "path", None) for route in app.routes}
        self.assertIn("/docs", paths)
        self.assertIn("/", paths)
        self.assertIn("/health", paths)

    def test_cors_origins_are_parsed_as_exact_unique_origins(self) -> None:
        self.assertEqual(
            parse_cors_origins(" https://app.example,https://preview.example/, https://app.example "),
            ["https://app.example", "https://preview.example"],
        )


if __name__ == "__main__":
    unittest.main()
