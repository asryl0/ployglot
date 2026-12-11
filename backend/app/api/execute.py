"""Execution engine endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from app.execution.manager import execution_manager
from app.models.execution import (
    ExecuteSubmitRequest,
    ExecuteSubmitResponse,
    ExecutionResultResponse,
    JobStatusResponse,
)

router = APIRouter(prefix="/api/execute", tags=["execution"])


@router.post("/submit", response_model=ExecuteSubmitResponse)
async def submit_execution(req: ExecuteSubmitRequest) -> ExecuteSubmitResponse:
    job = await execution_manager.submit(req)
    return ExecuteSubmitResponse(
        job_id=job.job_id,
        source_revision_id=job.source_revision_id,
        language_id=job.language_id,
        status=job.status,
        submitted_at=job.submitted_at,
    )


@router.get("/{job_id}/status", response_model=JobStatusResponse)
async def get_execution_status(job_id: str) -> JobStatusResponse:
    status = execution_manager.get_status(job_id)
    if not status:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    return status


@router.get("/{job_id}/result", response_model=ExecutionResultResponse)
async def get_execution_result(job_id: str) -> ExecutionResultResponse:
    result = execution_manager.get_job(job_id)
    if not result:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    return result


@router.post("/{job_id}/cancel", response_model=JobStatusResponse)
async def cancel_execution(job_id: str) -> JobStatusResponse:
    job = execution_manager.cancel_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail=f"Execution job '{job_id}' not found.")
    status = execution_manager.get_status(job_id)
    assert status is not None
    return status
