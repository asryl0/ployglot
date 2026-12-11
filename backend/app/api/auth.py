"""Authentication API endpoints (register, login, logout, me)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field

from app.auth.security import (
    AuthenticatedUser,
    _extract_bearer,
    create_session_token,
    hash_password,
    require_current_user,
    verify_password,
)
from app.db.database import get_conn
from app.logging_config import audit_log

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.\-]+$")
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class AuthResponse(BaseModel):
    user: AuthenticatedUser
    token: str
    expires_at: str


@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest) -> AuthResponse:
    user_id = f"usr_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    pw_hash = hash_password(req.password)
    email_norm = req.email.strip().lower()
    uname_norm = req.username.strip()

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT 1 FROM users WHERE lower(username) = lower(?) OR lower(email) = ?",
            (uname_norm, email_norm),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Username or email is already registered.")
        conn.execute(
            "INSERT INTO users (id, username, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, uname_norm, email_norm, pw_hash, now),
        )

    token, expires_at = create_session_token(user_id)
    audit_log("user_registered", user_id=user_id, username=uname_norm)
    return AuthResponse(
        user=AuthenticatedUser(id=user_id, username=uname_norm, email=email_norm),
        token=token,
        expires_at=expires_at,
    )


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest) -> AuthResponse:
    ident = req.username_or_email.strip().lower()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, password_hash FROM users WHERE lower(username) = ? OR lower(email) = ?",
            (ident, ident),
        ).fetchone()
    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    token, expires_at = create_session_token(row["id"])
    audit_log("user_logged_in", user_id=row["id"])
    return AuthResponse(
        user=AuthenticatedUser(id=row["id"], username=row["username"], email=row["email"]),
        token=token,
        expires_at=expires_at,
    )


@router.post("/logout")
async def logout(authorization: str | None = Header(default=None)) -> dict:
    token = _extract_bearer(authorization)
    if token:
        with get_conn() as conn:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthenticatedUser)
async def me(user: AuthenticatedUser = Depends(require_current_user)) -> AuthenticatedUser:
    return user
