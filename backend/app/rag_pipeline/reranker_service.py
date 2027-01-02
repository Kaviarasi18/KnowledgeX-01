"""Lazy CPU Cross-Encoder reranking for a bounded retrieval candidate list."""

import threading
from typing import Any

from ..config import settings

_model: Any | None = None
_model_name: str | None = None
_model_lock = threading.Lock()


class RerankingError(RuntimeError):
    """Cross-Encoder could not score candidates."""


def _load_model(model_name: str) -> Any:
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name, device="cpu")


def get_cross_encoder(model_name: str | None = None) -> Any:
    global _model, _model_name
    selected_name = model_name or settings.cross_encoder_model_name
    if _model is not None and _model_name == selected_name:
        return _model
    with _model_lock:
        if _model is None or _model_name != selected_name:
            try:
                _model = _load_model(selected_name)
                _model_name = selected_name
            except Exception as exc:
                raise RerankingError("The CPU Cross-Encoder could not be loaded.") from exc
    return _model


def rerank(question: str, candidates: list[dict[str, Any]], limit: int,
           model: Any | None = None) -> list[dict[str, Any]]:
    if not candidates or limit <= 0:
        return []
    bounded = candidates[: min(limit, 50)]
    scorer = model if model is not None else get_cross_encoder()
    pairs = [(question, item.get("chunk_text", "")) for item in bounded]
    try:
        scores = scorer.predict(pairs, batch_size=min(8, len(pairs)), show_progress_bar=False)
        values = [float(score) for score in scores]
        if len(values) != len(bounded):
            raise ValueError("Cross-Encoder score count did not match candidates.")
    except Exception as exc:
        raise RerankingError("The CPU Cross-Encoder failed to score candidates.") from exc
    results = []
    for item, score in zip(bounded, values):
        result = dict(item)
        result.setdefault("semantic_score", item.get("score"))
        result["rerank_score"] = score
        result["score"] = score
        results.append(result)
    results.sort(key=lambda item: item["rerank_score"], reverse=True)
    return results
