"""Cyber-hardening controls: SQLite-backed brute-force lockout, token hashing, and password policy."""

from __future__ import annotations

import hashlib
import re
import time
from typing import Optional

from app.db.database import get_conn
from app.logging_config import audit_log

MAX_FAILED_ATTEMPTS = 5
FAIL_WINDOW_SEC = 600.0  # 10 minutes
LOCKOUT_DURATION_SEC = 300.0  # 5 minutes
MAX_LOCKOUT_ENTRIES = 10_000


def hash_session_token(raw_token: str) -> str:
    """Hash Bearer tokens with SHA-256 before storing/querying in SQLite so DB dumps cannot hijack sessions."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


_COMMON_PASSWORDS = frozenset({
    "password123",
    "password1234",
    "password1!",
    "passw0rd12",
    "qwerty1234",
    "admin12345",
    "letmein123",
    "welcome123",
    "changeme12",
    "iloveyou12",
    "abc1234567",
    "1234567890",
    "123456789a",
})


def validate_password_strength(password: str) -> Optional[str]:
    """Return error message if password is too weak, else None."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Z]", password):
        return "Password must contain at least one uppercase letter."
    if not re.search(r"[a-z]", password):
        return "Password must contain at least one lowercase letter."
    if not re.search(r"\d", password):
        return "Password must contain at least one digit."
    if not re.search(r"[^A-Za-z0-9]", password):
        return "Password must contain at least one special character."
    if password.lower() in _COMMON_PASSWORDS:
        return "Password is too common; choose a stronger password."
    if len(set(password)) < 4:
        return "Password is too repetitive; choose a stronger password."
    return None


def _lock_key(identifier: str, client_ip: str) -> str:
    return f"{identifier.strip().lower()}|{client_ip}"


def _cleanup_expired_lockouts(conn, now: float) -> None:
    conn.execute(
        "DELETE FROM login_lockouts "
        "WHERE (locked_until_ts > 0 AND locked_until_ts <= ?) "
        "OR (locked_until_ts = 0 AND first_fail_ts < ?)",
        (now, now - FAIL_WINDOW_SEC),
    )
    conn.execute(
        "DELETE FROM login_lockouts WHERE lock_key IN ("
        "SELECT lock_key FROM login_lockouts ORDER BY first_fail_ts DESC LIMIT -1 OFFSET ?"
        ")",
        (MAX_LOCKOUT_ENTRIES,),
    )


def check_login_lockout(identifier: str, client_ip: str) -> Optional[int]:
    """Check SQLite-persisted lockout (shared across workers and survives restarts)."""
    key = _lock_key(identifier, client_ip)
    now = time.time()
    with get_conn() as conn:
        _cleanup_expired_lockouts(conn, now)
        row = conn.execute("SELECT locked_until_ts FROM login_lockouts WHERE lock_key = ?", (key,)).fetchone()
        if not row:
            return None
        if row["locked_until_ts"] > now:
            return int(row["locked_until_ts"] - now) + 1
    return None


def record_failed_login(identifier: str, client_ip: str) -> Optional[int]:
    """Record a failed login in SQLite; returns lockout seconds if threshold exceeded."""
    key = _lock_key(identifier, client_ip)
    now = time.time()
    with get_conn() as conn:
        _cleanup_expired_lockouts(conn, now)
        row = conn.execute(
            "SELECT fail_count, first_fail_ts, locked_until_ts FROM login_lockouts WHERE lock_key = ?", (key,)
        ).fetchone()
        if not row or (now - row["first_fail_ts"]) > FAIL_WINDOW_SEC:
            fail_count = 1
            first_ts = now
        else:
            fail_count = row["fail_count"] + 1
            first_ts = row["first_fail_ts"]

        if fail_count >= MAX_FAILED_ATTEMPTS:
            locked_until = now + LOCKOUT_DURATION_SEC
            conn.execute(
                "INSERT OR REPLACE INTO login_lockouts (lock_key, fail_count, first_fail_ts, locked_until_ts) VALUES (?, ?, ?, ?)",
                (key, 0, now, locked_until),
            )
            audit_log("security_brute_force_lockout", identifier=identifier.strip().lower(), client_ip=client_ip, lockout_sec=LOCKOUT_DURATION_SEC)
            return int(LOCKOUT_DURATION_SEC)

        conn.execute(
            "INSERT OR REPLACE INTO login_lockouts (lock_key, fail_count, first_fail_ts, locked_until_ts) VALUES (?, ?, ?, ?)",
            (key, fail_count, first_ts, 0.0),
        )
    return None


def clear_failed_logins(identifier: str, client_ip: str) -> None:
    key = _lock_key(identifier, client_ip)
    with get_conn() as conn:
        conn.execute("DELETE FROM login_lockouts WHERE lock_key = ?", (key,))


def reset_security_state_for_tests() -> None:
    try:
        with get_conn() as conn:
            conn.execute("DELETE FROM login_lockouts")
    except Exception:
        pass
