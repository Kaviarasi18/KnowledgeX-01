"""Run a temporary end-to-end API workflow without calling Gemini or using project data."""

from __future__ import annotations

import json
import os
import socket
import tempfile
import threading
import time
from pathlib import Path
import sys

import fitz
import httpx
import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def main() -> None:
    # This program must be launched with a working directory outside the repo,
    # so Settings cannot load the project's backend/.env.
    if Path.cwd().resolve() == Path(__file__).resolve().parents[1]:
        raise SystemExit("Run this script from outside the repository (for example, $env:TEMP).")
    port = int(os.environ.get("KNOWLEDGEX_SMOKE_PORT", "18765"))
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise SystemExit(f"Port {port} is unavailable ({exc}); no process was stopped.") from exc

    with tempfile.TemporaryDirectory(prefix="knowledgex-api-smoke-") as temp:
        root = Path(temp)
        for key, subdir in (("UPLOAD_DIR", "uploads"), ("PROCESSED_DIR", "processed"),
                            ("EMBEDDINGS_DIR", "embeddings"), ("QDRANT_STORAGE_PATH", "qdrant")):
            os.environ[key] = str(root / subdir)
        os.environ["GEMINI_API_KEY"] = ""
        os.environ["HF_HUB_OFFLINE"] = "1"
        os.environ["TRANSFORMERS_OFFLINE"] = "1"

        from backend.app.main import app
        from backend.app.rag_pipeline.embedding_service import get_embedding_model
        from backend.app.rag_pipeline.qdrant_service import open_store

        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
        server_thread = threading.Thread(target=server.run, daemon=True)
        server_thread.start()
        base = f"http://127.0.0.1:{port}"
        client = httpx.Client(base_url=base, timeout=120)
        try:
            for _ in range(300):
                if server.started:
                    break
                time.sleep(0.1)
            if not server.started:
                raise RuntimeError("Temporary API server did not start.")
            output = {"health": client.get("/health").json()}
            pdf_path = root / "python-neural-networks.pdf"
            with fitz.open() as pdf:
                page = pdf.new_page()
                page.insert_textbox(fitz.Rect(40, 40, 550, 800),
                    "Python is widely used in machine learning because its libraries support experiments. "
                    "Neural networks learn by comparing predictions with a loss function. Backpropagation "
                    "computes gradients and gradient descent updates weights over training examples.", fontsize=11)
                pdf.save(pdf_path)
            with pdf_path.open("rb") as source:
                response = client.post("/api/v1/documents/upload", files={"file": ("python-neural-networks.pdf", source, "application/pdf")})
            response.raise_for_status()
            upload = response.json()
            output["upload"] = upload["document"]
            document_id = upload["document"]["document_id"]
            response = client.post(f"/api/v1/documents/{document_id}/process")
            response.raise_for_status()
            output["process"] = response.json()
            response = client.post(f"/api/v1/documents/{document_id}/embed")
            response.raise_for_status()
            output["embed"] = response.json()
            response = client.post(f"/api/v1/documents/{document_id}/index")
            response.raise_for_status()
            output["index"] = response.json()
            query = "How do neural networks learn?"
            model = get_embedding_model()
            vector = model.encode([query], convert_to_numpy=True, normalize_embeddings=True, show_progress_bar=False)[0].tolist()
            response = client.post("/api/v1/search", json={"query_embedding": vector, "limit": 5})
            response.raise_for_status()
            output["search"] = {"dimension": len(vector), "results": response.json()}
            with open_store() as store:
                output["point_count_before_repeat_index"] = store.count_document(document_id)
            response = client.post(f"/api/v1/documents/{document_id}/index")
            response.raise_for_status()
            with open_store() as store:
                output["point_count_after_repeat_index"] = store.count_document(document_id)
            output["repeat_index"] = response.json()
            ask = client.post("/api/v1/ask", json={"question": query})
            output["ask_without_gemini"] = {"status_code": ask.status_code, "detail": ask.json().get("detail")}
            print(json.dumps(output, indent=2))
        finally:
            client.close()
            server.should_exit = True
            server_thread.join(timeout=10)


if __name__ == "__main__":
    main()
