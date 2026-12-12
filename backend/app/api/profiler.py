"""Performance profiling and before/after benchmark API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.auth.security import AuthenticatedUser, require_current_user
from app.profiler.service import compare_performance, profile_code

router = APIRouter(prefix="/api/profiler", tags=["profiler"])


class ProfileRequest(BaseModel):
    language_id: str = "python"
    source_code: str = Field(..., max_length=262144)
    filename: str = "main.py"
    source_revision_id: str = "rev_prof"
    stdin: str = ""
    timeout_sec: float = Field(default=10.0, ge=0.5, le=30.0)


class ProfileCompareRequest(BaseModel):
    language_id: str = "python"
    original_source: str = Field(..., max_length=262144)
    optimized_source: str = Field(..., max_length=262144)
    filename: str = "main.py"
    stdin: str = ""


@router.post("/run")
async def run_profile(
    req: ProfileRequest,
    _: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    return await profile_code(
        language_id=req.language_id,
        source_code=req.source_code,
        filename=req.filename,
        source_revision_id=req.source_revision_id,
        stdin=req.stdin,
        timeout_sec=req.timeout_sec,
    )


@router.post("/compare")
async def run_profile_compare(
    req: ProfileCompareRequest,
    _: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    return await compare_performance(
        language_id=req.language_id,
        original_source=req.original_source,
        optimized_source=req.optimized_source,
        filename=req.filename,
        stdin=req.stdin,
    )
