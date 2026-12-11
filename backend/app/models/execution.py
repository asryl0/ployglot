"""Execution engine request/response models."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.models.common import ErrorCategory, StructuredError


class JobState(str, Enum):
    QUEUED = "QUEUED"
    VALIDATING = "VALIDATING"
    COMPILING = "COMPILING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    CANCELLED = "CANCELLED"


class TraceMode(str, Enum):
    RUNTIME_OBSERVED = "RUNTIME_OBSERVED"
    INFERRED_EXECUTION = "INFERRED_EXECUTION"
    STATIC_ANALYSIS = "STATIC_ANALYSIS"


class TraceEvent(BaseModel):
    step: int
    event_type: str  # line | call | return | exception | halt
    line: int
    function_name: str = "<module>"
    locals_preview: dict[str, str] = Field(default_factory=dict)


class SqlStatementResult(BaseModel):
    statement_index: int
    statement: str
    statement_type: str
    columns: list[str] = Field(default_factory=list)
    rows: list[list[Any]] = Field(default_factory=list)
    row_count: int = 0
    rows_affected: int = 0
    error: Optional[str] = None


class ExecuteSubmitRequest(BaseModel):
    language_id: str = Field(..., min_length=1, max_length=32)
    source_code: str = Field(..., max_length=262144)
    filename: Optional[str] = Field(default=None, max_length=128)
    source_revision_id: str = Field(..., min_length=1, max_length=128)
    stdin: str = Field(default="", max_length=65536)
    timeout_sec: Optional[float] = Field(default=None, ge=0.5, le=30.0)
    enable_trace: bool = True


class ExecuteSubmitResponse(BaseModel):
    job_id: str
    source_revision_id: str
    language_id: str
    status: JobState
    submitted_at: datetime


class JobStatusResponse(BaseModel):
    job_id: str
    source_revision_id: str
    language_id: str
    status: JobState
    compilation_status: Optional[str] = None
    runtime_status: Optional[str] = None
    submitted_at: datetime
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class ExecutionResultResponse(BaseModel):
    job_id: str
    source_revision_id: str
    language_id: str
    filename: str
    status: JobState
    compilation_status: str  # NOT_REQUIRED | SUCCEEDED | FAILED | SKIPPED
    runtime_status: str  # SUCCEEDED | FAILED | TIMED_OUT | SKIPPED
    compile_stdout: str = ""
    compile_stderr: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    duration_ms: float = 0.0
    compile_duration_ms: float = 0.0
    output_truncated: bool = False
    sandbox_mode: str = "restricted_process"
    error_category: Optional[ErrorCategory] = None
    error: Optional[StructuredError] = None
    sql_results: Optional[list[SqlStatementResult]] = None
    sql_dialect: Optional[str] = None
    trace_mode: TraceMode = TraceMode.STATIC_ANALYSIS
    trace_events: list[TraceEvent] = Field(default_factory=list)
    executed_lines: list[int] = Field(default_factory=list)
    error_lines: list[int] = Field(default_factory=list)
    stopped_lines: list[int] = Field(default_factory=list)
    submitted_at: datetime
    completed_at: Optional[datetime] = None
