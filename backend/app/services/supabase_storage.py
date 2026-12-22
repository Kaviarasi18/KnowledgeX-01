"""Private user-scoped Supabase Storage operations using the caller JWT."""

from urllib.parse import quote

import httpx
from fastapi import HTTPException, status

from ..config import settings
from .auth_service import AuthUser

BUCKET = "user-documents"


def document_object_path(user_id: str, document_id: str, filename: str) -> str:
    return f"{user_id}/{document_id}/{filename}"


def _headers(user: AuthUser, content_type: str | None = None) -> dict[str, str]:
    if not settings.supabase_url or not settings.supabase_publishable_key or not user.access_token:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase document storage is not configured.")
    headers = {
        "apikey": settings.supabase_publishable_key,
        "Authorization": f"Bearer {user.access_token}",
    }
    if content_type:
        headers["Content-Type"] = content_type
    return headers


async def store_document(user: AuthUser, object_path: str, content: bytes, content_type: str) -> None:
    if not user.access_token:
        return
    path = quote(object_path, safe="/")
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.post(
                f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{BUCKET}/{path}",
                headers={**_headers(user, content_type), "x-upsert": "false"},
                content=content,
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Document storage is temporarily unavailable.") from exc
    if response.status_code not in (200, 201):
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Document could not be saved to Supabase Storage.")


async def fetch_document(user: AuthUser, object_path: str) -> bytes:
    if not user.access_token:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored document could not be found.")
    if not object_path.startswith(f"{user.id}/"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Uploaded document not found.")
    if not settings.supabase_url:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase document storage is not configured.")
    path = quote(object_path, safe="/")
    try:
        async with httpx.AsyncClient(timeout=45.0) as client:
            response = await client.get(
                f"{settings.supabase_url.rstrip('/')}/storage/v1/object/{BUCKET}/{path}",
                headers=_headers(user),
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Document storage is temporarily unavailable.") from exc
    if response.status_code != 200:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored document could not be found.")
    return response.content
