"""Phase 2 Evidence Reports & Phase 3 Autonomous Debugging Loop API endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from app.ai.autonomous import AutonomousDebugRequest, AutonomousDebugResponse, run_autonomous_debug_loop
from app.ai.reports import (
    generate_evidence_report,
    get_debug_report,
    persist_debug_report,
    render_report_markdown,
)
from app.auth.security import (
    AuthenticatedUser,
    assert_project_access,
    get_project_role,
    require_current_user,
)
from app.db.database import get_conn
from app.entitlements.service import consume_daily_credit, refund_daily_credit, subject_for_user
from app.models.debug import VerificationTestCase
from app.models.reports import AutonomousErrorClass, DebuggingSessionReport

router = APIRouter(prefix="/api/debug", tags=["reports-and-autonomous"])


def _can_access_report(report: DebuggingSessionReport, user: AuthenticatedUser) -> bool:
    if report.project_id and get_project_role(report.project_id, user.id) is not None:
        return True
    return report.evidence.execution_config.get("created_by") == user.id


class GenerateReportRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    filename: str = "main.py"
    source_revision_id: str = "rev_rep"
    project_id: Optional[str] = None
    test_cases: list[VerificationTestCase] = Field(default_factory=list)
    timeout_sec: float = Field(default=5.0, ge=0.5, le=20.0)


@router.post("/reports/generate", response_model=DebuggingSessionReport)
async def create_evidence_report(
    req: GenerateReportRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> DebuggingSessionReport:
    if req.project_id:
        assert_project_access(req.project_id, user, min_role="viewer")
    rep = await generate_evidence_report(
        language_id=req.language_id,
        source_code=req.source_code,
        filename=req.filename,
        source_revision_id=req.source_revision_id,
        test_cases=req.test_cases,
        project_id=req.project_id,
        timeout_sec=req.timeout_sec,
    )
    rep.evidence.execution_config["created_by"] = user.id
    persist_debug_report(rep)
    return rep


@router.get("/reports")
async def get_reports_list(
    limit: int = 30,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    cap = min(limit, 100)
    if cap <= 0:
        return {"reports": []}
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT session_id, project_id, language_id, overall_status, report_json, created_at "
            "FROM debug_reports ORDER BY created_at DESC"
        ).fetchall()
    visible: list[dict] = []
    for row in rows:
        rep = DebuggingSessionReport.model_validate_json(row["report_json"])
        if _can_access_report(rep, user):
            visible.append(
                {
                    "session_id": row["session_id"],
                    "project_id": row["project_id"],
                    "language_id": row["language_id"],
                    "overall_status": row["overall_status"],
                    "created_at": row["created_at"],
                }
            )
            if len(visible) >= cap:
                break
    return {"reports": visible}


@router.get("/reports/{session_id}", response_model=DebuggingSessionReport)
async def fetch_report(
    session_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> DebuggingSessionReport:
    rep = get_debug_report(session_id)
    if not rep:
        raise HTTPException(status_code=404, detail=f"Debugging report '{session_id}' not found.")
    if not _can_access_report(rep, user):
        raise HTTPException(status_code=403, detail="Forbidden: you do not have access to this debugging report.")
    return rep


@router.get("/reports/{session_id}/markdown", response_class=PlainTextResponse)
async def fetch_report_markdown(
    session_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> str:
    rep = get_debug_report(session_id)
    if not rep:
        raise HTTPException(status_code=404, detail=f"Debugging report '{session_id}' not found.")
    if not _can_access_report(rep, user):
        raise HTTPException(status_code=403, detail="Forbidden: you do not have access to this debugging report.")
    return render_report_markdown(rep)


@router.post("/autonomous", response_model=AutonomousDebugResponse)
async def autonomous_debug(
    req: AutonomousDebugRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> AutonomousDebugResponse:
    if req.project_id:
        assert_project_access(req.project_id, user, min_role="viewer")
    subj = subject_for_user(user.id)
    ref_id = f"auto_{req.source_revision_id}"
    consume_daily_credit(subj, "ai_debug_daily", reference_id=ref_id, reason="autonomous_debug")
    try:
        resp = await run_autonomous_debug_loop(req)
    except Exception:
        refund_daily_credit(subj, "ai_debug_daily", reference_id=ref_id, reason="INFRASTRUCTURE_ERROR")
        raise
    if resp.error_class in (AutonomousErrorClass.INFRASTRUCTURE_ERROR, AutonomousErrorClass.AI_PROVIDER_ERROR):
        refund_daily_credit(subj, "ai_debug_daily", reference_id=ref_id, reason=resp.error_class.value)
    resp.report.evidence.execution_config["created_by"] = user.id
    persist_debug_report(resp.report)
    return resp
