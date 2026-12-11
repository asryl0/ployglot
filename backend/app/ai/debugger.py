"""Evidence-grounded AI debugging engine."""

from __future__ import annotations

import re
import uuid

from app.ai.provider import call_llm_json, is_external_ai_configured
from app.execution.adapters import _extract_error_lines
from app.intelligence.analyzer import analyze_structure
from app.models.debug import (
    DebugAnalyzeRequest,
    DebugAnalyzeResponse,
    DiagnosticIssue,
    DiagnosticSeverity,
    VerificationState,
)


def _build_deterministic_diagnostics(req: DebugAnalyzeRequest) -> tuple[list[DiagnosticIssue], str, list[str]]:
    """Build strictly evidence-grounded diagnostics from real compiler/runtime output and AST analysis."""
    issues: list[DiagnosticIssue] = []
    uncertainty: list[str] = []
    structure = analyze_structure(req.language_id, req.source_code, req.source_revision_id)
    ev = req.execution_evidence

    # 1. Real compiler / syntax errors or non-fatal compiler warnings from execution evidence
    if ev and ev.compile_stderr.strip():
        lines = _extract_error_lines(ev.compile_stderr, req.language_id.lower())
        ln = lines[0] if lines else None
        first_diag = next((l.strip() for l in ev.compile_stderr.splitlines() if l.strip()), "Compilation diagnostic.")
        is_warning_only = ev.exit_code == 0 and "warning:" in ev.compile_stderr.lower() and "error:" not in ev.compile_stderr.lower()
        issues.append(
            DiagnosticIssue(
                issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                title=(
                    f"Compiler Warning ({req.language_id.upper()})"
                    if is_warning_only
                    else f"Compilation / Syntax Failure ({req.language_id.upper()})"
                ),
                category="COMPILER_WARNING" if is_warning_only else "COMPILATION_ERROR",
                severity=DiagnosticSeverity.POTENTIAL_RISK if is_warning_only else DiagnosticSeverity.CONFIRMED_ERROR,
                confidence=0.92 if is_warning_only else 0.98,
                line_start=ln,
                line_end=ln,
                problem_description=first_diag,
                why_it_occurs=(
                    "The compiler succeeded but emitted a warning under strict flags (-Wall -Wextra)."
                    if is_warning_only
                    else "The compiler or syntax checker rejected the source code before execution."
                ),
                expected_behavior="Source code should compile cleanly with zero warnings and exit code 0.",
                suggested_correction=(
                    f"Inspect line {ln} and address the reported diagnostic: {first_diag}"
                    if ln
                    else f"Address the compiler diagnostic: {first_diag}"
                ),
                supporting_evidence=[f"Compiler stderr: {first_diag}"],
                verification_status=VerificationState.UNVERIFIED,
            )
        )

    # 2. Real runtime errors from execution evidence
    if ev and (ev.stderr.strip() or (ev.exit_code is not None and ev.exit_code != 0 and not ev.compile_stderr.strip())):
        err_text = ev.stderr.strip() or f"Process exited with code {ev.exit_code}"
        lines = _extract_error_lines(err_text, req.language_id.lower())
        ln = lines[-1] if lines else None
        last_line = next((l.strip() for l in reversed(err_text.splitlines()) if l.strip()), err_text[:180])

        hint = "Inspect the failing expression and guard against invalid inputs or undefined symbols."
        if "ZeroDivisionError" in err_text or "division by zero" in err_text.lower():
            hint = "Check that the denominator is non-zero before performing division."
        elif "NameError" in err_text or "ReferenceError" in err_text or "undeclared" in err_text:
            hint = "Declare or correctly spell the referenced variable/symbol before using it."
        elif "IndexError" in err_text or "out of range" in err_text.lower():
            hint = "Ensure loop/index bounds stay within [0, length - 1]."
        elif "TypeError" in err_text:
            hint = "Check operand types and convert values explicitly before combining them."
        elif "SQLite error" in err_text or "no such table" in err_text.lower():
            hint = "Ensure tables are created before querying and verify column/table names."

        issues.append(
            DiagnosticIssue(
                issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                title=f"Runtime Error: {last_line[:68]}",
                category=ev.error_category or "RUNTIME_ERROR",
                severity=DiagnosticSeverity.CONFIRMED_ERROR,
                confidence=0.96,
                line_start=ln,
                line_end=ln,
                problem_description=last_line,
                why_it_occurs=f"Observed during real execution (exit code {ev.exit_code}).",
                expected_behavior="Program should complete without unhandled runtime exceptions (exit code 0).",
                suggested_correction=hint,
                supporting_evidence=[
                    f"Job ID: {ev.job_id or 'latest'}",
                    f"Exit code: {ev.exit_code}",
                    f"Stderr: {last_line}",
                ],
                verification_status=VerificationState.UNVERIFIED,
            )
        )

    # 3. Real AST / structural parse errors (even before running)
    for pe in structure.parse_errors:
        m = re.search(r"line (\d+)", pe)
        ln = int(m.group(1)) if m else None
        if not any(i.category == "COMPILATION_ERROR" and i.line_start == ln for i in issues):
            issues.append(
                DiagnosticIssue(
                    issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                    title="Static Syntax Parse Error",
                    category="SYNTAX_ERROR",
                    severity=DiagnosticSeverity.CONFIRMED_ERROR,
                    confidence=0.95,
                    line_start=ln,
                    line_end=ln,
                    problem_description=pe,
                    why_it_occurs=f"Detected directly by {structure.parser_used}.",
                    expected_behavior="Source code should parse cleanly without syntax errors.",
                    suggested_correction=f"Fix the syntax issue at line {ln}: {pe}" if ln else f"Fix syntax error: {pe}",
                    supporting_evidence=[f"Parser ({structure.parser_used}): {pe}"],
                    verification_status=VerificationState.UNVERIFIED,
                )
            )

    # 4. Static potential risks from AST / structural analysis
    for risk in structure.potential_risks:
        issues.append(
            DiagnosticIssue(
                issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                title=risk.label,
                category="LOGICAL_OR_RUNTIME_RISK",
                severity=DiagnosticSeverity.POTENTIAL_RISK,
                confidence=0.78,
                line_start=risk.line_start,
                line_end=risk.line_end,
                problem_description=f"{risk.label} near line {risk.line_start}.",
                why_it_occurs="Identified via structural static analysis of control flow or arithmetic.",
                expected_behavior="Loops should have reachable termination conditions and divisors should be non-zero.",
                suggested_correction="Add an explicit guard or termination condition.",
                supporting_evidence=[f"Static analyzer ({structure.parser_used}) flagged line {risk.line_start}"],
                verification_status=VerificationState.UNVERIFIED,
            )
        )

    if not issues:
        if ev and ev.exit_code == 0:
            summary = f"No confirmed errors found. Real execution succeeded (exit code 0) and {structure.parser_used} found no syntax issues."
        else:
            summary = f"Static analysis ({structure.parser_used}) found no syntax errors. Run the code to gather runtime evidence."
            uncertainty.append("No runtime execution evidence was attached; logical or runtime-only bugs cannot be confirmed statically.")
    else:
        confirmed = sum(1 for i in issues if i.severity == DiagnosticSeverity.CONFIRMED_ERROR)
        summary = f"Identified {len(issues)} issue(s) ({confirmed} confirmed from real execution/parser evidence)."

    if not is_external_ai_configured():
        uncertainty.append(
            "External LLM provider (GEMINI_API_KEY / OPENAI_API_KEY) is not configured; diagnostics are grounded in real compiler, runtime, and AST evidence only."
        )

    return issues, summary, uncertainty


