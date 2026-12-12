"""Bounded-concurrency async execution job manager with isolated temp dirs and cleanup."""

from __future__ import annotations

import asyncio
import re
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import settings
from app.execution.adapters import ADAPTERS
from app.execution.sandbox import resolve_active_sandbox_mode
from app.logging_config import audit_log
from app.models.common import ErrorCategory, StructuredError
from app.models.execution import (
    ExecuteSubmitRequest,
    ExecutionResultResponse,
    JobState,
    JobStatusResponse,
)
from app.models.languages import AvailabilityStatus
from app.registry.languages import language_registry
from app.security.code_guard import inspect_source_for_sandbox_escape

SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


def sanitize_filename(filename: Optional[str], default_filename: str) -> str:
    if not filename:
        return default_filename
    base = Path(filename).name
    if not base or base in (".", "..") or not SAFE_FILENAME_RE.match(base):
        return default_filename
    return base


MAX_STORED_JOBS = 200


class ExecutionManager:
    """Manages execution job queue, concurrency limits, state transitions, and bounded result storage."""

    def __init__(self, max_concurrency: Optional[int] = None) -> None:
        self._max_concurrency = max_concurrency or settings.codepilot_max_concurrent_jobs
        self._semaphore: Optional[asyncio.Semaphore] = None
        self._sem_loop: Optional[asyncio.AbstractEventLoop] = None
        self._jobs: dict[str, ExecutionResultResponse] = {}
        self._started_at: dict[str, Optional[datetime]] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def _get_semaphore(self) -> asyncio.Semaphore:
        loop = asyncio.get_running_loop()
        if self._semaphore is None or self._sem_loop is not loop:
            self._semaphore = asyncio.Semaphore(self._max_concurrency)
            self._sem_loop = loop
        return self._semaphore

    def _evict_old_jobs(self) -> None:
        """Keep in-memory job store bounded without evicting active jobs."""
        if len(self._jobs) <= MAX_STORED_JOBS:
            return
        terminal = {JobState.COMPLETED, JobState.FAILED, JobState.TIMED_OUT, JobState.CANCELLED}
        for jid in list(self._jobs.keys()):
            if len(self._jobs) <= MAX_STORED_JOBS:
                break
            if self._jobs[jid].status in terminal:
                self._jobs.pop(jid, None)
                self._started_at.pop(jid, None)
                self._tasks.pop(jid, None)

    def cancel_job(self, job_id: str) -> Optional[ExecutionResultResponse]:
        job = self._jobs.get(job_id)
        if not job:
            return None
        if job.status in (JobState.QUEUED, JobState.VALIDATING, JobState.COMPILING, JobState.RUNNING):
            task = self._tasks.get(job_id)
            if task and not task.done():
                task.cancel()
            job.status = JobState.CANCELLED
            job.runtime_status = "CANCELLED"
            job.completed_at = datetime.now(timezone.utc)
            audit_log("execution_job_cancelled", job_id=job_id)
        return job

    def active_job_count(self) -> int:
        return sum(
            1
            for j in self._jobs.values()
            if j.status in (JobState.QUEUED, JobState.VALIDATING, JobState.COMPILING, JobState.RUNNING)
        )

    def get_job(self, job_id: str) -> Optional[ExecutionResultResponse]:
        return self._jobs.get(job_id)

    def get_status(self, job_id: str) -> Optional[JobStatusResponse]:
        job = self._jobs.get(job_id)
        if not job:
            return None
        return JobStatusResponse(
            job_id=job.job_id,
            source_revision_id=job.source_revision_id,
            language_id=job.language_id,
            status=job.status,
            compilation_status=job.compilation_status,
            runtime_status=job.runtime_status,
            submitted_at=job.submitted_at,
            started_at=self._started_at.get(job_id),
            completed_at=job.completed_at,
        )

    async def submit(self, req: ExecuteSubmitRequest) -> ExecutionResultResponse:
        language_registry.verify_all()
        job_id = f"job_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        lang_id = req.language_id.lower()
        spec = language_registry.get(lang_id)

        if not spec:
            res = ExecutionResultResponse(
                job_id=job_id,
                source_revision_id=req.source_revision_id,
                language_id=lang_id,
                filename=req.filename or "unknown",
                status=JobState.FAILED,
                compilation_status="SKIPPED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.VALIDATION_ERROR,
                error=StructuredError(
                    category=ErrorCategory.VALIDATION_ERROR,
                    message=f"Unsupported language ID: '{req.language_id}'.",
                    job_id=job_id,
                    recovery_guidance="Select one of the 12 supported languages from GET /api/languages.",
                ),
                submitted_at=now,
                completed_at=now,
            )
            self._jobs[job_id] = res
            return res

        # Validate filename extension against selected language (never silently switch!)
        safe_name = sanitize_filename(req.filename, spec.default_filename)
        if req.filename:
            ext = Path(safe_name).suffix.lower()
            if ext and ext not in spec.extensions:
                res = ExecutionResultResponse(
                    job_id=job_id,
                    source_revision_id=req.source_revision_id,
                    language_id=lang_id,
                    filename=safe_name,
                    status=JobState.FAILED,
                    compilation_status="SKIPPED",
                    runtime_status="SKIPPED",
                    error_category=ErrorCategory.LANGUAGE_MISMATCH,
                    error=StructuredError(
                        category=ErrorCategory.LANGUAGE_MISMATCH,
                        message=(
                            f"File extension '{ext}' does not match selected language '{spec.display_name}' "
                            f"(expected {', '.join(spec.extensions)})."
                        ),
                        job_id=job_id,
                        recovery_guidance=(
                            f"Either switch the selected language to match '{ext}' or rename the file to use {spec.extensions[0]}."
                        ),
                    ),
                    submitted_at=now,
                    completed_at=now,
                )
                self._jobs[job_id] = res
                audit_log("execution_language_mismatch", job_id=job_id, language_id=lang_id, filename=safe_name)
                return res

        # Check runtime availability honestly (never simulate!)
        if spec.availability != AvailabilityStatus.AVAILABLE:
            res = ExecutionResultResponse(
                job_id=job_id,
                source_revision_id=req.source_revision_id,
                language_id=lang_id,
                filename=safe_name,
                status=JobState.FAILED,
                compilation_status="SKIPPED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message=f"{spec.display_name} runtime ({spec.runtime_name}) is unavailable: {spec.availability_detail}",
                    job_id=job_id,
                    recovery_guidance=f"Install {spec.runtime_name} or start the CODEPILOT Docker sandbox image.",
                ),
                submitted_at=now,
                completed_at=now,
            )
            self._jobs[job_id] = res
            audit_log("execution_runtime_unavailable", job_id=job_id, language_id=lang_id)
            return res

        # Pre-flight sandbox-escape security guard
        violation = inspect_source_for_sandbox_escape(lang_id, req.source_code, resolve_active_sandbox_mode())
        if violation:
            res = ExecutionResultResponse(
                job_id=job_id,
                source_revision_id=req.source_revision_id,
                language_id=lang_id,
                filename=safe_name,
                status=JobState.FAILED,
                compilation_status="SKIPPED",
                runtime_status="SKIPPED",
                stderr=f"Security policy violation: {violation}",
                exit_code=126,
                error_category=ErrorCategory.VALIDATION_ERROR,
                error=StructuredError(
                    category=ErrorCategory.VALIDATION_ERROR,
                    message=f"Blocked by sandbox security policy: {violation}",
                    job_id=job_id,
                    recovery_guidance="Remove host/network/process-spawning calls and operate only on standard inputs and temporary workspace files.",
                ),
                submitted_at=now,
                completed_at=now,
            )
            self._jobs[job_id] = res
            return res

        self._evict_old_jobs()
        job = ExecutionResultResponse(
            job_id=job_id,
            source_revision_id=req.source_revision_id,
            language_id=lang_id,
            filename=safe_name,
            status=JobState.QUEUED,
            compilation_status="PENDING",
            runtime_status="PENDING",
            submitted_at=now,
        )
        self._jobs[job_id] = job
        self._started_at[job_id] = None

        task = asyncio.create_task(self._run_job(job_id, req, safe_name))
        self._tasks[job_id] = task
        return job

    async def execute_and_wait(self, req: ExecuteSubmitRequest) -> ExecutionResultResponse:
        job = await self.submit(req)
        task = self._tasks.get(job.job_id)
        if task:
            await task
        return self._jobs[job.job_id]

    async def _run_job(self, job_id: str, req: ExecuteSubmitRequest, safe_name: str) -> None:
        sem = self._get_semaphore()
        async with sem:
            job = self._jobs[job_id]
            job.status = JobState.VALIDATING
            self._started_at[job_id] = datetime.now(timezone.utc)

            lang_id = req.language_id.lower()
            spec = language_registry.get(lang_id)
            adapter = ADAPTERS.get(lang_id)
            if not spec or not adapter:
                job.status = JobState.FAILED
                job.error_category = ErrorCategory.INFRASTRUCTURE_ERROR
                job.completed_at = datetime.now(timezone.utc)
                return

            timeout_sec = req.timeout_sec or spec.timeout_sec
            compile_timeout_sec = spec.compile_timeout_sec
            workdir = Path(tempfile.mkdtemp(prefix=f"codepilot_{job_id}_"))

            def on_state(new_state: JobState) -> None:
                job.status = new_state

            try:
                adapter_res = await asyncio.to_thread(
                    adapter.execute,
                    req.source_code,
                    safe_name,
                    workdir,
                    req.stdin,
                    timeout_sec,
                    compile_timeout_sec,
                    req.enable_trace,
                    on_state,
                )
                job.status = adapter_res.status
                job.compilation_status = adapter_res.compilation_status
                job.runtime_status = adapter_res.runtime_status
                job.compile_stdout = adapter_res.compile_stdout
                job.compile_stderr = adapter_res.compile_stderr
                job.stdout = adapter_res.stdout
                job.stderr = adapter_res.stderr
                job.exit_code = adapter_res.exit_code
                job.duration_ms = adapter_res.duration_ms
                job.compile_duration_ms = adapter_res.compile_duration_ms
                job.output_truncated = adapter_res.output_truncated
                job.sandbox_mode = adapter_res.sandbox_mode
                job.error_category = adapter_res.error_category
                if adapter_res.error:
                    adapter_res.error.job_id = job_id
                job.error = adapter_res.error
                job.sql_results = adapter_res.sql_results
                job.sql_dialect = adapter_res.sql_dialect
                job.trace_mode = adapter_res.trace_mode
                job.trace_events = adapter_res.trace_events
                job.executed_lines = adapter_res.executed_lines
                job.error_lines = adapter_res.error_lines
                job.stopped_lines = adapter_res.stopped_lines
            except Exception as exc:
                job.status = JobState.FAILED
                job.compilation_status = "FAILED"
                job.runtime_status = "FAILED"
                job.error_category = ErrorCategory.INFRASTRUCTURE_ERROR
                job.error = StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message=f"Unexpected execution infrastructure error: {exc}",
                    job_id=job_id,
                    recovery_guidance="Check backend logs and retry.",
                )
            finally:
                job.completed_at = datetime.now(timezone.utc)
                try:
                    shutil.rmtree(workdir, ignore_errors=True)
                except Exception:
                    pass
                audit_log(
                    "execution_job_finished",
                    job_id=job_id,
                    language_id=lang_id,
                    status=job.status.value,
                    exit_code=job.exit_code,
                    duration_ms=job.duration_ms,
                )


execution_manager = ExecutionManager()
