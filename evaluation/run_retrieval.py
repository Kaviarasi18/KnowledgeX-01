"""Offline retrieval benchmark over a synthetic corpus using cached local models."""

from __future__ import annotations

import argparse
import json
import os
import statistics
import tempfile
import time
import tracemalloc
from pathlib import Path
import sys

import fitz

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.app.rag_pipeline.bm25_service import BM25Retriever
from backend.app.rag_pipeline.pdf_extractor import extract_pdf
from backend.app.rag_pipeline.qdrant_service import QdrantVectorStore
from backend.app.rag_pipeline.reranker_service import rerank
from backend.app.rag_pipeline.text_chunker import chunk_text
from backend.app.rag_pipeline.hybrid_search_service import reciprocal_rank_fusion


DATASET = ROOT / "evaluation" / "dataset.json"
MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 3)


def recall_at_k(results: list[dict], expected: set[str], k: int) -> float:
    found = {item["document_id"] for item in results[:k]} & expected
    return len(found) / len(expected) if expected else 0.0


def reciprocal_rank(results: list[dict], expected: set[str]) -> float:
    for rank, item in enumerate(results, start=1):
        if item["document_id"] in expected:
            return 1.0 / rank
    return 0.0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation" / "results" / "latest.json")
    parser.add_argument("--k", type=int, default=3)
    args = parser.parse_args()
    if not 1 <= args.k <= 10:
        parser.error("--k must be between 1 and 10")

    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from sentence_transformers import SentenceTransformer, CrossEncoder

    corpus = json.loads(DATASET.read_text(encoding="utf-8"))
    tracemalloc.start()
    timings: dict[str, float] = {}
    with tempfile.TemporaryDirectory(prefix="knowledgex-eval-") as temporary:
        root = Path(temporary)
        chunks: list[dict] = []
        extraction_times: list[float] = []
        chunk_times: list[float] = []
        for document in corpus["documents"]:
            pdf_path = root / f"{document['document_id']}.pdf"
            with fitz.open() as pdf:
                page = pdf.new_page()
                page.insert_textbox(fitz.Rect(40, 40, 550, 800), document["text"], fontsize=11)
                pdf.save(pdf_path)
            start = time.perf_counter()
            extracted = extract_pdf(str(pdf_path))
            extraction_times.append(ms(start))
            start = time.perf_counter()
            chunks.extend(chunk_text(extracted.pages[0].text, document["document_id"], document["filename"], 1, 1000, 150))
            chunk_times.append(ms(start))
        timings["pdf_extraction_mean_ms"] = round(statistics.mean(extraction_times), 3)
        timings["chunking_mean_ms"] = round(statistics.mean(chunk_times), 3)

        model = SentenceTransformer(MODEL, device="cpu", local_files_only=True)
        start = time.perf_counter()
        vectors = model.encode([item["chunk_text"] for item in chunks], convert_to_numpy=True,
                               normalize_embeddings=True, show_progress_bar=False)
        timings["embedding_total_ms"] = ms(start)
        timings["embedding_ms_per_chunk"] = round(timings["embedding_total_ms"] / len(chunks), 3)
        indexed = []
        for chunk, vector in zip(chunks, vectors):
            indexed.append({**chunk, "filename": chunk["original_filename"], "embedding": vector.tolist(),
                            "model_name": MODEL, "character_count": chunk["character_count"]})
        store = QdrantVectorStore(root / "qdrant", collection_name="synthetic_eval")
        try:
            start = time.perf_counter()
            store.ensure_collection()
            store.client.upsert(collection_name="synthetic_eval", wait=True, points=[
                __import__("qdrant_client").models.PointStruct(
                    id=__import__("uuid").uuid5(__import__("uuid").NAMESPACE_URL, f"eval:{c['chunk_id']}"),
                    vector=c.pop("embedding"), payload=c) for c in indexed
            ])
            timings["qdrant_indexing_ms"] = ms(start)
            lexical = BM25Retriever(lambda: store.scroll_chunks(), ttl_seconds=3600)
            cross_encoder = CrossEncoder(RERANK_MODEL, device="cpu", local_files_only=True)
            result_sets: dict[str, list[dict]] = {"semantic": [], "bm25": [], "hybrid": [], "reranked": []}
            per_query = []
            stage_times = {name: [] for name in ("query_embedding", "semantic", "bm25", "hybrid", "rerank")}
            for question in corpus["questions"]:
                start = time.perf_counter()
                query_vector = model.encode([question["question"]], convert_to_numpy=True,
                                        normalize_embeddings=True, show_progress_bar=False)[0].tolist()
                stage_times["query_embedding"].append(ms(start))
                start = time.perf_counter()
                semantic = store.search(query_vector, limit=len(chunks))
                stage_times["semantic"].append(ms(start))
                start = time.perf_counter()
                bm25 = lexical.search(question["question"], limit=len(chunks))
                stage_times["bm25"].append(ms(start))
                start = time.perf_counter()
                hybrid = reciprocal_rank_fusion([semantic, bm25])
                stage_times["hybrid"].append(ms(start))
                start = time.perf_counter()
                reranked = rerank(question["question"], hybrid, len(hybrid), model=cross_encoder)
                stage_times["rerank"].append(ms(start))
                for name, hits in (("semantic", semantic), ("bm25", bm25), ("hybrid", hybrid), ("reranked", reranked)):
                    result_sets[name].append(hits)
                expected = set(question["expected_source_documents"])
                per_query.append({"question": question["question"], "expected_source_documents": sorted(expected),
                              "rankings": {name: [{"document_id": hit["document_id"], "filename": hit["filename"],
                                                    "page_number": hit["page_number"], "chunk_id": hit["chunk_id"],
                                                    "score": float(hit.get("score", hit.get("bm25_score", 0.0)))} for hit in result_sets[name][-1][:args.k]]
                                             for name in result_sets}})
            timings.update({f"{name}_mean_ms": round(statistics.mean(values), 3) for name, values in stage_times.items()})
            metrics = {}
            for name, query_results in result_sets.items():
                recalls, mrrs = [], []
                for question, hits in zip(corpus["questions"], query_results):
                    expected = set(question["expected_source_documents"])
                    recalls.append(recall_at_k(hits, expected, args.k))
                    mrrs.append(reciprocal_rank(hits, expected))
                metrics[name] = {f"recall_at_{args.k}": round(statistics.mean(recalls), 4),
                                 "mrr": round(statistics.mean(mrrs), 4)}
            _, peak_memory = tracemalloc.get_traced_memory()
            timings["python_tracemalloc_peak_mb"] = round(peak_memory / 1024 / 1024, 3)
        finally:
            store.close()

    report = {"dataset": corpus["dataset_name"], "synthetic_only": True, "model": MODEL,
              "reranker_model": RERANK_MODEL, "question_count": len(corpus["questions"]), "k": args.k,
              "retrieval_metrics": metrics, "timings": timings, "queries": per_query,
              "limitations": ["Synthetic corpus has four documents and four questions; results are not representative of user workloads.",
                              "Answer generation and Gemini latency were not measured.",
                              "Memory measurement is Python tracemalloc and excludes native PyTorch/Qdrant allocations."]}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"output": str(args.output), "retrieval_metrics": metrics, "timings": timings}, indent=2))


if __name__ == "__main__":
    main()
