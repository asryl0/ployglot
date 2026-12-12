"""Phase 3 Bounded 8-Stage Autonomous Debugging Loop.

Pipeline: DETECT -> REPRODUCE -> DIAGNOSE -> PLAN -> CORRECT -> TEST -> VERIFY -> REPORT
Enforces MAX_CORRECTION_ATTEMPTS, SHA-256 repeated-patch detection, regression tracking,
strict error classification, and original-code preservation.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.ai.corrector import build_diff, propose_correction
from app.ai.debugger import analyze_debug
from app.ai.reports import (
    _map_category,
    _map_confidence,
    persist_debug_report,
    scrub_secrets,
)
from app.execution.manager import execution_manager
from app.models.debug import (
    DebugAnalyzeRequest,
    DebugCorrectRequest,
    ExecutionEvidenceInput,
    VerificationTestCase,
)
from app.models.execution import ExecuteSubmitRequest, JobState
from app.models.reports import (
    AutonomousErrorClass,
    BugBreakdown,
    BugReport,
    CorrectionReport,
    DebuggingSessionReport,
    EvidenceBugIssue,
    TestSummary,
    TraceableEvidence,
)
from app.registry.languages import language_registry


class AutonomousDebugRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    filename: str = "main.py"
    source_revision_id: str = "rev_auto"
    project_id: Optional[str] = None
    test_cases: list[VerificationTestCase] = Field(default_factory=list)
    regression_tests: list[VerificationTestCase] = Field(default_factory=list)
    max_attempts: int = Field(default=3, ge=1, le=5)
    timeout_sec: float = Field(default=5.0, ge=0.5, le=20.0)
    auto_approve_for_sandbox_test: bool = True
    # Optional explicit candidate patches (useful for deterministic CI/regression testing)
    candidate_patches: list[str] = Field(default_factory=list)


class AutonomousAttemptRecord(BaseModel):
    attempt: int
    patch_hash: str
    repeated_patch_detected: bool = False
    plan_summary: str
    unified_diff: str
    verification_status: str
    tests_passed: int = 0
    tests_failed: int = 0
    regressions_introduced: int = 0
    error_class: Optional[str] = None
    notes: list[str] = Field(default_factory=list)


class AutonomousDebugResponse(BaseModel):
    session_id: str
    final_status: str  # VERIFIED | PARTIALLY_VERIFIED | NOT_VERIFIED | FAILED | REGRESSION_DETECTED | REJECTED_BY_USER | HALTED_MAX_ATTEMPTS | HALTED_REPEATED_PATCH | HALTED_NON_CODE_ERROR
    error_class: Optional[AutonomousErrorClass] = None
    stages_completed: list[str] = Field(default_factory=list)
    attempts_executed: int = 0
    max_attempts: int = 3
    original_source: str
    proposed_source: str
    unified_diff: str
    requires_user_approval: bool = True
    attempts: list[AutonomousAttemptRecord] = Field(default_factory=list)
    report: DebuggingSessionReport


def _classify_error_class(error_category: Optional[str], stderr: str) -> AutonomousErrorClass:
    if error_category == "INFRASTRUCTURE_ERROR":
        return AutonomousErrorClass.INFRASTRUCTURE_ERROR
    if error_category == "TIMEOUT_ERROR":
        return AutonomousErrorClass.TIMEOUT_ERROR
    if error_category == "RESOURCE_LIMIT_ERROR":
        return AutonomousErrorClass.RESOURCE_LIMIT_ERROR
    if error_category == "AI_SERVICE_ERROR":
        return AutonomousErrorClass.AI_PROVIDER_ERROR
    if "ModuleNotFoundError" in stderr or "Cannot find module" in stderr or "No such file or directory" in stderr:
        return AutonomousErrorClass.MISSING_DEPENDENCY
    return AutonomousErrorClass.CODE_ERROR


def _hash_source(src: str) -> str:
    return hashlib.sha256(src.strip().encode("utf-8")).hexdigest()[:16]


async def _run_test_batch(
    language_id: str,
    source_code: str,
    filename: str,
    revision_id: str,
    tests: list[VerificationTestCase],
    timeout_sec: float,
) -> tuple[int, int, float, list[dict[str, Any]]]:
    passed = 0
    failed = 0
    dur = 0.0
    outcomes: list[dict[str, Any]] = []
    for tc in tests:
        r = await execution_manager.execute_and_wait(
            ExecuteSubmitRequest(
                language_id=language_id,
                source_code=source_code,
                filename=filename,
                source_revision_id=revision_id,
                stdin=tc.stdin,
                timeout_sec=timeout_sec,
                enable_trace=False,
            )
        )
        dur += r.duration_ms
        exit_ok = r.exit_code == tc.expected_exit_code
        out_ok = True if tc.expected_stdout_contains is None else (tc.expected_stdout_contains in (r.stdout or ""))
        ok = r.status == JobState.COMPLETED and exit_ok and out_ok
        if ok:
            passed += 1
        else:
            failed += 1
        outcomes.append(
            {
                "name": tc.name,
                "job_id": r.job_id,
                "passed": ok,
                "status": r.status.value,
                "actual_exit_code": r.exit_code,
                "expected_exit_code": tc.expected_exit_code,
                "actual_stdout": scrub_secrets(r.stdout),
                "actual_stderr": scrub_secrets(r.stderr),
            }
        )
    return passed, failed, dur, outcomes


async def run_autonomous_debug_loop(req: AutonomousDebugRequest) -> AutonomousDebugResponse:
    session_id = f"auto_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()
    spec = language_registry.get(req.language_id.lower())
    stages: list[str] = []
    logs: list[str] = []
    attempts: list[AutonomousAttemptRecord] = []
    seen_hashes: set[str] = {_hash_source(req.source_code)}

    # ------------------------------------------------------------------
    # STAGE 1: DETECT
    # ------------------------------------------------------------------
    stages.append("DETECT")
    base_res = await execution_manager.execute_and_wait(
        ExecuteSubmitRequest(
            language_id=req.language_id,
            source_code=req.source_code,
            filename=req.filename,
            source_revision_id=req.source_revision_id,
            timeout_sec=req.timeout_sec,
            enable_trace=True,
        )
    )
    logs.append(f"[DETECT] job={base_res.job_id} status={base_res.status.value} exit={base_res.exit_code}")

    err_cat_str = base_res.error_category.value if base_res.error_category else None
    err_class = _classify_error_class(err_cat_str, base_res.stderr or base_res.compile_stderr)

    # Record baseline regression tests so we can detect regressions introduced by any patch!
    baseline_reg_passed_names: set[str] = set()
    if req.regression_tests and base_res.compilation_status != "FAILED":
        _, _, _, base_reg_out = await _run_test_batch(
            req.language_id, req.source_code, req.filename, req.source_revision_id, req.regression_tests, req.timeout_sec
        )
        baseline_reg_passed_names = {o["name"] for o in base_reg_out if o["passed"]}

    # Run initial failing/target tests
    init_passed, init_failed, init_dur, init_outcomes = (0, 0, 0.0, [])
    if req.test_cases and base_res.compilation_status != "FAILED" and base_res.status != JobState.TIMED_OUT:
        init_passed, init_failed, init_dur, init_outcomes = await _run_test_batch(
            req.language_id, req.source_code, req.filename, req.source_revision_id, req.test_cases, req.timeout_sec
        )

    # ------------------------------------------------------------------
    # STAGE 2: REPRODUCE
    # ------------------------------------------------------------------
    stages.append("REPRODUCE")
    if err_class in (
        AutonomousErrorClass.INFRASTRUCTURE_ERROR,
        AutonomousErrorClass.TIMEOUT_ERROR,
        AutonomousErrorClass.RESOURCE_LIMIT_ERROR,
    ):
        logs.append(f"[REPRODUCE] Halting immediately: non-code error class '{err_class.value}' cannot be retried as code fix.")
        stages.append("REPORT")
        report = _build_final_report(
            session_id=session_id,
            req=req,
            now=now,
            spec_version=spec.version if spec else None,
            sandbox_mode=base_res.sandbox_mode,
            final_status="HALTED_NON_CODE_ERROR",
            test_passed=0,
            test_failed=0,
            not_executed=len(req.test_cases) + len(req.regression_tests),
            duration_ms=base_res.duration_ms,
            compiler_output=base_res.compile_stderr,
            runtime_output=base_res.stderr or base_res.stdout,
            test_results=init_outcomes,
            logs=logs,
            issues=[],
            modified_source=None,
            correction_report=CorrectionReport(unresolved=1),
            limitations=[f"Halted cleanly on {err_class.value}; requires environment/timeout intervention."],
        )
        persist_debug_report(report)
        return AutonomousDebugResponse(
            session_id=session_id,
            final_status="HALTED_NON_CODE_ERROR",
            error_class=err_class,
            stages_completed=stages,
            attempts_executed=0,
            max_attempts=req.max_attempts,
            original_source=req.source_code,
            proposed_source=req.source_code,
            unified_diff="",
            requires_user_approval=True,
            attempts=[],
            report=report,
        )

    # Already passing?
    if base_res.status == JobState.COMPLETED and base_res.exit_code == 0 and init_failed == 0:
        logs.append("[REPRODUCE] Code and all provided tests already pass; no correction needed.")
        stages.extend(["VERIFY", "REPORT"])
        status_label = "VERIFIED" if init_passed > 0 else "NOT_VERIFIED"
        report = _build_final_report(
            session_id=session_id,
            req=req,
            now=now,
            spec_version=spec.version if spec else None,
            sandbox_mode=base_res.sandbox_mode,
            final_status=status_label,
            test_passed=init_passed,
            test_failed=0,
            not_executed=0,
            duration_ms=base_res.duration_ms + init_dur,
            compiler_output=base_res.compile_stderr,
            runtime_output=base_res.stdout,
            test_results=init_outcomes,
            logs=logs,
            issues=[],
            modified_source=None,
            correction_report=CorrectionReport(verified=1 if status_label == "VERIFIED" else 0),
            limitations=[] if init_passed > 0 else ["No test cases provided; exit code 0 alone does not prove logical correctness."],
        )
        persist_debug_report(report)
        return AutonomousDebugResponse(
            session_id=session_id,
            final_status=status_label,
            error_class=None,
            stages_completed=stages,
            attempts_executed=0,
            max_attempts=req.max_attempts,
            original_source=req.source_code,
            proposed_source=req.source_code,
            unified_diff="",
            requires_user_approval=False,
            attempts=[],
            report=report,
        )

    # ------------------------------------------------------------------
    # BOUNDED ITERATIVE LOOP: DIAGNOSE -> PLAN -> CORRECT -> TEST -> VERIFY
    # ------------------------------------------------------------------
    current_source = req.source_code
    current_exec = base_res
    best_source = req.source_code
    best_diff = ""
    final_status = "HALTED_MAX_ATTEMPTS"
    final_outcomes = init_outcomes
    final_passed = init_passed
    final_failed = init_failed
    total_dur = base_res.duration_ms + init_dur
    total_regressions = 0
    collected_issues: list[EvidenceBugIssue] = []

    for attempt_num in range(1, req.max_attempts + 1):
        # STAGE 3: DIAGNOSE
        if "DIAGNOSE" not in stages:
            stages.append("DIAGNOSE")
        dbg = await analyze_debug(
            DebugAnalyzeRequest(
                language_id=req.language_id,
                source_code=current_source,
                filename=req.filename,
                source_revision_id=f"{req.source_revision_id}_att{attempt_num}",
                execution_evidence=ExecutionEvidenceInput(
                    job_id=current_exec.job_id,
                    status=current_exec.status.value,
                    compile_stderr=current_exec.compile_stderr,
                    stdout=current_exec.stdout,
                    stderr=current_exec.stderr,
                    exit_code=current_exec.exit_code,
                    error_category=current_exec.error_category.value if current_exec.error_category else None,
                ),
            )
        )
        if attempt_num == 1:
            for iss in dbg.issues:
                collected_issues.append(
                    EvidenceBugIssue(
                        issue_id=iss.issue_id,
                        severity=iss.severity.value,
                        category=_map_category(iss.category),
                        file_name=req.filename,
                        line_start=iss.line_start,
                        line_end=iss.line_end,
                        observation=scrub_secrets(iss.problem_description),
                        evidence_ref=scrub_secrets(iss.supporting_evidence[0] if iss.supporting_evidence else f"job:{current_exec.job_id}"),
                        root_cause=scrub_secrets(iss.why_it_occurs),
                        suggested_resolution=scrub_secrets(iss.suggested_correction),
                        confidence_level=_map_confidence(iss.severity.value, bool(iss.supporting_evidence)),
                    )
                )

        # STAGE 4: PLAN
        if "PLAN" not in stages:
            stages.append("PLAN")
        plan_summary = (
            f"Attempt {attempt_num}/{req.max_attempts}: target file '{req.filename}', "
            f"minimal patch addressing {len(dbg.issues)} diagnostic(s) without changing language."
        )

        # STAGE 5: CORRECT
        if "CORRECT" not in stages:
            stages.append("CORRECT")
        if attempt_num - 1 < len(req.candidate_patches):
            proposed_src = req.candidate_patches[attempt_num - 1]
            udiff, _ = build_diff(req.source_code, proposed_src, req.filename)
            patch_notes = ["Applied candidate patch in isolated verification sandbox."]
        else:
            cor = await propose_correction(
                DebugCorrectRequest(
                    language_id=req.language_id,
                    source_code=current_source,
                    filename=req.filename,
                    source_revision_id=f"{req.source_revision_id}_att{attempt_num}",
                    execution_evidence=ExecutionEvidenceInput(
                        job_id=current_exec.job_id,
                        status=current_exec.status.value,
                        compile_stderr=current_exec.compile_stderr,
                        stdout=current_exec.stdout,
                        stderr=current_exec.stderr,
                        exit_code=current_exec.exit_code,
                    ),
                )
            )
            proposed_src = cor.proposed_source
            udiff = cor.diff_unified
            patch_notes = list(cor.notes)

        phash = _hash_source(proposed_src)
        if phash in seen_hashes:
            logs.append(f"[CORRECT] Attempt {attempt_num}: repeated/no-op patch hash {phash}; halting to prevent infinite loop.")
            attempts.append(
                AutonomousAttemptRecord(
                    attempt=attempt_num,
                    patch_hash=phash,
                    repeated_patch_detected=True,
                    plan_summary=plan_summary,
                    unified_diff=udiff,
                    verification_status="HALTED_REPEATED_PATCH",
                    notes=patch_notes + ["Halted: equivalent or unchanged patch detected."],
                )
            )
            final_status = "HALTED_REPEATED_PATCH"
            break
        seen_hashes.add(phash)

        if not req.auto_approve_for_sandbox_test:
            best_source = proposed_src
            best_diff = udiff
            final_status = "REJECTED_BY_USER"
            attempts.append(
                AutonomousAttemptRecord(
                    attempt=attempt_num,
                    patch_hash=phash,
                    plan_summary=plan_summary,
                    unified_diff=udiff,
                    verification_status="REJECTED_BY_USER",
                    notes=["Awaiting explicit user approval before sandbox test execution."],
                )
            )
            break

        # STAGE 6: TEST (real sandbox execution of failing tests + regression tests)
        if "TEST" not in stages:
            stages.append("TEST")
        rev_try = f"{req.source_revision_id}_try{attempt_num}"
        try_exec = await execution_manager.execute_and_wait(
            ExecuteSubmitRequest(
                language_id=req.language_id,
                source_code=proposed_src,
                filename=req.filename,
                source_revision_id=rev_try,
                timeout_sec=req.timeout_sec,
                enable_trace=False,
            )
        )
        total_dur += try_exec.duration_ms + try_exec.compile_duration_ms

        t_pass, t_fail, t_dur, t_out = (0, 0, 0.0, [])
        r_pass, r_fail, r_dur, r_out = (0, 0, 0.0, [])
        if try_exec.compilation_status != "FAILED" and try_exec.status != JobState.TIMED_OUT:
            if req.test_cases:
                t_pass, t_fail, t_dur, t_out = await _run_test_batch(
                    req.language_id, proposed_src, req.filename, rev_try, req.test_cases, req.timeout_sec
                )
            if req.regression_tests:
                r_pass, r_fail, r_dur, r_out = await _run_test_batch(
                    req.language_id, proposed_src, req.filename, rev_try, req.regression_tests, req.timeout_sec
                )
        else:
            t_fail = len(req.test_cases)
            r_fail = len(req.regression_tests)
        total_dur += t_dur + r_dur

        # Detect regressions: any test that passed on baseline but failed now!
        broken_regressions = [o["name"] for o in r_out if (not o["passed"] and o["name"] in baseline_reg_passed_names)]
        reg_count = len(broken_regressions)
        total_regressions += reg_count

        # STAGE 7: VERIFY
        if "VERIFY" not in stages:
            stages.append("VERIFY")
        all_tests_count = len(req.test_cases) + len(req.regression_tests)
        compiled_ok = try_exec.compilation_status in ("SUCCEEDED", "NOT_REQUIRED")
        if reg_count > 0:
            att_status = "REGRESSION_DETECTED"
            patch_notes.append(f"Regression detected in previously passing test(s): {', '.join(broken_regressions)}")
        elif all_tests_count > 0 and compiled_ok and t_fail == 0 and r_fail == 0 and (t_pass + r_pass) == all_tests_count:
            att_status = "VERIFIED"
        elif all_tests_count == 0 and try_exec.status == JobState.COMPLETED and try_exec.exit_code == 0:
            att_status = "NOT_VERIFIED"
            patch_notes.append("Compiled and exited 0, but no test cases were supplied; marked NOT_VERIFIED.")
        elif t_pass > 0 and (t_fail > 0 or r_fail > 0):
            att_status = "PARTIALLY_VERIFIED"
        else:
            att_status = "FAILED"

        attempts.append(
            AutonomousAttemptRecord(
                attempt=attempt_num,
                patch_hash=phash,
                plan_summary=plan_summary,
                unified_diff=udiff,
                verification_status=att_status,
                tests_passed=t_pass + r_pass,
                tests_failed=t_fail + r_fail,
                regressions_introduced=reg_count,
                error_class=_classify_error_class(
                    try_exec.error_category.value if try_exec.error_category else None,
                    try_exec.stderr or try_exec.compile_stderr,
                ).value
                if try_exec.status != JobState.COMPLETED
                else None,
                notes=patch_notes,
            )
        )

        best_source = proposed_src
        best_diff = udiff
        final_outcomes = t_out + r_out
        final_passed = t_pass + r_pass
        final_failed = t_fail + r_fail
        current_source = proposed_src
        current_exec = try_exec

        if att_status == "VERIFIED":
            final_status = "VERIFIED"
            break
        if att_status == "REGRESSION_DETECTED":
            final_status = "REGRESSION_DETECTED"
            break
        if att_status == "NOT_VERIFIED" and all_tests_count == 0:
            final_status = "NOT_VERIFIED"
            break
        final_status = "HALTED_MAX_ATTEMPTS" if attempt_num == req.max_attempts else att_status

    # ------------------------------------------------------------------
    # STAGE 8: REPORT
    # ------------------------------------------------------------------
    stages.append("REPORT")
    cor_rep = CorrectionReport(
        proposed=len(attempts),
        accepted=0,  # Explicit user approval still required before modifying editor!
        rejected=1 if final_status == "REJECTED_BY_USER" else 0,
        applied=0,
        verified=1 if final_status == "VERIFIED" else 0,
        partially_verified=1 if final_status == "PARTIALLY_VERIFIED" else 0,
        not_verified=1 if final_status == "NOT_VERIFIED" else 0,
        regressions_introduced=total_regressions,
        unresolved=0 if final_status == "VERIFIED" else max(1, len(collected_issues)),
    )
    report = _build_final_report(
        session_id=session_id,
        req=req,
        now=now,
        spec_version=spec.version if spec else None,
        sandbox_mode=current_exec.sandbox_mode,
        final_status=final_status,
        test_passed=final_passed,
        test_failed=final_failed,
        not_executed=0,
        duration_ms=total_dur,
        compiler_output=current_exec.compile_stderr,
        runtime_output=(current_exec.stdout or "") + ("\n" + current_exec.stderr if current_exec.stderr else ""),
        test_results=final_outcomes,
        logs=logs,
        issues=collected_issues,
        modified_source=best_source if best_source != req.source_code else None,
        correction_report=cor_rep,
        limitations=(
            ["Autonomous loop halted after reaching max_attempts without full verification."]
            if final_status == "HALTED_MAX_ATTEMPTS"
            else []
        ),
    )
    persist_debug_report(report)

    return AutonomousDebugResponse(
        session_id=session_id,
        final_status=final_status,
        error_class=err_class if final_status != "VERIFIED" else None,
        stages_completed=stages,
        attempts_executed=len(attempts),
        max_attempts=req.max_attempts,
        original_source=req.source_code,
        proposed_source=best_source,
        unified_diff=best_diff,
        requires_user_approval=True,
        attempts=attempts,
        report=report,
    )


def _build_final_report(
    session_id: str,
    req: AutonomousDebugRequest,
    now: str,
    spec_version: Optional[str],
    sandbox_mode: str,
    final_status: str,
    test_passed: int,
    test_failed: int,
    not_executed: int,
    duration_ms: float,
    compiler_output: str,
    runtime_output: str,
    test_results: list[dict[str, Any]],
    logs: list[str],
    issues: list[EvidenceBugIssue],
    modified_source: Optional[str],
    correction_report: CorrectionReport,
    limitations: list[str],
) -> DebuggingSessionReport:
    breakdown = BugBreakdown()
    for iss in issues:
        if hasattr(breakdown, iss.category):
            setattr(breakdown, iss.category, getattr(breakdown, iss.category) + 1)

    overall = (
        "PASSED"
        if final_status == "VERIFIED"
        else ("EXECUTION_FAILED" if final_status == "HALTED_NON_CODE_ERROR" else "FAILED")
    )

    return DebuggingSessionReport(
        session_id=session_id,
        project_id=req.project_id,
        language_id=req.language_id.lower(),
        timestamp=now,
        test_summary=TestSummary(
            total_executed=test_passed + test_failed,
            passed=test_passed,
            failed=test_failed,
            skipped=0,
            not_executed=not_executed,
            duration_ms=round(duration_ms, 2),
            overall_status=overall,
        ),
        bug_report=BugReport(total_detected=len(issues), breakdown=breakdown, issues=issues),
        correction_report=correction_report,
        known_limitations=limitations,
        evidence=TraceableEvidence(
            session_id=session_id,
            timestamp=now,
            lang_id=req.language_id.lower(),
            runtime_version=spec_version,
            execution_config={"max_attempts": req.max_attempts, "timeout_sec": req.timeout_sec, "sandbox_mode": sandbox_mode},
            original_snapshot=scrub_secrets(req.source_code),
            modified_snapshot=scrub_secrets(modified_source) if modified_source else None,
            compiler_output=scrub_secrets(compiler_output),
            runtime_output=scrub_secrets(runtime_output),
            test_results=test_results,
            execution_logs=logs,
            ai_explanation=f"Autonomous loop finished with status '{final_status}'.",
            verification_status=final_status,
        ),
    )
