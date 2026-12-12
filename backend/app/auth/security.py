"""Secure PBKDF2 password hashing, session token verification, and project RBAC helpers."""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, Header, HTTPException
from pydantic import BaseModel

from app.db.database import get_conn
from app.security.hardening import hash_session_token

PBKDF2_ITERATIONS = 120_000
# Precomputed dummy hash to prevent user-enumeration timing side channels
_DUMMY_PASSWORD_HASH = "pbkdf2_sha256$120000$00000000000000000000000000000000$" + ("0" * 64)


class AuthenticatedUser(BaseModel):
    id: str
    username: str
    email: str


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iters_s, salt, expected_hex = stored_hash.split("$")
        if scheme != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), int(iters_s))
        return hmac.compare_digest(dk.hex(), expected_hex)
    except Exception:
        return False


def create_session_token(user_id: str, ttl_hours: int = 72) -> tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    expires = now + timedelta(hours=ttl_hours)
    with get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (now_iso,))
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
            (token_hash, user_id, now_iso, expires.isoformat()),
        )
    return raw_token, expires.isoformat()


def get_user_by_token(token: Optional[str]) -> Optional[AuthenticatedUser]:
    if not token:
        return None
    token_hash = hash_session_token(token)
    now_iso = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.email, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token_hash,),
        ).fetchone()
        if not row:
            return None
        if row["expires_at"] < now_iso:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token_hash,))
            return None
        return AuthenticatedUser(id=row["id"], username=row["username"], email=row["email"])


def _extract_bearer(authorization: Optional[str]) -> Optional[str]:
    if not authorization:
        return None
    parts = authorization.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1]
    return None


async def require_current_user(authorization: Optional[str] = Header(default=None)) -> AuthenticatedUser:
    token = _extract_bearer(authorization)
    user = get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Authentication required. Sign in or provide a valid Bearer token.")
    return user


async def optional_current_user(authorization: Optional[str] = Header(default=None)) -> Optional[AuthenticatedUser]:
    token = _extract_bearer(authorization)
    return get_user_by_token(token)


def get_project_role(project_id: str, user_id: str) -> Optional[str]:
    """Return 'owner', 'editor', 'viewer', or None if unauthorized."""
    with get_conn() as conn:
        proj = conn.execute("SELECT owner_id FROM projects WHERE id = ?", (project_id,)).fetchone()
        if not proj:
            return None
        if proj["owner_id"] == user_id:
            return "owner"
        collab = conn.execute(
            "SELECT role FROM project_collaborators WHERE project_id = ? AND user_id = ?",
            (project_id, user_id),
        ).fetchone()
        return collab["role"] if collab else None


def assert_project_access(project_id: str, user: AuthenticatedUser, min_role: str = "viewer") -> str:
    """Enforce server-side project ownership & RBAC. Raises 404/403 on unauthorized access."""
    rank = {"viewer": 1, "editor": 2, "owner": 3}
    with get_conn() as conn:
        exists = conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not exists:
        raise HTTPException(status_code=404, detail=f"Project '{project_id}' not found.")
    role = get_project_role(project_id, user.id)
    if not role or rank.get(role, 0) < rank.get(min_role, 1):
        raise HTTPException(
            status_code=403,
            detail=f"Forbidden: '{min_role}' access required on project '{project_id}'.",
        )
    return role
