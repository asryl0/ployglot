"""AI debugging and verified auto-correction models."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class DiagnosticSeverity(str, Enum):
    CONFIRMED_ERROR = "CONFIRMED_ERROR"
    STRONGLY_SUSPECTED = "STRONGLY_SUSPECTED"
    POTENTIAL_RISK = "POTENTIAL_RISK"
    IMPROVEMENT_SUGGESTION = "IMPROVEMENT_SUGGESTION"


class VerificationState(str, Enum):
    PROPOSED = "PROPOSED"
    VALIDATED = "VALIDATED"
    EXECUTED = "EXECUTED"
    TESTED = "TESTED"
    VERIFIED = "VERIFIED"
    UNVERIFIED = "UNVERIFIED"
    FAILED = "FAILED"


class DiagnosticIssue(BaseModel):
    issue_id: str
    title: str
    category: str
    severity: DiagnosticSeverity
    confidence: float = Field(..., ge=0.0, le=1.0)
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    problem_description: str
    why_it_occurs: str
    expected_behavior: str
    suggested_correction: str
    supporting_evidence: list[str] = Field(default_factory=list)
    verification_status: VerificationState = VerificationState.UNVERIFIED


class ExecutionEvidenceInput(BaseModel):
    job_id: Optional[str] = None
    status: Optional[str] = None
    compile_stderr: str = ""
    stdout: str = ""
    stderr: str = ""
    exit_code: Optional[int] = None
    error_category: Optional[str] = None


class DebugAnalyzeRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    filename: Optional[str] = None
    source_revision_id: str
    execution_evidence: Optional[ExecutionEvidenceInput] = None
    test_results_summary: Optional[str] = None


class DebugAnalyzeResponse(BaseModel):
    source_revision_id: str
    language_id: str
    provider_used: str
    external_ai_configured: bool
    summary: str
    issues: list[DiagnosticIssue] = Field(default_factory=list)
    uncertainty_notes: list[str] = Field(default_factory=list)


class DiffLine(BaseModel):
    kind: str  # context | added | removed
    old_line: Optional[int] = None
    new_line: Optional[int] = None
    content: str


class DebugCorrectRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    filename: Optional[str] = None
    source_revision_id: str
    execution_evidence: Optional[ExecutionEvidenceInput] = None
    target_issue_id: Optional[str] = None
    user_instruction: Optional[str] = None


class DebugCorrectResponse(BaseModel):
    correction_id: str
    original_revision_id: str
    proposed_revision_id: str
    language_id: str
    provider_used: str
    original_source: str
    proposed_source: str
    has_changes: bool
    diff_unified: str
    diff_lines: list[DiffLine] = Field(default_factory=list)
    explanation: str
    associated_issues: list[DiagnosticIssue] = Field(default_factory=list)
    verification_status: VerificationState = VerificationState.PROPOSED
    validation_errors: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class VerificationTestCase(BaseModel):
    name: str
    stdin: str = ""
    expected_stdout_contains: Optional[str] = None
    expected_exit_code: int = 0


class VerificationTestOutcome(BaseModel):
    name: str
    passed: bool
    expected_exit_code: int
    actual_exit_code: Optional[int] = None
    expected_stdout_contains: Optional[str] = None
    actual_stdout: str = ""
    actual_stderr: str = ""
    job_id: Optional[str] = None
    reason: str = ""


class DebugVerifyRequest(BaseModel):
    correction_id: Optional[str] = None
    language_id: str
    original_source: str
    corrected_source: str
    filename: Optional[str] = None
    proposed_revision_id: str
    test_cases: list[VerificationTestCase] = Field(default_factory=list)


class DebugVerifyResponse(BaseModel):
    correction_id: Optional[str] = None
    proposed_revision_id: str
    language_id: str
    verification_status: VerificationState
    compilation_passed: bool
    execution_passed: bool
    tests_executed: int
    tests_passed: int
    job_id: Optional[str] = None
    stdout: str = ""
    stderr: str = ""
    compile_stderr: str = ""
    exit_code: Optional[int] = None
    test_outcomes: list[VerificationTestOutcome] = Field(default_factory=list)
    verdict_explanation: str
