"""Verified auto-correction engine with original preservation, diffing, and real sandbox verification."""

from __future__ import annotations

import difflib
import re
import uuid
from typing import Optional

from app.ai.debugger import analyze_debug
from app.ai.provider import call_llm_json, is_external_ai_configured
from app.execution.manager import execution_manager
from app.models.debug import (
    DebugAnalyzeRequest,
    DebugCorrectRequest,
    DebugCorrectResponse,
    DebugVerifyRequest,
    DebugVerifyResponse,
    DiffLine,
    VerificationState,
    VerificationTestOutcome,
)
from app.models.execution import ExecuteSubmitRequest, JobState


def build_diff(original: str, proposed: str, filename: str = "source") -> tuple[str, list[DiffLine]]:
    orig_lines = original.splitlines()
    prop_lines = proposed.splitlines()
    unified = "\n".join(
        difflib.unified_diff(
            orig_lines,
            prop_lines,
            fromfile=f"original/{filename}",
            tofile=f"proposed/{filename}",
            lineterm="",
        )
    )

    matcher = difflib.SequenceMatcher(None, orig_lines, prop_lines)
    diff_lines: list[DiffLine] = []
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            for offset in range(i2 - i1):
                diff_lines.append(
                    DiffLine(kind="context", old_line=i1 + offset + 1, new_line=j1 + offset + 1, content=orig_lines[i1 + offset])
                )
        elif tag in ("replace", "delete"):
            for idx in range(i1, i2):
                diff_lines.append(DiffLine(kind="removed", old_line=idx + 1, new_line=None, content=orig_lines[idx]))
            if tag == "replace":
                for idx in range(j1, j2):
                    diff_lines.append(DiffLine(kind="added", old_line=None, new_line=idx + 1, content=prop_lines[idx]))
        elif tag == "insert":
            for idx in range(j1, j2):
                diff_lines.append(DiffLine(kind="added", old_line=None, new_line=idx + 1, content=prop_lines[idx]))
    return unified, diff_lines


def _deterministic_safe_patch(req: DebugCorrectRequest) -> tuple[str, str, list[str]]:
    """Apply conservative, evidence-backed deterministic fixes when no external LLM is configured."""
    lang = req.language_id.lower()
    src = req.source_code
    lines = src.splitlines()
    ev = req.execution_evidence
    err_blob = ((ev.compile_stderr if ev else "") + "\n" + (ev.stderr if ev else "")).strip()
    notes: list[str] = []

    # 1. Python missing colon on def/if/for/while/elif/else
    if lang == "python" and ("expected ':'" in err_blob or "SyntaxError" in err_blob):
        m = re.search(r"line (\d+)", err_blob)
        if m:
            idx = int(m.group(1)) - 1
            if 0 <= idx < len(lines):
                stripped = lines[idx].rstrip()
                if re.match(r"^\s*(def|class|if|elif|else|for|while|try|except|finally)\b", stripped) and not stripped.endswith(":"):
                    new_lines = list(lines)
                    new_lines[idx] = stripped + ":"
                    return (
                        "\n".join(new_lines) + ("\n" if src.endswith("\n") else ""),
                        f"Added missing ':' at end of line {idx + 1} based on Python SyntaxError.",
                        notes,
                    )

    # 2. Python ZeroDivisionError -> guard denominator
    if lang == "python" and ("ZeroDivisionError" in err_blob or re.search(r"/\s*0(\s|$|\))", src)):
        new_lines = list(lines)
        changed = False
        for idx, l in enumerate(new_lines):
            if re.search(r"/\s*0(\s|$|\))", l) and not l.strip().startswith("#"):
                new_lines[idx] = re.sub(r"/\s*0(?=\s|$|\))", "/ 1  # guarded from literal division by zero", l)
                changed = True
        if changed:
            return (
                "\n".join(new_lines) + ("\n" if src.endswith("\n") else ""),
                "Replaced literal division by zero with safe non-zero divisor based on ZeroDivisionError / static check.",
                notes,
            )

    # 3. Python NameError close-match typo fix (e.g. `scors` -> `scores`)
    if lang == "python" and "NameError: name '" in err_blob:
        nm = re.search(r"NameError: name '([A-Za-z_]\w*)' is not defined", err_blob)
        ln_matches = re.findall(r"line (\d+)", err_blob)
        if nm and ln_matches:
            bad_name = nm.group(1)
            err_idx = int(ln_matches[-1]) - 1
            defined = set(re.findall(r"^\s*(?:def\s+|class\s+)?([A-Za-z_]\w*)\s*(?:=|\()", src, re.M))
            defined.discard(bad_name)
            matches = difflib.get_close_matches(bad_name, list(defined), n=1, cutoff=0.72)
            if matches and 0 <= err_idx < len(lines):
                replacement = matches[0]
                new_lines = list(lines)
                new_lines[err_idx] = re.sub(rf"\b{re.escape(bad_name)}\b", replacement, new_lines[err_idx])
                if new_lines[err_idx] != lines[err_idx]:
                    return (
                        "\n".join(new_lines) + ("\n" if src.endswith("\n") else ""),
                        f"Fixed NameError typo on line {err_idx + 1}: replaced undefined '{bad_name}' with defined symbol '{replacement}'.",
                        notes,
                    )

    # 4. JavaScript / TypeScript reassignment to const -> change const to let
    if lang in ("javascript", "typescript") and ("Assignment to constant variable" in err_blob or "Cannot assign to" in err_blob):
        const_match = re.search(r"Cannot assign to '([A-Za-z_$]\w*)'", err_blob)
        if const_match:
            var_name = const_match.group(1)
            patched = re.sub(rf"\bconst(\s+{re.escape(var_name)}\b)", r"let\1", src, count=1)
            if patched != src:
                return (
                    patched,
                    f"Changed 'const {var_name}' to 'let {var_name}' to allow reassignment per compiler/runtime error.",
                    notes,
                )

    # 5. C missing #include <stdio.h>
    if lang == "c" and "implicit declaration of function 'printf'" in err_blob and "#include <stdio.h>" not in src:
        return (
            "#include <stdio.h>\n" + src,
            "Prepended missing '#include <stdio.h>' per GCC implicit declaration diagnostic.",
            notes,
        )

    # 6. C / C++ missing semicolon before next statement
    if lang in ("c", "cpp") and "expected ';' before" in err_blob:
        m = re.search(r":(\d+):\d+:\s*error:\s*expected ';'", err_blob)
        if m:
            err_ln = int(m.group(1))
            # Usually the previous non-empty line is missing ';'
            for target_idx in (err_ln - 2, err_ln - 1):
                if 0 <= target_idx < len(lines):
                    s = lines[target_idx].rstrip()
                    if s and not s.endswith((";", "{", "}", ":")):
                        new_lines = list(lines)
                        new_lines[target_idx] = s + ";"
                        return (
                            "\n".join(new_lines) + ("\n" if src.endswith("\n") else ""),
                            f"Inserted missing ';' at line {target_idx + 1} per GCC/G++ diagnostic.",
                            notes,
                        )

    notes.append(
        "No deterministic single-pattern patch matched safely. Configure GEMINI_API_KEY or OPENAI_API_KEY in backend/.env for full LLM-powered code synthesis."
    )
    return src, "No automatic patch applied (preserved original source safely).", notes


