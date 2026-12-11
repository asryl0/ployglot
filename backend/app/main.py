"""CODEPILOT FastAPI Application Entrypoint."""

from __future__ import annotations

import time
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api import (
    auth,
    cross_file,
    debug,
    debugger,
    execute,
    files,
    flowchart,
    health,
    intelligence,
    languages,
    profiler,
    projects,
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
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def request_telemetry_middleware(request: Request, call_next):
    req_id = f"req_{uuid.uuid4().hex[:10]}"
    start = time.perf_counter()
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
    return response

app.include_router(health.router)
app.include_router(languages.router)
app.include_router(files.router)
app.include_router(execute.router)
app.include_router(intelligence.router)
app.include_router(debug.router)
app.include_router(flowchart.router)
app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(cross_file.router)
app.include_router(debugger.router)
app.include_router(profiler.router)
