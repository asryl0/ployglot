"""Authentication API endpoints (register, login, logout, me)."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field

from app.auth.security import (
    _DUMMY_PASSWORD_HASH,
    AuthenticatedUser,
    _extract_bearer,
    create_session_token,
    hash_password,
    require_current_user,
    verify_password,
)
from app.db.database import get_conn
from app.logging_config import audit_log
from app.security.hardening import (
    check_login_lockout,
    clear_failed_logins,
    hash_session_token,
    record_failed_login,
    validate_password_strength,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=2, max_length=40, pattern=r"^[A-Za-z0-9_.\-]+$")
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    username_or_email: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class AuthResponse(BaseModel):
    user: AuthenticatedUser
    token: str
    expires_at: str


@router.post("/register", response_model=AuthResponse)
async def register(req: RegisterRequest) -> AuthResponse:
    pw_err = validate_password_strength(req.password)
    if pw_err:
        raise HTTPException(status_code=400, detail=pw_err)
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
        try:
            conn.execute(
                "INSERT INTO users (id, username, email, password_hash, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, uname_norm, email_norm, pw_hash, now),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="Username or email is already registered.") from exc

    token, expires_at = create_session_token(user_id)
    audit_log("user_registered", user_id=user_id, username=uname_norm)
    return AuthResponse(
        user=AuthenticatedUser(id=user_id, username=uname_norm, email=email_norm),
        token=token,
        expires_at=expires_at,
    )


@router.post("/login", response_model=AuthResponse)
async def login(req: LoginRequest, request: Request) -> AuthResponse:
    ident = req.username_or_email.strip().lower()
    client_ip = request.client.host if request.client else "unknown"

    locked_sec = check_login_lockout(ident, client_ip)
    if locked_sec:
        raise HTTPException(
            status_code=429,
            detail=f"Too many failed login attempts. Account locked for {locked_sec}s.",
        )

    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, username, email, password_hash FROM users WHERE lower(username) = ? OR lower(email) = ?",
            (ident, ident),
        ).fetchone()

    # Constant-time verify even for unknown accounts to block username-enumeration timing attacks
    if not row:
        verify_password(req.password, _DUMMY_PASSWORD_HASH)
        locked = record_failed_login(ident, client_ip)
        if locked:
            raise HTTPException(status_code=429, detail=f"Too many failed login attempts. Locked for {locked}s.")
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    if not verify_password(req.password, row["password_hash"]):
        locked = record_failed_login(ident, client_ip)
        if locked:
            raise HTTPException(status_code=429, detail=f"Too many failed login attempts. Locked for {locked}s.")
        raise HTTPException(status_code=401, detail="Invalid credentials.")

    clear_failed_logins(ident, client_ip)
    token, expires_at = create_session_token(row["id"])
    audit_log("user_logged_in", user_id=row["id"], client_ip=client_ip)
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
            conn.execute("DELETE FROM sessions WHERE token = ?", (hash_session_token(token),))
    return {"status": "logged_out"}


@router.get("/me", response_model=AuthenticatedUser)
async def me(user: AuthenticatedUser = Depends(require_current_user)) -> AuthenticatedUser:
    return user
