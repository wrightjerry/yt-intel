from __future__ import annotations

from uuid import uuid4

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from app.auth.context import WorkspaceContext
from app.config import Settings, get_settings
from app.db.session import get_db
from app.models import LEGACY_WORKSPACE_ID, Workspace, WorkspaceMember

_bearer = HTTPBearer(auto_error=False)
_jwks_cache: dict | None = None


def ensure_workspace_for_user(
    db: Session,
    *,
    user_id: str,
    email: str | None = None,
) -> WorkspaceContext:
    member = (
        db.query(WorkspaceMember)
        .filter(WorkspaceMember.user_id == user_id)
        .order_by(WorkspaceMember.created_at.asc())
        .first()
    )
    if member:
        return WorkspaceContext(
            user_id=user_id,
            workspace_id=member.workspace_id,
            email=email,
        )

    name = f"{email}'s workspace" if email else "Personal"
    workspace = Workspace(id=str(uuid4()), name=name)
    db.add(workspace)
    db.flush()
    membership = WorkspaceMember(
        id=str(uuid4()),
        workspace_id=workspace.id,
        user_id=user_id,
        role="owner",
    )
    db.add(membership)
    db.commit()
    return WorkspaceContext(user_id=user_id, workspace_id=workspace.id, email=email)


def _fetch_jwks(settings: Settings) -> dict:
    global _jwks_cache
    if _jwks_cache is not None:
        return _jwks_cache
    if not settings.supabase_url:
        raise HTTPException(401, "Auth is not configured")
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/.well-known/jwks.json"
    try:
        resp = httpx.get(url, timeout=10.0)
        resp.raise_for_status()
        _jwks_cache = resp.json()
    except Exception as exc:
        raise HTTPException(401, "Could not load auth signing keys") from exc
    return _jwks_cache


def decode_supabase_jwt(token: str, settings: Settings) -> dict:
    try:
        header = jwt.get_unverified_header(token)
    except JWTError as exc:
        raise HTTPException(401, "Invalid or expired token") from exc

    alg = header.get("alg") or "HS256"
    try:
        if alg == "HS256":
            secret = settings.supabase_jwt_secret
            if not secret:
                raise HTTPException(401, "Auth is not configured")
            return jwt.decode(
                token,
                secret,
                algorithms=["HS256"],
                audience="authenticated",
            )

        # Newer Supabase projects sign access tokens with ECC (ES256) via JWKS.
        jwks = _fetch_jwks(settings)
        kid = header.get("kid")
        keys = jwks.get("keys") or []
        key = next((k for k in keys if k.get("kid") == kid), None) or (keys[0] if keys else None)
        if not key:
            raise HTTPException(401, "No matching signing key")
        return jwt.decode(
            token,
            key,
            algorithms=[alg],
            audience="authenticated",
        )
    except HTTPException:
        raise
    except JWTError as exc:
        raise HTTPException(401, "Invalid or expired token") from exc


def get_workspace_context(
    request: Request,
    db: Session = Depends(get_db),
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> WorkspaceContext:
    if settings.auth_disabled:
        return WorkspaceContext(
            user_id="dev-user",
            workspace_id=settings.dev_workspace_id or LEGACY_WORKSPACE_ID,
            email="dev@localhost",
        )

    token: str | None = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        token = credentials.credentials
    else:
        q = request.query_params.get("access_token")
        if q:
            token = q

    if not token:
        raise HTTPException(401, "Not authenticated")

    claims = decode_supabase_jwt(token, settings)
    user_id = claims.get("sub")
    if not user_id or not isinstance(user_id, str):
        raise HTTPException(401, "Invalid token subject")
    email = claims.get("email")
    if email is not None and not isinstance(email, str):
        email = None
    return ensure_workspace_for_user(db, user_id=user_id, email=email)
