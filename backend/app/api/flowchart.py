"""Funny Visual Flowchart endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.entitlements.service import EntitlementSubject, consume_daily_credit, resolve_entitlement_subject
from app.flowchart.generator import generate_flowchart, get_flowchart_by_id
from app.models.flowchart import FlowchartGenerateRequest, FlowchartGenerateResponse

router = APIRouter(prefix="/api/flowchart", tags=["flowchart"])


@router.post("/generate", response_model=FlowchartGenerateResponse)
async def create_flowchart(
    req: FlowchartGenerateRequest,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> FlowchartGenerateResponse:
    consume_daily_credit(subject, "flowcharts_daily", reference_id=req.source_revision_id, reason="flowchart_generate")
    return generate_flowchart(req)


@router.get("/{analysis_id}", response_model=FlowchartGenerateResponse)
async def fetch_flowchart(analysis_id: str) -> FlowchartGenerateResponse:
    fc = get_flowchart_by_id(analysis_id)
    if not fc:
        raise HTTPException(status_code=404, detail=f"Flowchart analysis '{analysis_id}' not found.")
    return fc