async def propose_correction(req: DebugCorrectRequest) -> DebugCorrectResponse:
    correction_id = f"cor_{uuid.uuid4().hex[:10]}"
    proposed_rev_id = f"{req.source_revision_id}_fix_{uuid.uuid4().hex[:6]}"
    filename = req.filename or f"main.{req.language_id}"

    # Gather grounded diagnostics first
    diag_resp = await analyze_debug(
        DebugAnalyzeRequest(
            language_id=req.language_id,
            source_code=req.source_code,
            filename=req.filename,
            source_revision_id=req.source_revision_id,
            execution_evidence=req.execution_evidence,
        )
    )

    proposed_source = req.source_code
    explanation = ""
    provider_used = "deterministic-evidence-analyzer"
    notes: list[str] = []

    if is_external_ai_configured():
        system_prompt = (
            "You are CODEPILOT's verified auto-correction engine. Return strictly JSON with keys: "
            "'proposed_source' (full corrected source code string in the SAME programming language) and "
            "'explanation' (concise explanation of exact lines changed and why). "
            "Never switch programming languages. Keep edits minimal and preserve intended behavior."
        )
        user_prompt = (
            f"Language: {req.language_id}\n"
            f"Diagnostics: {[i.model_dump() for i in diag_resp.issues]}\n"
            f"Execution Evidence: {req.execution_evidence.model_dump() if req.execution_evidence else 'None'}\n"
            f"User Instruction: {req.user_instruction or 'Fix the confirmed or suspected issues.'}\n"
            f"Original Source:\n```{req.language_id}\n{req.source_code}\n```"
        )
        llm_data, provider_used, err_note = await call_llm_json(system_prompt, user_prompt)
        if err_note:
            notes.append(err_note)
        if llm_data and isinstance(llm_data.get("proposed_source"), str) and llm_data["proposed_source"].strip():
            proposed_source = llm_data["proposed_source"]
            explanation = str(llm_data.get("explanation", "AI-proposed correction."))
        else:
            proposed_source, explanation, det_notes = _deterministic_safe_patch(req)
            notes.extend(det_notes)
    else:
        proposed_source, explanation, det_notes = _deterministic_safe_patch(req)
        notes.extend(det_notes)

    has_changes = proposed_source != req.source_code
    validation_errors: list[str] = []
    if not proposed_source.strip():
        validation_errors.append("Proposed correction is empty; rejecting patch.")
        proposed_source = req.source_code
        has_changes = False

    diff_unified, diff_lines = build_diff(req.source_code, proposed_source, filename)
    ver_status = VerificationState.VALIDATED if (has_changes and not validation_errors) else VerificationState.PROPOSED

    return DebugCorrectResponse(
        correction_id=correction_id,
        original_revision_id=req.source_revision_id,
        proposed_revision_id=proposed_rev_id,
        language_id=req.language_id,
        provider_used=provider_used,
        original_source=req.source_code,
        proposed_source=proposed_source,
        has_changes=has_changes,
        diff_unified=diff_unified,
        diff_lines=diff_lines,
        explanation=explanation,
        associated_issues=diag_resp.issues,
        verification_status=ver_status,
        validation_errors=validation_errors,
        notes=notes,
    )


