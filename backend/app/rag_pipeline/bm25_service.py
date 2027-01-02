"""Cached BM25 keyword retrieval over payloads already stored in Qdrant."""

import re
import threading
import time
from collections.abc import Callable
from typing import Any

from rank_bm25 import BM25Okapi

from ..config import settings
from .qdrant_service import open_store

_TOKEN_PATTERN = re.compile(r"\w+", flags=re.UNICODE)


def tokenize(text: str) -> list[str]:
    return _TOKEN_PATTERN.findall(text.casefold())


class BM25Retriever:
    def __init__(self, corpus_loader: Callable[..., list[dict[str, Any]]] | None = None,
                 ttl_seconds: int = 300):
        self._corpus_loader = corpus_loader or self._load_qdrant_corpus
        self._ttl_seconds = ttl_seconds
        self._lock = threading.RLock()
        self._documents: list[dict[str, Any]] = []
        self._tokenized: list[list[str]] = []
        self._index: BM25Okapi | None = None
        self._loaded_at = 0.0
        self._cache_valid = False
        self._owner_caches: dict[str | None, tuple[float, list[dict[str, Any]], list[list[str]], BM25Okapi | None]] = {}

    @staticmethod
    def _load_qdrant_corpus(owner_id: str | None = None) -> list[dict[str, Any]]:
        with open_store() as store:
            return store.scroll_chunks(batch_size=512, owner_id=owner_id)

    def invalidate(self) -> None:
        with self._lock:
            self._index = None
            self._documents = []
            self._tokenized = []
            self._loaded_at = 0.0
            self._cache_valid = False
            self._owner_caches.clear()

    def _ensure_index(self, owner_id: str | None = None) -> tuple[list[dict[str, Any]], list[list[str]], BM25Okapi | None]:
        with self._lock:
            cached = self._owner_caches.get(owner_id)
            if cached and time.monotonic() - cached[0] < self._ttl_seconds:
                return cached[1], cached[2], cached[3]
            try:
                loaded = self._corpus_loader(owner_id)
            except TypeError:
                loaded = self._corpus_loader()
            documents = [item for item in loaded
                         if owner_id is None or item.get("owner_id") == owner_id]
            documents = [item for item in documents
                         if isinstance(item.get("chunk_text"), str) and item["chunk_text"].strip()]
            tokenized = [tokenize(item["chunk_text"]) for item in documents]
            usable = [(item, tokens) for item, tokens in zip(documents, tokenized) if tokens]
            documents_ready = [item for item, _ in usable]
            tokenized_ready = [tokens for _, tokens in usable]
            index = BM25Okapi(tokenized_ready) if tokenized_ready else None
            loaded_at = time.monotonic()
            self._owner_caches[owner_id] = (loaded_at, documents_ready, tokenized_ready, index)
            self._documents, self._tokenized, self._index = documents_ready, tokenized_ready, index
            self._loaded_at = loaded_at
            self._cache_valid = True
            return documents_ready, tokenized_ready, index

    def search(self, query: str, limit: int = 20, document_id: str | None = None,
               owner_id: str | None = None) -> list[dict[str, Any]]:
        query_tokens = tokenize(query.strip()) if isinstance(query, str) else []
        if not query_tokens or limit <= 0:
            return []
        documents, tokenized, index = self._ensure_index(owner_id)
        if index is None:
            return []
        scores = index.get_scores(query_tokens)
        ranked: list[tuple[float, int]] = []
        query_token_set = set(query_tokens)
        for position, (document, tokens) in enumerate(zip(documents, tokenized)):
            if document_id is not None and document.get("document_id") != document_id:
                continue
            if not query_token_set.intersection(tokens):
                continue
            ranked.append((float(scores[position]), position))
        ranked.sort(key=lambda pair: pair[0], reverse=True)
        return [{**documents[position], "bm25_score": score} for score, position in ranked[:limit]]


_retriever: BM25Retriever | None = None
_retriever_lock = threading.Lock()


def get_bm25_retriever() -> BM25Retriever:
    global _retriever
    if _retriever is None:
        with _retriever_lock:
            if _retriever is None:
                _retriever = BM25Retriever(ttl_seconds=settings.bm25_cache_ttl_seconds)
    return _retriever


def invalidate_bm25_cache() -> None:
    if _retriever is not None:
        _retriever.invalidate()


def search_bm25(query: str, limit: int, document_id: str | None = None,
                owner_id: str | None = None) -> list[dict[str, Any]]:
    return get_bm25_retriever().search(query, limit=limit, document_id=document_id, owner_id=owner_id)
