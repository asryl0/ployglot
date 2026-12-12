"""Backend-authoritative Entitlement Plans & Quota Matrix."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Optional

PlanTier = Literal["free", "pro"]
QuotaResource = Literal["active_files", "ai_debug_daily", "executions_daily", "flowcharts_daily"]


@dataclass(frozen=True)
class EntitlementPlanSpec:
    plan: PlanTier
    display_name: str
    max_active_files: int
    max_file_size_bytes: int
    ai_debug_daily: int
    executions_daily: int
    flowcharts_daily: Optional[int]  # None = unlimited
    burst_rpm: int


ENTITLEMENT_PLANS: dict[PlanTier, EntitlementPlanSpec] = {
    "free": EntitlementPlanSpec(
        plan="free",
        display_name="Free",
        max_active_files=5,
        max_file_size_bytes=256 * 1024,  # 256 KB
        ai_debug_daily=10,
        executions_daily=30,
        flowcharts_daily=10,
        burst_rpm=10,
    ),
    "pro": EntitlementPlanSpec(
        plan="pro",
        display_name="Pro",
        max_active_files=500,  # Unlimited (soft cap 500)
        max_file_size_bytes=5 * 1024 * 1024,  # 5 MB
        ai_debug_daily=250,
        executions_daily=500,
        flowcharts_daily=None,  # Unlimited
        burst_rpm=60,
    ),
}


def get_plan_spec(plan: str) -> EntitlementPlanSpec:
    normalized = (plan or "free").strip().lower()
    if normalized == "pro":
        return ENTITLEMENT_PLANS["pro"]
    return ENTITLEMENT_PLANS["free"]


def compute_quota_status(used: int, limit: Optional[int]) -> Literal["healthy", "warning", "exhausted"]:
    if limit is None:
        return "healthy"
    if limit <= 0 or used >= limit:
        return "exhausted"
    if (used * 100.0) / limit > 60.0:
        return "warning"
    return "healthy"
