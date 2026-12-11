"""AI debugging and verified auto-correction endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.ai.corrector import propose_correction, verify_correction
from app.ai.debugger import analyze_debug
from app.models.debug import (
    DebugAnalyzeRequest,
    DebugAnalyzeResponse,
    DebugCorrectRequest,
    DebugCorrectResponse,
    DebugVerifyRequest,
    DebugVerifyResponse,
)

router = APIRouter(prefix="/api/debug", tags=["debug"])


@router.post("/analyze", response_model=DebugAnalyzeResponse)
async def debug_analyze(req: DebugAnalyzeRequest) -> DebugAnalyzeResponse:
    return await analyze_debug(req)


@router.post("/correct", response_model=DebugCorrectResponse)
async def debug_correct(req: DebugCorrectRequest) -> DebugCorrectResponse:
    return await propose_correction(req)


@router.post("/verify", response_model=DebugVerifyResponse)
async def debug_verify(req: DebugVerifyRequest) -> DebugVerifyResponse:
    return await verify_correction(req)
