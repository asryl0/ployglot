"""CODEPILOT FastAPI Application Entrypoint."""

from __future__ import annotations

import os
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    auth,
    challenges,
    collab_ws,
    cross_file,
    debug,
    debugger,
    entitlements,
    execute,
    files,
    flowchart,
    health,
    intelligence,
    languages,
    profiler,
    projects,
    reports,
    share,
    tools,
)
from app.config import settings
from app.db.database import init_db
from app.logging_config import audit_log
from app.models.common import ErrorCategory, StructuredError
from app.registry.languages import language_registry


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    language_registry.verify_all()
    audit_log("codepilot_backend_started", env=settings.codepilot_env)
    yield
    audit_log("codepilot_backend_stopped")


app = FastAPI(
    title="CODEPILOT API",
    version="1.1.0",
    description=(
        "Multi-Language AI Programming IDE, Isolated Execution Engine, "
        "Grounded Debugging Engine, Verified Auto-Correction, and Synchronized Funny Visual Flowchart API."
    ),
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
)


_RATE_BUCKETS: dict[str, deque[float]] = defaultdict(deque)
_RATE_LIMITED_PREFIXES = ("/api/execute/submit", "/api/debug/", "/api/auth/", "/api/profiler/")
MAX_REQUEST_BODY_BYTES = 12 * 1024 * 1024  # 12 MB hard anti-DoS cap


@app.middleware("http")
async def request_telemetry_middleware(request: Request, call_next):
    req_id = f"req_{uuid.uuid4().hex[:10]}"
    start = time.perf_counter()

    # Anti-DoS payload size cap before parsing body
    cl_header = request.headers.get("content-length")
    if cl_header and cl_header.isdigit() and int(cl_header) > MAX_REQUEST_BODY_BYTES:
        return JSONResponse(
            status_code=413,
            content=StructuredError(
                category=ErrorCategory.VALIDATION_ERROR,
                message=f"Payload exceeds maximum allowed size ({MAX_REQUEST_BODY_BYTES} bytes).",
                recovery_guidance="Reduce upload or source payload size.",
                details={"request_id": req_id},
            ).model_dump(),
        )

    limit_per_min = int(os.environ.get("CODEPILOT_RATE_LIMIT_PER_MIN", "120"))
    if limit_per_min > 0 and any(request.url.path.startswith(p) for p in _RATE_LIMITED_PREFIXES):
        client_ip = request.client.host if request.client else "unknown"
        now_m = time.monotonic()
        for ip in list(_RATE_BUCKETS.keys()):
            b = _RATE_BUCKETS[ip]
            while b and (now_m - b[0]) > 60.0:
                b.popleft()
            if not b:
                _RATE_BUCKETS.pop(ip, None)
        bucket = _RATE_BUCKETS[client_ip]
        if len(bucket) >= limit_per_min:
            return JSONResponse(
                status_code=429,
                content=StructuredError(
                    category=ErrorCategory.RESOURCE_LIMIT_ERROR,
                    message=f"Rate limit exceeded ({limit_per_min} requests/minute).",
                    recovery_guidance="Wait briefly before submitting additional execution or AI requests.",
                    details={"request_id": req_id},
                ).model_dump(),
            )
        bucket.append(now_m)

    try:
        response = await call_next(request)
    except Exception as exc:
        audit_log("unhandled_api_error", request_id=req_id, path=request.url.path, error=str(exc))
        err = StructuredError(
            category=ErrorCategory.INFRASTRUCTURE_ERROR,
            message="An unexpected internal server error occurred.",
            recovery_guidance="Retry the request or inspect server logs with the request ID.",
            details={"request_id": req_id},
        )
        return JSONResponse(status_code=500, content=err.model_dump())

    elapsed_ms = round((time.perf_counter() - start) * 1000.0, 2)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Process-Time-Ms"] = str(elapsed_ms)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=(), payment=()"
    if request.url.path.startswith("/api/"):
        response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"
    if request.url.path.startswith(("/api/auth/", "/api/projects/")):
        response.headers["Cache-Control"] = "no-store"
    return response

app.include_router(health.router)
app.include_router(languages.router)
app.include_router(files.router)
app.include_router(execute.router)
app.include_router(intelligence.router)
app.include_router(debug.router)
app.include_router(debug.ai_router)
app.include_router(flowchart.router)
app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(collab_ws.router)
app.include_router(cross_file.router)
app.include_router(debugger.router)
app.include_router(profiler.router)
app.include_router(reports.router)
app.include_router(share.router)
app.include_router(tools.router)
app.include_router(challenges.router)
app.include_router(entitlements.router)
