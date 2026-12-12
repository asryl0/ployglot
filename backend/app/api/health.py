"""Health & readiness endpoints (/api/health, /health/live, /health/ready)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.ai.provider import active_ai_provider_name, is_external_ai_configured
from app.db.database import get_conn
from app.execution.manager import execution_manager
from app.execution.sandbox import is_docker_daemon_available, resolve_active_sandbox_mode
from app.models.languages import AvailabilityStatus
from app.registry.languages import language_registry

router = APIRouter(tags=["health"])


@router.get("/health/live")
async def health_live() -> dict:
    return {"status": "alive", "service": "CODEPILOT"}


@router.get("/health/ready")
async def health_ready() -> dict:
    db_ok = False
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1").fetchone()
        db_ok = True
    except Exception:
        db_ok = False

    specs = language_registry.all_specs()
    avail = [s.id for s in specs if s.availability == AvailabilityStatus.AVAILABLE]
    if not db_ok or not avail:
        raise HTTPException(status_code=503, detail={"ready": False, "db_ok": db_ok, "available_languages": len(avail)})

    return {
        "ready": True,
        "db_ok": db_ok,
        "sandbox_mode": resolve_active_sandbox_mode(),
        "active_jobs": execution_manager.active_job_count(),
        "available_languages_count": len(avail),
    }


@router.get("/api/security/posture")
async def security_posture() -> dict:
    """Non-sensitive summary of active backend defensive security controls."""
    sandbox_mode = resolve_active_sandbox_mode()
    return {
        "sandbox_mode": sandbox_mode,
        "docker_isolation_active": sandbox_mode == "docker",
        "controls": {
            "session_tokens_hashed_at_rest": "SHA-256",
            "password_hashing": "PBKDF2-HMAC-SHA256 (120,000 iterations + per-user random salt)",
            "timing_attack_mitigation": "Constant-time dummy PBKDF2 verify on unknown usernames",
            "brute_force_lockout": "5 failed logins / 10m -> 5m lockout (429)",
            "pre_flight_sandbox_escape_guard": "Active for Python, JS, TS, C, C++, Bash",
            "sql_sandbox_guard": "Isolated per-job temp SQLite DB + ATTACH/LOAD_EXTENSION blocked + progress step cap",
            "upload_security": "Path-traversal, symlink, binary, 50x zip-bomb ratio, and 10MB cap enforced",
            "request_body_cap_bytes": 12 * 1024 * 1024,
            "owasp_headers": ["X-Content-Type-Options", "X-Frame-Options", "Referrer-Policy", "Permissions-Policy", "CSP", "Cache-Control: no-store"],
            "secret_scrubbing": "Active on persisted debugging evidence reports",
        },
    }


@router.get("/api/health")
async def get_health() -> dict:
    specs = language_registry.all_specs()
    avail = [s.id for s in specs if s.availability == AvailabilityStatus.AVAILABLE]
    unavail = [s.id for s in specs if s.availability != AvailabilityStatus.AVAILABLE]
    sandbox_mode = resolve_active_sandbox_mode()
    docker_ok = is_docker_daemon_available()
    return {
        "status": "ok",
        "service": "CODEPILOT",
        "sandbox_mode": sandbox_mode,
        "docker_daemon_available": docker_ok,
        "sandbox_warning": (
            None
            if sandbox_mode == "docker"
            else "Docker daemon is not running; using restricted subprocess isolation with per-job temp directories, env sanitization, timeouts, and output caps."
        ),
        "active_jobs": execution_manager.active_job_count(),
        "ai_provider": active_ai_provider_name(),
        "external_ai_configured": is_external_ai_configured(),
        "languages_available": avail,
        "languages_unavailable": unavail,
    }
