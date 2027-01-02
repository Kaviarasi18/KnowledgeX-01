"""Semantic and BM25 retrieval combined with reciprocal-rank fusion."""

import logging
from typing import Any

from .bm25_service import search_bm25
from .qdrant_service import open_store

logger = logging.getLogger(__name__)


def reciprocal_rank_fusion(rankings: list[list[dict[str, Any]]], rrf_k: int = 60) -> list[dict[str, Any]]:
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")
    fused: dict[tuple[str, str], dict[str, Any]] = {}
    for ranking in rankings:
        seen: set[tuple[str, str]] = set()
        for rank, item in enumerate(ranking, start=1):
            document_id = item.get("document_id")
            chunk_id = item.get("chunk_id")
            if document_id in (None, "") or chunk_id in (None, ""):
                continue
            key = (str(document_id), str(chunk_id))
            if key in seen:
                continue
            seen.add(key)
            result = fused.setdefault(key, {k: v for k, v in item.items()
                                             if k not in {"score", "bm25_score", "rrf_score"}})
            result["rrf_score"] = result.get("rrf_score", 0.0) + 1.0 / (rrf_k + rank)
            if "score" in item and "bm25_score" not in item:
                result["semantic_score"] = float(item["score"])
            if "bm25_score" in item:
                result["bm25_score"] = float(item["bm25_score"])
    results = list(fused.values())
    for result in results:
        result["score"] = result["rrf_score"]
    results.sort(key=lambda item: item["rrf_score"], reverse=True)
    return results


def hybrid_search(query: str, query_vector: list[float], semantic_limit: int,
                  bm25_limit: int, rrf_k: int,
                  document_id: str | None = None,
                  owner_id: str | None = None) -> list[dict[str, Any]]:
    with open_store() as store:
                      if owner_id is None:
                          semantic = store.search(query_vector, limit=semantic_limit, document_id=document_id)
                      else:
                          semantic = store.search(query_vector, limit=semantic_limit, document_id=document_id, owner_id=owner_id)
    try:
                      if owner_id is None:
                          lexical = search_bm25(query, limit=bm25_limit, document_id=document_id)
                      else:
                          lexical = search_bm25(query, limit=bm25_limit, document_id=document_id, owner_id=owner_id)
    except Exception:
        logger.warning("BM25 retrieval failed; falling back to semantic retrieval.")
        return semantic
    return reciprocal_rank_fusion([semantic, lexical], rrf_k=rrf_k)
