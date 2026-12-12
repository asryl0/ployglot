"""AI debugging and verified auto-correction endpoints."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from app.ai.corrector import propose_correction, verify_correction
from app.ai.debugger import analyze_debug
from app.ai.provider import is_external_ai_configured
from app.entitlements.service import (
    EntitlementSubject,
    consume_daily_credit,
    refund_daily_credit,
    resolve_entitlement_subject,
)
from app.models.debug import (
    DebugAnalyzeRequest,
    DebugAnalyzeResponse,
    DebugCorrectRequest,
    DebugCorrectResponse,
    DebugVerifyRequest,
    DebugVerifyResponse,
)

router = APIRouter(prefix="/api/debug", tags=["debug"])
ai_router = APIRouter(prefix="/api/ai", tags=["ai-aliases"])


@router.post("/analyze", response_model=DebugAnalyzeResponse)
@ai_router.post("/debug", response_model=DebugAnalyzeResponse)
async def debug_analyze(
    req: DebugAnalyzeRequest,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> DebugAnalyzeResponse:
    ref_id = f"dbg_{uuid.uuid4().hex[:10]}"
    consume_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="ai_debug")
    try:
        res = await analyze_debug(req)
    except Exception:
        refund_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="AI_SERVICE_ERROR")
        raise
    if is_external_ai_configured() and res.provider_used == "deterministic-evidence-analyzer":
        refund_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="AI_SERVICE_ERROR")
    return res


@router.post("/correct", response_model=DebugCorrectResponse)
@ai_router.post("/autocorrect", response_model=DebugCorrectResponse)
async def debug_correct(
    req: DebugCorrectRequest,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> DebugCorrectResponse:
    ref_id = f"cor_{uuid.uuid4().hex[:10]}"
    consume_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="ai_autocorrect")
    try:
        res = await propose_correction(req)
    except Exception:
        refund_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="AI_SERVICE_ERROR")
        raise
    if is_external_ai_configured() and res.provider_used == "deterministic-evidence-analyzer":
        refund_daily_credit(subject, "ai_debug_daily", reference_id=ref_id, reason="AI_SERVICE_ERROR")
    return res


@router.post("/verify", response_model=DebugVerifyResponse)
async def debug_verify(req: DebugVerifyRequest) -> DebugVerifyResponse:
    return await verify_correction(req)
