"""Verify user access tokens with Supabase Auth without a service-role key."""

from dataclasses import dataclass, field
import uuid

import httpx
from fastapi import Depends, HTTPException, Request, status
from fastapi.params import Depends as DependsMarker
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..config import settings

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthUser:
    id: str | None
    email: str | None = None
    access_token: str = field(default="", repr=False, compare=False)


def resolve_direct_user(current_user: object) -> AuthUser:
    """Resolve direct route calls used by local tests; HTTP calls always use require_user."""
    if isinstance(current_user, AuthUser):
        return current_user
    if isinstance(current_user, DependsMarker):
        return AuthUser(id=None)
    raise TypeError("An authenticated user is required.")


async def require_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> AuthUser:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Sign in to continue.")
    if not settings.supabase_url or not settings.supabase_publishable_key:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase authentication is not configured.")
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            response = await client.get(
                f"{settings.supabase_url.rstrip('/')}/auth/v1/user",
                headers={
                    "apikey": settings.supabase_publishable_key,
                    "Authorization": f"Bearer {credentials.credentials}",
                },
            )
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase authentication is temporarily unavailable.") from exc
    if response.status_code == 401 or response.status_code == 403:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Your session expired. Sign in again.")
    if response.status_code != 200:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Supabase authentication is temporarily unavailable.")
    try:
        payload = response.json()
        user_id = str(uuid.UUID(payload["id"]))
        email = payload.get("email") if isinstance(payload.get("email"), str) else None
    except (ValueError, KeyError, TypeError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Supabase returned an invalid user session.")
    user = AuthUser(id=user_id, email=email, access_token=credentials.credentials)
    request.state.user = user
    return user
