"""Canonical Entitlements & Quota Governance API endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.entitlements.plans import ENTITLEMENT_PLANS
from app.entitlements.service import (
    EntitlementSubject,
    get_entitlements_snapshot,
    resolve_entitlement_subject,
    set_subject_plan,
)

router = APIRouter(prefix="/api/entitlements", tags=["entitlements"])


class PlanUpdateRequest(BaseModel):
    plan: str


@router.get("")
async def get_entitlements(
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> dict:
    return get_entitlements_snapshot(subject)


@router.get("/plans")
async def list_entitlement_plans() -> dict:
    return {
        "plans": {
            tier: {
                "plan": spec.plan,
                "display_name": spec.display_name,
                "max_active_files": spec.max_active_files,
                "max_file_size_bytes": spec.max_file_size_bytes,
                "ai_debug_daily": spec.ai_debug_daily,
                "executions_daily": spec.executions_daily,
                "flowcharts_daily": spec.flowcharts_daily,
                "burst_rpm": spec.burst_rpm,
            }
            for tier, spec in ENTITLEMENT_PLANS.items()
        }
    }


@router.post("/upgrade")
async def upgrade_plan(
    req: PlanUpdateRequest,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> dict:
    target = req.plan.strip().lower()
    if target not in ENTITLEMENT_PLANS:
        raise HTTPException(status_code=400, detail=f"Unsupported plan '{req.plan}'.")
    return set_subject_plan(subject, target)
