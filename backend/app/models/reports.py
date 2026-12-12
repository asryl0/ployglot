"""Canonical Phase 2 DebuggingSessionReport & Phase 3 Autonomous Loop models."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field, model_validator


class ConfidenceLevel(str, Enum):
    CONFIRMED_ROOT_CAUSE = "CONFIRMED_ROOT_CAUSE"
    STRONGLY_SUPPORTED = "STRONGLY_SUPPORTED"
    POSSIBLE_CAUSE = "POSSIBLE_CAUSE"
    UNVERIFIED_HYPOTHESIS = "UNVERIFIED_HYPOTHESIS"


class AutonomousErrorClass(str, Enum):
    CODE_ERROR = "CODE_ERROR"
    BAD_TEST_EXPECTATION = "BAD_TEST_EXPECTATION"
    MISSING_DEPENDENCY = "MISSING_DEPENDENCY"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"
    AI_PROVIDER_ERROR = "AI_PROVIDER_ERROR"
    TIMEOUT_ERROR = "TIMEOUT_ERROR"
    RESOURCE_LIMIT_ERROR = "RESOURCE_LIMIT_ERROR"


class TestSummary(BaseModel):
    total_executed: int = 0
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    not_executed: int = 0
    duration_ms: float = 0.0
    overall_status: str = "NOT_RUN"  # PASSED | FAILED | EXECUTION_FAILED | NOT_RUN

    @model_validator(mode="after")
    def enforce_math_invariant(self) -> "TestSummary":
        if self.total_executed != (self.passed + self.failed + self.skipped):
            raise ValueError(
                f"TestSummary invariant violated: total_executed ({self.total_executed}) "
                f"!= passed ({self.passed}) + failed ({self.failed}) + skipped ({self.skipped})"
            )
        return self


class EvidenceBugIssue(BaseModel):
    issue_id: str
    severity: str
    category: str  # syntax | runtime | logical | dependency | configuration | security | unresolved
    file_name: str
    line_start: Optional[int] = None
    line_end: Optional[int] = None
    observation: str
    evidence_ref: str
    root_cause: str
    suggested_resolution: str
    confidence_level: ConfidenceLevel


class BugBreakdown(BaseModel):
    syntax: int = 0
    runtime: int = 0
    logical: int = 0
    dependency: int = 0
    configuration: int = 0
    security: int = 0
    unresolved: int = 0


class BugReport(BaseModel):
    total_detected: int = 0
    breakdown: BugBreakdown = Field(default_factory=BugBreakdown)
    issues: list[EvidenceBugIssue] = Field(default_factory=list)


class CorrectionReport(BaseModel):
    proposed: int = 0
    accepted: int = 0
    rejected: int = 0
    applied: int = 0
    verified: int = 0
    partially_verified: int = 0
    not_verified: int = 0
    regressions_introduced: int = 0
    unresolved: int = 0


class TraceableEvidence(BaseModel):
    session_id: str
    timestamp: str
    lang_id: str
    runtime_version: Optional[str] = None
    execution_config: dict[str, Any] = Field(default_factory=dict)
    original_snapshot: str = ""
    modified_snapshot: Optional[str] = None
    compiler_output: str = ""
    runtime_output: str = ""
    test_results: list[dict[str, Any]] = Field(default_factory=list)
    execution_logs: list[str] = Field(default_factory=list)
    ai_explanation: str = ""
    verification_status: str = "NOT_VERIFIED"


class DebuggingSessionReport(BaseModel):
    session_id: str
    project_id: Optional[str] = None
    language_id: str
    timestamp: str
    test_summary: TestSummary
    bug_report: BugReport
    correction_report: CorrectionReport
    known_limitations: list[str] = Field(default_factory=list)
    evidence: TraceableEvidence