async def analyze_debug(req: DebugAnalyzeRequest) -> DebugAnalyzeResponse:
    det_issues, det_summary, uncertainty = _build_deterministic_diagnostics(req)

    if is_external_ai_configured():
        system_prompt = (
            "You are CODEPILOT's grounded debugging engine. Return strictly JSON with keys: "
            "'summary' (string), 'uncertainty_notes' (list of strings), and 'issues' (list of objects with: "
            "title, category, severity [CONFIRMED_ERROR|STRONGLY_SUSPECTED|POTENTIAL_RISK|IMPROVEMENT_SUGGESTION], "
            "confidence [0..1], line_start [int|null], line_end [int|null], problem_description, why_it_occurs, "
            "expected_behavior, suggested_correction, supporting_evidence [list of strings]). "
            "Never invent compiler errors or line numbers not supported by the source or execution output."
        )
        user_prompt = (
            f"Language: {req.language_id}\n"
            f"Revision: {req.source_revision_id}\n"
            f"Execution Evidence: {req.execution_evidence.model_dump() if req.execution_evidence else 'None'}\n"
            f"Source Code:\n```{req.language_id}\n{req.source_code}\n```"
        )
        llm_data, provider_used, err_note = await call_llm_json(system_prompt, user_prompt)
        if err_note:
            uncertainty.append(err_note)
        if llm_data and isinstance(llm_data.get("issues"), list):
            validated_issues: list[DiagnosticIssue] = []
            for raw in llm_data["issues"]:
                try:
                    sev = DiagnosticSeverity(raw.get("severity", "POTENTIAL_RISK"))
                    validated_issues.append(
                        DiagnosticIssue(
                            issue_id=f"iss_{uuid.uuid4().hex[:8]}",
                            title=str(raw.get("title", "Diagnostic Issue")),
                            category=str(raw.get("category", "LOGICAL_ERROR")),
                            severity=sev,
                            confidence=float(raw.get("confidence", 0.7)),
                            line_start=raw.get("line_start"),
                            line_end=raw.get("line_end"),
                            problem_description=str(raw.get("problem_description", "")),
                            why_it_occurs=str(raw.get("why_it_occurs", "")),
                            expected_behavior=str(raw.get("expected_behavior", "")),
                            suggested_correction=str(raw.get("suggested_correction", "")),
                            supporting_evidence=[str(e) for e in raw.get("supporting_evidence", [])],
                            verification_status=VerificationState.UNVERIFIED,
                        )
                    )
                except Exception:
                    continue
            return DebugAnalyzeResponse(
                source_revision_id=req.source_revision_id,
                language_id=req.language_id,
                provider_used=provider_used,
                external_ai_configured=True,
                summary=str(llm_data.get("summary", det_summary)),
                issues=validated_issues or det_issues,
                uncertainty_notes=list(llm_data.get("uncertainty_notes", [])) + uncertainty,
            )

    return DebugAnalyzeResponse(
        source_revision_id=req.source_revision_id,
        language_id=req.language_id,
        provider_used="deterministic-evidence-analyzer",
        external_ai_configured=is_external_ai_configured(),
        summary=det_summary,
        issues=det_issues,
        uncertainty_notes=uncertainty,
    )
