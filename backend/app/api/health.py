"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.ai.provider import active_ai_provider_name, is_external_ai_configured
from app.execution.manager import execution_manager
from app.execution.sandbox import is_docker_daemon_available, resolve_active_sandbox_mode
from app.models.languages import AvailabilityStatus
from app.registry.languages import language_registry

router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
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
