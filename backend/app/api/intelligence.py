"""Code intelligence & language detection endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from app.intelligence.detector import detect_language
from app.intelligence.explainer import build_how_i_read_report
from app.models.intelligence import (
    IntelligenceAnalyzeRequest,
    IntelligenceAnalyzeResponse,
    LanguageDetectionResult,
)

router = APIRouter(prefix="/api/intelligence", tags=["intelligence"])


@router.post("/detect", response_model=LanguageDetectionResult)
async def detect_code_language(req: IntelligenceAnalyzeRequest) -> LanguageDetectionResult:
    return detect_language(req.source_code, req.language_id, req.filename)


@router.post("/analyze", response_model=IntelligenceAnalyzeResponse)
async def analyze_code(req: IntelligenceAnalyzeRequest) -> IntelligenceAnalyzeResponse:
    return build_how_i_read_report(
        language_id=req.language_id,
        source_code=req.source_code,
        source_revision_id=req.source_revision_id,
        filename=req.filename,
    )
