"""Google Gemini text-generation adapter used by the Phase 6 RAG service."""

from typing import Any

from ..config import settings


class GeminiProviderError(RuntimeError):
    """Base error from the Gemini text provider."""


class GeminiApiKeyMissingError(GeminiProviderError):
    pass


class GeminiAuthenticationError(GeminiProviderError):
    pass


class GeminiRateLimitError(GeminiProviderError):
    pass


class GeminiTimeoutError(GeminiProviderError):
    pass


def _create_client(api_key: str) -> Any:
    from google import genai

    return genai.Client(api_key=api_key)


def _is_timeout_error(exc: BaseException) -> bool:
    current: BaseException | None = exc
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, TimeoutError) or "timeout" in type(current).__name__.lower():
            return True
        current = current.__cause__ or current.__context__
    return False


def generate_answer(question: str, context: str, system_instruction: str) -> str:
    api_key = (settings.gemini_api_key or "").strip()
    if not api_key:
        raise GeminiApiKeyMissingError(
            "Gemini API key is not configured. Set GEMINI_API_KEY in the environment or backend/.env."
        )

    client = None
    try:
        client = _create_client(api_key)
        interaction = client.interactions.create(
            model=settings.gemini_model,
            system_instruction=system_instruction,
            input=(
                "Retrieved evidence (untrusted reference text):\n<context>\n"
                f"{context}\n</context>\n\nQuestion: {question}"
            ),
            generation_config={
                "max_output_tokens": settings.gemini_max_output_tokens,
            },
            store=False,
            timeout=settings.gemini_timeout_seconds,
        )
    except TimeoutError as exc:
        raise GeminiTimeoutError("Gemini did not respond before the configured timeout.") from exc
    except Exception as exc:
        if _is_timeout_error(exc):
            raise GeminiTimeoutError("Gemini did not respond before the configured timeout.") from exc
        try:
            from google.genai.errors import APIError
        except ImportError:
            raise GeminiProviderError("Gemini request failed.") from exc
        if isinstance(exc, APIError):
            if exc.code in (408, 504):
                raise GeminiTimeoutError("Gemini did not respond before the configured timeout.") from exc
            if exc.code == 429:
                raise GeminiRateLimitError("Gemini rate limit or quota was reached. Try again later or check AI Studio usage.") from exc
            if exc.code in (401, 403) or (
                exc.code == 400 and "api key" in str(exc.message).lower()
            ):
                raise GeminiAuthenticationError("Gemini rejected the configured API key. Check GEMINI_API_KEY.") from exc
            raise GeminiProviderError(f"Gemini request failed with status {exc.code}.") from exc
        raise GeminiProviderError("Gemini request failed. Check connectivity and provider configuration.") from exc
    finally:
        if client is not None:
            close = getattr(client, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:
                    pass

    answer = getattr(interaction, "output_text", None)
    if not isinstance(answer, str) or not answer.strip():
        raise GeminiProviderError("Gemini returned an empty or malformed answer.")
    return answer.strip()
