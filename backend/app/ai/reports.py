"""Phase 2 Evidence-Based Debugging Report builder, secret scrubber, and SQLite persistence."""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from app.ai.debugger import analyze_debug
from app.config import settings
from app.db.database import get_conn
from app.execution.manager import execution_manager
from app.models.debug import DebugAnalyzeRequest, ExecutionEvidenceInput, VerificationTestCase
from app.models.execution import ExecuteSubmitRequest, JobState
from app.models.reports import (
    BugBreakdown,
    BugReport,
    ConfidenceLevel,
    CorrectionReport,
    DebuggingSessionReport,
    EvidenceBugIssue,
    TestSummary,
    TraceableEvidence,
)
from app.registry.languages import language_registry

SECRET_PATTERNS = [
    (re.compile(r"(AIza[0-9A-Za-z_\-]{20,})"), "[REDACTED_GEMINI_KEY]"),
    (re.compile(r"(AQ\.[0-9A-Za-z_\-\.]{20,})"), "[REDACTED_GEMINI_KEY]"),
    (re.compile(r"(sk-[A-Za-z0-9_\-]{20,})"), "[REDACTED_OPENAI_KEY]"),
    (re.compile(r"(Bearer\s+[A-Za-z0-9_\-\.]{16,})", re.IGNORECASE), "Bearer [REDACTED_TOKEN]"),
    (re.compile(r"((?:password|secret|api_key|token)\s*[:=]\s*['\"]?)([^\s'\",;}{]{6,})", re.IGNORECASE), r"\1[REDACTED]"),
]


def scrub_secrets(text: str) -> str:
    if not text:
        return text
    cleaned = text
    for secret in (settings.gemini_api_key, settings.openai_api_key):
        if secret:
            cleaned = cleaned.replace(secret, "[REDACTED_KEY]")
    for pat, repl in SECRET_PATTERNS:
        cleaned = pat.sub(repl, cleaned)
    return cleaned


def _map_category(raw_cat: str) -> str:
    c = raw_cat.lower()
    if any(k in c for k in ("syntax", "compile", "compilation")):
        return "syntax"
    if "runtime" in c or "timeout" in c:
        return "runtime"
    if "depend" in c or "import" in c:
        return "dependency"
    if "config" in c or "infra" in c:
        return "configuration"
    if "sec" in c or "valid" in c:
        return "security"
    if "logic" in c or "risk" in c:
        return "logical"
    return "unresolved"


def _map_confidence(severity: str, has_real_evidence: bool) -> ConfidenceLevel:
    if severity == "CONFIRMED_ERROR" and has_real_evidence:
        return ConfidenceLevel.CONFIRMED_ROOT_CAUSE
    if severity == "STRONGLY_SUSPECTED":
        return ConfidenceLevel.STRONGLY_SUPPORTED
    if severity == "POTENTIAL_RISK":
        return ConfidenceLevel.POSSIBLE_CAUSE
    return ConfidenceLevel.UNVERIFIED_HYPOTHESIS


def persist_debug_report(report: DebuggingSessionReport) -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO debug_reports (session_id, project_id, language_id, overall_status, report_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                report.session_id,
                report.project_id,
                report.language_id,
                report.test_summary.overall_status,
                report.model_dump_json(),
                report.timestamp,
            ),
        )


def list_debug_reports(limit: int = 30) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT session_id, project_id, language_id, overall_status, created_at FROM debug_reports ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def get_debug_report(session_id: str) -> Optional[DebuggingSessionReport]:
    with get_conn() as conn:
        row = conn.execute("SELECT report_json FROM debug_reports WHERE session_id = ?", (session_id,)).fetchone()
    if not row:
        return None
    return DebuggingSessionReport.model_validate_json(row["report_json"])


