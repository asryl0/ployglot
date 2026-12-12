"""Execution engine endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from app.auth.security import AuthenticatedUser, require_current_user
from app.entitlements.service import consume_daily_credit, refund_daily_credit, subject_for_user
from app.execution.manager import execution_manager
from app.models.common import ErrorCategory
from app.models.execution import (
    ExecuteSubmitRequest,
    ExecuteSubmitResponse,
    ExecutionResultResponse,
    JobStatusResponse,
)

router = APIRouter(prefix="/api/execute", tags=["execution"])


@router.post("", response_model=ExecuteSubmitResponse)
@router.post("/submit", response_model=ExecuteSubmitResponse)
async def submit_execution(
    req: ExecuteSubmitRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> ExecuteSubmitResponse:
    subj = subject_for_user(user.id)
    consume_daily_credit(subj, "executions_daily", reference_id=req.source_revision_id, reason="execute_submit")
    try:
        job = await execution_manager.submit(req)
    except Exception:
        refund_daily_credit(subj, "executions_daily", reference_id=f"submit_err_{req.source_revision_id}", reason="INFRASTRUCTURE_ERROR")
        raise
    return ExecuteSubmitResponse(
        job_id=job.job_id,
        source_revision_id=job.source_revision_id,
        language_id=job.language_id,
        status=job.status,
        submitted_at=job.submitted_at,
    )


@router.get("/{job_id}/status", response_model=JobStatusResponse)
async def get_execution_status(
    job_id: str,
    _: AuthenticatedUser = Depends(require_current_user),
) -> JobStatusResponse:
    status = execution_manager.get_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    return status


@router.get("/{job_id}/result", response_model=ExecutionResultResponse)
async def get_execution_result(
    job_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> ExecutionResultResponse:
    result = execution_manager.get_job(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    if result.error_category == ErrorCategory.INFRASTRUCTURE_ERROR:
        refund_daily_credit(
            subject_for_user(user.id),
            "executions_daily",
            reference_id=f"job:{job_id}",
            reason="INFRASTRUCTURE_ERROR",
        )
    return result


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
async def cancel_execution(
    job_id: str,
    _: AuthenticatedUser = Depends(require_current_user),
) -> JobStatusResponse:
    job = execution_manager.cancel_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    status = execution_manager.get_status(job_id)
    assert status is not None
    return status