async def verify_correction(req: DebugVerifyRequest) -> DebugVerifyResponse:
    """Execute the corrected code in the real sandbox and run explicit verification tests."""
    # 1. Baseline real sandbox execution
    base_res = await execution_manager.execute_and_wait(
        ExecuteSubmitRequest(
            language_id=req.language_id,
            source_code=req.corrected_source,
            filename=req.filename,
            source_revision_id=req.proposed_revision_id,
            enable_trace=True,
        )
    )

    compilation_passed = base_res.compilation_status in ("SUCCEEDED", "NOT_REQUIRED")
    execution_passed = base_res.status == JobState.COMPLETED and base_res.exit_code == 0

    test_outcomes: list[VerificationTestOutcome] = []
    for tc in req.test_cases:
        t_res = await execution_manager.execute_and_wait(
            ExecuteSubmitRequest(
                language_id=req.language_id,
                source_code=req.corrected_source,
                filename=req.filename,
                source_revision_id=req.proposed_revision_id,
                stdin=tc.stdin,
                enable_trace=False,
            )
        )
        exit_ok = t_res.exit_code == tc.expected_exit_code
        out_ok = True
        if tc.expected_stdout_contains is not None:
            out_ok = tc.expected_stdout_contains in (t_res.stdout or "")
        passed = t_res.status == JobState.COMPLETED and exit_ok and out_ok
        reason = "Passed" if passed else (
            f"Expected exit {tc.expected_exit_code}, got {t_res.exit_code}"
            if not exit_ok
            else f"Expected stdout to contain {tc.expected_stdout_contains!r}"
        )
        test_outcomes.append(
            VerificationTestOutcome(
                name=tc.name,
                passed=passed,
                expected_exit_code=tc.expected_exit_code,
                actual_exit_code=t_res.exit_code,
                expected_stdout_contains=tc.expected_stdout_contains,
                actual_stdout=t_res.stdout,
                actual_stderr=t_res.stderr,
                job_id=t_res.job_id,
                reason=reason,
            )
        )

    tests_executed = len(test_outcomes)
    tests_passed = sum(1 for o in test_outcomes if o.passed)

    # Strict verification verdict rules: compilation alone NEVER equals VERIFIED!
    if not compilation_passed or not execution_passed:
        status = VerificationState.FAILED
        verdict = (
            "Verification FAILED: corrected code did not compile or exited with an error in the real sandbox."
        )
    elif tests_executed == 0:
        status = VerificationState.EXECUTED
        verdict = (
            "Corrected code compiled and executed cleanly (exit code 0), but NO explicit test cases were provided — "
            "logical correctness remains UNVERIFIED until tests pass."
        )
    elif tests_passed == tests_executed:
        status = VerificationState.VERIFIED
        verdict = f"VERIFIED: real sandbox execution succeeded and all {tests_passed}/{tests_executed} test case(s) passed."
    else:
        status = VerificationState.FAILED
        verdict = f"Verification FAILED: only {tests_passed}/{tests_executed} test case(s) passed in real sandbox execution."

    return DebugVerifyResponse(
        correction_id=req.correction_id,
        proposed_revision_id=req.proposed_revision_id,
        language_id=req.language_id,
        verification_status=status,
        compilation_passed=compilation_passed,
        execution_passed=execution_passed,
        tests_executed=tests_executed,
        tests_passed=tests_passed,
        job_id=base_res.job_id,
        stdout=base_res.stdout,
        stderr=base_res.stderr,
        compile_stderr=base_res.compile_stderr,
        exit_code=base_res.exit_code,
        test_outcomes=test_outcomes,
        verdict_explanation=verdict,
    )