def render_report_markdown(report: DebuggingSessionReport) -> str:
    ts = report.test_summary
    br = report.bug_report
    cr = report.correction_report
    lines = [
        f"# CODEPILOT Evidence-Based Debugging Report (`{report.session_id}`)",
        f"- **Language:** `{report.language_id}` ({report.evidence.runtime_version or 'unknown'})",
        f"- **Timestamp:** `{report.timestamp}`",
        f"- **Overall Status:** `{ts.overall_status}`",
        "",
        "## Test Summary",
        f"- Executed: `{ts.total_executed}` (Passed: `{ts.passed}`, Failed: `{ts.failed}`, Skipped: `{ts.skipped}`)",
        f"- Not Executed: `{ts.not_executed}` | Duration: `{ts.duration_ms} ms`",
        "",
        f"## Bug Report ({br.total_detected} detected)",
    ]
    for iss in br.issues:
        lines.append(
            f"- **[{iss.confidence_level.value}]** `{iss.file_name}:{iss.line_start or '?'}` "
            f"({iss.category}): {iss.observation} — *Evidence:* `{iss.evidence_ref}`"
        )
    lines.extend(
        [
            "",
            "## Correction Summary",
            f"- Proposed: `{cr.proposed}` | Verified: `{cr.verified}` | Partially Verified: `{cr.partially_verified}` | "
            f"Not Verified: `{cr.not_verified}` | Regressions: `{cr.regressions_introduced}`",
            "",
            "## Known Limitations",
            *[f"- {lim}" for lim in report.known_limitations],
        ]
    )
    return "\n".join(lines)


async def generate_evidence_report(
    language_id: str,
    source_code: str,
    filename: str,
    source_revision_id: str,
    test_cases: list[VerificationTestCase],
    project_id: Optional[str] = None,
    timeout_sec: float = 5.0,
) -> DebuggingSessionReport:
    """Execute code + test suite in real sandbox, analyze with grounded debugger, and persist canonical report."""
    session_id = f"rep_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    spec = language_registry.get(language_id.lower())
    logs: list[str] = []

    # 1. Baseline execution (detect compile / runner failure before test cases!)
    base_res = await execution_manager.execute_and_wait(
        ExecuteSubmitRequest(
            language_id=language_id,
            source_code=source_code,
            filename=filename,
            source_revision_id=source_revision_id,
            timeout_sec=timeout_sec,
            enable_trace=True,
        )
    )
    logs.append(f"Baseline job {base_res.job_id}: status={base_res.status.value}, compile={base_res.compilation_status}, exit={base_res.exit_code}")

    total_duration = base_res.duration_ms + base_res.compile_duration_ms
    test_results_raw: list[dict[str, Any]] = []
    passed = 0
    failed = 0
    skipped = 0
    not_executed = 0

    compile_or_infra_failed = (
        base_res.compilation_status == "FAILED"
        or (base_res.error_category and base_res.error_category.value in ("INFRASTRUCTURE_ERROR", "LANGUAGE_MISMATCH"))
    )

    if compile_or_infra_failed:
        not_executed = len(test_cases)
        overall_status = "EXECUTION_FAILED"
        logs.append(f"Test runner halted before executing {not_executed} test case(s) due to {base_res.error_category}.")
    elif not test_cases:
        # No explicit test cases supplied -> count baseline run honestly as 0 tests executed
        overall_status = "PASSED" if (base_res.status == JobState.COMPLETED and base_res.exit_code == 0) else "FAILED"
    else:
        for tc in test_cases:
            t_res = await execution_manager.execute_and_wait(
                ExecuteSubmitRequest(
                    language_id=language_id,
                    source_code=source_code,
                    filename=filename,
                    source_revision_id=source_revision_id,
                    stdin=tc.stdin,
                    timeout_sec=timeout_sec,
                    enable_trace=False,
                )
            )
            total_duration += t_res.duration_ms
            exit_ok = t_res.exit_code == tc.expected_exit_code
            out_ok = True if tc.expected_stdout_contains is None else (tc.expected_stdout_contains in (t_res.stdout or ""))
            ok = t_res.status == JobState.COMPLETED and exit_ok and out_ok
            if ok:
                passed += 1
            else:
                failed += 1
            test_results_raw.append(
                {
                    "name": tc.name,
                    "job_id": t_res.job_id,
                    "passed": ok,
                    "status": t_res.status.value,
                    "expected_exit_code": tc.expected_exit_code,
                    "actual_exit_code": t_res.exit_code,
                    "expected_stdout_contains": tc.expected_stdout_contains,
                    "actual_stdout": scrub_secrets(t_res.stdout),
                    "actual_stderr": scrub_secrets(t_res.stderr),
                    "duration_ms": t_res.duration_ms,
                }
            )
        overall_status = "PASSED" if (failed == 0 and passed > 0) else "FAILED"

    test_summary = TestSummary(
        total_executed=passed + failed + skipped,
        passed=passed,
        failed=failed,
        skipped=skipped,
        not_executed=not_executed,
        duration_ms=round(total_duration, 2),
        overall_status=overall_status,
    )

    # 2. Grounded debugging analysis
    dbg = await analyze_debug(
        DebugAnalyzeRequest(
            language_id=language_id,
            source_code=source_code,
            filename=filename,
            source_revision_id=source_revision_id,
            execution_evidence=ExecutionEvidenceInput(
                job_id=base_res.job_id,
                status=base_res.status.value,
                compile_stderr=base_res.compile_stderr,
                stdout=base_res.stdout,
                stderr=base_res.stderr,
                exit_code=base_res.exit_code,
                error_category=base_res.error_category.value if base_res.error_category else None,
            ),
        )
    )

    breakdown = BugBreakdown()
    ev_issues: list[EvidenceBugIssue] = []
    for iss in dbg.issues:
        cat = _map_category(iss.category)
        setattr(breakdown, cat, getattr(breakdown, cat) + 1)
        has_ev = bool(iss.supporting_evidence)
        ev_issues.append(
            EvidenceBugIssue(
                issue_id=iss.issue_id,
                severity=iss.severity.value,
                category=cat,
                file_name=filename,
                line_start=iss.line_start,
                line_end=iss.line_end,
                observation=scrub_secrets(iss.problem_description),
                evidence_ref=scrub_secrets(iss.supporting_evidence[0] if iss.supporting_evidence else f"job:{base_res.job_id}"),
                root_cause=scrub_secrets(iss.why_it_occurs),
                suggested_resolution=scrub_secrets(iss.suggested_correction),
                confidence_level=_map_confidence(iss.severity.value, has_ev),
            )
        )

    # If tests failed even though program exited 0, add logical failure evidence
    if failed > 0 and not any(i.category in ("syntax", "runtime") for i in ev_issues):
        first_fail = next(t for t in test_results_raw if not t["passed"])
        breakdown.logical += 1
        ev_issues.append(
            EvidenceBugIssue(
                issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                severity="CONFIRMED_ERROR",
                category="logical",
                file_name=filename,
                line_start=None,
                line_end=None,
                observation=f"Test '{first_fail['name']}' failed (expected stdout containing {first_fail['expected_stdout_contains']!r}, got {first_fail['actual_stdout'][:80]!r}).",
                evidence_ref=f"job:{first_fail['job_id']}",
                root_cause="Program output did not satisfy the test expectation.",
                suggested_resolution="Inspect logic producing stdout and compare with expected test output.",
                confidence_level=ConfidenceLevel.CONFIRMED_ROOT_CAUSE,
            )
        )

    limitations = list(dbg.uncertainty_notes)
    if not test_cases:
        limitations.append("No explicit test cases were provided; logical correctness cannot be fully verified without assertions.")
    if spec and spec.availability.value != "AVAILABLE":
        limitations.append(f"Runtime '{spec.runtime_name}' is unavailable on this host.")

    report = DebuggingSessionReport(
        session_id=session_id,
        project_id=project_id,
        language_id=language_id.lower(),
        timestamp=now,
        test_summary=test_summary,
        bug_report=BugReport(total_detected=len(ev_issues), breakdown=breakdown, issues=ev_issues),
        correction_report=CorrectionReport(unresolved=len(ev_issues) if overall_status != "PASSED" else 0),
        known_limitations=limitations,
        evidence=TraceableEvidence(
            session_id=session_id,
            timestamp=now,
            lang_id=language_id.lower(),
            runtime_version=spec.version if spec else None,
            execution_config={"timeout_sec": timeout_sec, "sandbox_mode": base_res.sandbox_mode},
            original_snapshot=scrub_secrets(source_code),
            modified_snapshot=None,
            compiler_output=scrub_secrets(base_res.compile_stderr or base_res.compile_stdout),
            runtime_output=scrub_secrets((base_res.stdout or "") + ("\n" + base_res.stderr if base_res.stderr else "")),
            test_results=test_results_raw,
            execution_logs=logs,
            ai_explanation=scrub_secrets(dbg.summary),
            verification_status="VERIFIED" if (overall_status == "PASSED" and passed > 0) else "NOT_VERIFIED",
        ),
    )
    persist_debug_report(report)
    return report
