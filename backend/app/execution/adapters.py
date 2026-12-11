"""Twelve dedicated language-specific execution adapters."""

from __future__ import annotations

import json
import os
import re
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from app.execution.sandbox import run_in_sandbox
from app.models.common import ErrorCategory, StructuredError
from app.models.execution import JobState, SqlStatementResult, TraceEvent, TraceMode
from app.registry.languages import (
    resolve_bash_executable,
    resolve_python_executable,
    resolve_tsc_command,
)


@dataclass
class AdapterExecutionResult:
    status: JobState
    compilation_status: str
    runtime_status: str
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
    trace_events: list[TraceEvent] = field(default_factory=list)
    executed_lines: list[int] = field(default_factory=list)
    error_lines: list[int] = field(default_factory=list)
    stopped_lines: list[int] = field(default_factory=list)


def _extract_error_lines(text: str, lang_id: str) -> list[int]:
    lines: list[int] = []
    if not text:
        return lines
    patterns = {
        "python": [r'File ".*?", line (\d+)', r"line (\d+)"],
        "c": [r":(\d+):\d+:\s*(?:error|fatal error|warning)", r":(\d+):\s*error"],
        "cpp": [r":(\d+):\d+:\s*(?:error|fatal error|warning)", r":(\d+):\s*error"],
        "java": [r"\.java:(\d+):", r"at .*\(.*\.java:(\d+)\)"],
        "javascript": [r"\.js:(\d+)(?::\d+)?"],
        "typescript": [r"\.ts\((\d+),\d+\)", r"\.ts:(\d+):\d+", r"\.js:(\d+)(?::\d+)?"],
        "go": [r"\.go:(\d+)(?::\d+)?"],
        "rust": [r"-->\s*[^:]+:(\d+):\d+"],
        "php": [r"on line (\d+)"],
        "ruby": [r"\.rb:(\d+):"],
        "bash": [r"line (\d+):"],
        "sql": [],
    }
    for pat in patterns.get(lang_id, [r"line (\d+)"]):
        for m in re.finditer(pat, text):
            try:
                ln = int(m.group(1))
                if ln > 0 and ln not in lines:
                    lines.append(ln)
            except ValueError:
                pass
    return lines


def _sanitize_error_paths(text: str, workdir: Path) -> str:
    """Strip internal host temp paths from diagnostics before returning to client."""
    if not text:
        return text
    cleaned = text.replace(str(workdir), "/workspace").replace(str(workdir).replace("\\", "/"), "/workspace")
    return cleaned


class BaseLanguageAdapter(ABC):
    language_id: str = ""

    @abstractmethod
    def execute(
        self,
        source_code: str,
        filename: str,
        workdir: Path,
        stdin_data: str,
        timeout_sec: float,
        compile_timeout_sec: float,
        enable_trace: bool,
        on_state: Callable[[JobState], None],
    ) -> AdapterExecutionResult:
        raise NotImplementedError


class CAdapter(BaseLanguageAdapter):
    language_id = "c"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        gcc = shutil.which("gcc")
        if not gcc:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="GCC compiler is not available in the execution environment.",
                    recovery_guidance="Install GCC or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        exe_file = workdir / ("app.exe" if os.name == "nt" else "app")

        on_state(JobState.COMPILING)
        comp = run_in_sandbox(
            [gcc, "-O0", "-Wall", "-Wextra", "-g", str(src_file), "-o", str(exe_file)],
            workdir=workdir,
            timeout_sec=compile_timeout_sec,
        )
        comp_stderr = _sanitize_error_paths(comp.stderr, workdir)
        comp_stdout = _sanitize_error_paths(comp.stdout, workdir)

        if comp.timed_out:
            return AdapterExecutionResult(
                status=JobState.TIMED_OUT,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stdout=comp_stdout,
                compile_stderr=comp_stderr,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.TIMEOUT_ERROR,
                error=StructuredError(
                    category=ErrorCategory.TIMEOUT_ERROR,
                    message="C compilation timed out.",
                    recovery_guidance="Simplify template/macro expansion or reduce file size.",
                ),
            )

        if comp.exit_code != 0 or not exe_file.exists():
            err_lines = _extract_error_lines(comp_stderr, "c")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stdout=comp_stdout,
                compile_stderr=comp_stderr,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="C compilation failed.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix the GCC compiler errors reported above and re-run.",
                ),
            )

        on_state(JobState.RUNNING)
        run = run_in_sandbox([str(exe_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="c",
            compile_status="SUCCEEDED",
            compile_stdout=comp_stdout,
            compile_stderr=comp_stderr,
            compile_duration_ms=comp.duration_ms,
        )


class CppAdapter(BaseLanguageAdapter):
    language_id = "cpp"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        gpp = shutil.which("g++")
        if not gpp:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="G++ compiler is not available in the execution environment.",
                    recovery_guidance="Install G++ or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        exe_file = workdir / ("app.exe" if os.name == "nt" else "app")

        on_state(JobState.COMPILING)
        comp = run_in_sandbox(
            [gpp, "-O0", "-Wall", "-Wextra", "-g", str(src_file), "-o", str(exe_file)],
            workdir=workdir,
            timeout_sec=compile_timeout_sec,
        )
        comp_stderr = _sanitize_error_paths(comp.stderr, workdir)
        comp_stdout = _sanitize_error_paths(comp.stdout, workdir)

        if comp.timed_out:
            return AdapterExecutionResult(
                status=JobState.TIMED_OUT,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stdout=comp_stdout,
                compile_stderr=comp_stderr,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.TIMEOUT_ERROR,
                error=StructuredError(
                    category=ErrorCategory.TIMEOUT_ERROR,
                    message="C++ compilation timed out.",
                    recovery_guidance="Simplify compilation unit and try again.",
                ),
            )

        if comp.exit_code != 0 or not exe_file.exists():
            err_lines = _extract_error_lines(comp_stderr, "cpp")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stdout=comp_stdout,
                compile_stderr=comp_stderr,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="C++ compilation failed.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix the G++ compiler errors reported above and re-run.",
                ),
            )

        on_state(JobState.RUNNING)
        run = run_in_sandbox([str(exe_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="cpp",
            compile_status="SUCCEEDED",
            compile_stdout=comp_stdout,
            compile_stderr=comp_stderr,
            compile_duration_ms=comp.duration_ms,
        )


class PythonAdapter(BaseLanguageAdapter):
    language_id = "python"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        py = resolve_python_executable()
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")

        # Syntax check first (separate compilation/syntax stage)
        on_state(JobState.COMPILING)
        chk = run_in_sandbox(
            [py, "-B", "-m", "py_compile", str(src_file)],
            workdir=workdir,
            timeout_sec=compile_timeout_sec,
        )
        if chk.exit_code != 0:
            comp_stderr = _sanitize_error_paths(chk.stderr, workdir)
            err_lines = _extract_error_lines(comp_stderr, "python")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_stderr,
                exit_code=chk.exit_code,
                compile_duration_ms=chk.duration_ms,
                sandbox_mode=chk.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="Python syntax error detected before execution.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:10],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Check indentation, colons, parentheses, and Python syntax.",
                ),
            )

        on_state(JobState.RUNNING)
        trace_file = workdir / ".cp_trace.json"
        if enable_trace:
            tracer_script = Path(__file__).resolve().parent / "python_tracer.py"
            cmd = [py, "-B", str(tracer_script), str(src_file), str(trace_file)]
        else:
            cmd = [py, "-B", str(src_file)]

        run = run_in_sandbox(cmd, workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        result = _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="python",
            compile_status="SUCCEEDED",
            compile_duration_ms=chk.duration_ms,
        )

        # Parse real sys.settrace events if available
        if enable_trace and trace_file.is_file():
            try:
                raw_events = json.loads(trace_file.read_text(encoding="utf-8"))
                trace_events = [TraceEvent(**ev) for ev in raw_events]
                result.trace_events = trace_events
                result.trace_mode = TraceMode.RUNTIME_OBSERVED
                result.executed_lines = sorted({ev.line for ev in trace_events if ev.event_type in ("line", "call")})
                result.stopped_lines = sorted({ev.line for ev in trace_events if ev.event_type == "return"})
                exc_lines = sorted({ev.line for ev in trace_events if ev.event_type == "exception"})
                for ln in exc_lines:
                    if ln not in result.error_lines:
                        result.error_lines.append(ln)
            except Exception:
                pass

        return result


class JavaAdapter(BaseLanguageAdapter):
    language_id = "java"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        javac = shutil.which("javac")
        java = shutil.which("java")
        if not javac or not java:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Java JDK (javac/java) is not installed in the execution environment.",
                    recovery_guidance="Install OpenJDK 17+ or run CODEPILOT with the Docker sandbox.",
                ),
            )

        # Extract public class name; fall back to Main only when compatible
        pub_match = re.search(r"\bpublic\s+class\s+([A-Za-z_][A-Za-z0-9_]*)", source_code)
        any_match = re.search(r"\bclass\s+([A-Za-z_][A-Za-z0-9_]*)", source_code)
        if pub_match:
            class_name = pub_match.group(1)
            target_filename = f"{class_name}.java"
        elif any_match:
            class_name = any_match.group(1)
            target_filename = filename if filename.endswith(".java") else f"{class_name}.java"
        else:
            class_name = "Main"
            target_filename = "Main.java"

        src_file = workdir / target_filename
        src_file.write_text(source_code, encoding="utf-8")

        on_state(JobState.COMPILING)
        comp = run_in_sandbox([javac, str(src_file)], workdir=workdir, timeout_sec=compile_timeout_sec)
        comp_stderr = _sanitize_error_paths(comp.stderr, workdir)
        if comp.exit_code != 0:
            err_lines = _extract_error_lines(comp_stderr, "java")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_stderr,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="Java compilation failed.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix javac errors and ensure public class matches filename.",
                ),
            )

        on_state(JobState.RUNNING)
        run = run_in_sandbox([java, "-cp", str(workdir), class_name], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="java",
            compile_status="SUCCEEDED",
            compile_stderr=comp_stderr,
            compile_duration_ms=comp.duration_ms,
        )


class JavaScriptAdapter(BaseLanguageAdapter):
    language_id = "javascript"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        node = shutil.which("node")
        if not node:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="NOT_REQUIRED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Node.js runtime is not installed.",
                    recovery_guidance="Install Node.js 20+ to execute JavaScript.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        on_state(JobState.RUNNING)
        run = run_in_sandbox([node, str(src_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(run=run, workdir=workdir, lang_id="javascript", compile_status="NOT_REQUIRED")


class TypeScriptAdapter(BaseLanguageAdapter):
    language_id = "typescript"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        node = shutil.which("node")
        tsc_cmd = resolve_tsc_command()
        if not node or not tsc_cmd:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="TypeScript compiler (tsc) or Node.js is not available.",
                    recovery_guidance="Install TypeScript (`npm install typescript`) and Node.js.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        out_dir = workdir / "dist"
        out_dir.mkdir(exist_ok=True)

        on_state(JobState.COMPILING)
        comp = run_in_sandbox(
            [
                *tsc_cmd,
                str(src_file),
                "--target",
                "ES2020",
                "--module",
                "commonjs",
                "--strict",
                "--noEmitOnError",
                "--esModuleInterop",
                "--outDir",
                str(out_dir),
            ],
            workdir=workdir,
            timeout_sec=compile_timeout_sec,
        )
        comp_out = _sanitize_error_paths((comp.stdout + "\n" + comp.stderr).strip(), workdir)
        if comp.exit_code != 0:
            err_lines = _extract_error_lines(comp_out, "typescript")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_out,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="TypeScript compilation failed.",
                    diagnostics=[l for l in comp_out.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Resolve TypeScript type or syntax errors reported by tsc.",
                ),
            )

        js_file = out_dir / (Path(filename).stem + ".js")
        on_state(JobState.RUNNING)
        run = run_in_sandbox([node, str(js_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="typescript",
            compile_status="SUCCEEDED",
            compile_duration_ms=comp.duration_ms,
        )


class GoAdapter(BaseLanguageAdapter):
    language_id = "go"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        go_bin = shutil.which("go")
        if not go_bin:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Go toolchain is not installed in the execution environment.",
                    recovery_guidance="Install Go 1.22+ or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        exe_file = workdir / ("app.exe" if os.name == "nt" else "app")

        on_state(JobState.COMPILING)
        comp = run_in_sandbox(
            [go_bin, "build", "-o", str(exe_file), str(src_file)],
            workdir=workdir,
            timeout_sec=compile_timeout_sec,
            extra_env={"GOPROXY": "off", "GO111MODULE": "off"},
        )
        comp_stderr = _sanitize_error_paths(comp.stderr, workdir)
        if comp.exit_code != 0 or not exe_file.exists():
            err_lines = _extract_error_lines(comp_stderr, "go")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_stderr,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="Go build failed.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix Go compiler diagnostics (external module downloads are disabled).",
                ),
            )

        on_state(JobState.RUNNING)
        run = run_in_sandbox([str(exe_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="go",
            compile_status="SUCCEEDED",
            compile_duration_ms=comp.duration_ms,
        )


class RustAdapter(BaseLanguageAdapter):
    language_id = "rust"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        rustc = shutil.which("rustc")
        if not rustc:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Rust compiler (rustc) is not installed.",
                    recovery_guidance="Install Rust via rustup or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        exe_file = workdir / ("app.exe" if os.name == "nt" else "app")

        on_state(JobState.COMPILING)
        comp = run_in_sandbox([rustc, str(src_file), "-o", str(exe_file)], workdir=workdir, timeout_sec=compile_timeout_sec)
        comp_stderr = _sanitize_error_paths(comp.stderr, workdir)
        if comp.exit_code != 0 or not exe_file.exists():
            # Distinguish missing rustup toolchain (infrastructure) from user code error
            if "rustup could not choose" in comp_stderr or "Missing manifest in toolchain" in comp_stderr:
                return AdapterExecutionResult(
                    status=JobState.FAILED,
                    compilation_status="FAILED",
                    runtime_status="SKIPPED",
                    compile_stderr=comp_stderr,
                    exit_code=comp.exit_code,
                    compile_duration_ms=comp.duration_ms,
                    sandbox_mode=comp.sandbox_mode,
                    error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    error=StructuredError(
                        category=ErrorCategory.INFRASTRUCTURE_ERROR,
                        message="Rust toolchain is not properly configured on the host.",
                        diagnostics=[comp_stderr[:300]],
                        recovery_guidance="Run `rustup toolchain install stable` or use the Docker sandbox.",
                    ),
                )
            err_lines = _extract_error_lines(comp_stderr, "rust")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_stderr,
                exit_code=comp.exit_code,
                compile_duration_ms=comp.duration_ms,
                sandbox_mode=comp.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="Rust compilation failed.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:12],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix rustc diagnostics and re-run.",
                ),
            )

        on_state(JobState.RUNNING)
        run = run_in_sandbox([str(exe_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="rust",
            compile_status="SUCCEEDED",
            compile_duration_ms=comp.duration_ms,
        )


class PhpAdapter(BaseLanguageAdapter):
    language_id = "php"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        php = shutil.which("php")
        if not php:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="NOT_REQUIRED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="PHP CLI is not installed in the execution environment.",
                    recovery_guidance="Install PHP 8+ or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        on_state(JobState.RUNNING)
        run = run_in_sandbox([php, str(src_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(run=run, workdir=workdir, lang_id="php", compile_status="NOT_REQUIRED")


class RubyAdapter(BaseLanguageAdapter):
    language_id = "ruby"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        ruby = shutil.which("ruby")
        if not ruby:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="NOT_REQUIRED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Ruby interpreter is not installed in the execution environment.",
                    recovery_guidance="Install Ruby 3+ or start the CODEPILOT Docker sandbox.",
                ),
            )
        src_file = workdir / filename
        src_file.write_text(source_code, encoding="utf-8")
        on_state(JobState.RUNNING)
        run = run_in_sandbox([ruby, str(src_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec)
        return _finalize_runtime_result(run=run, workdir=workdir, lang_id="ruby", compile_status="NOT_REQUIRED")


class SqlAdapter(BaseLanguageAdapter):
    language_id = "sql"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        py = resolve_python_executable()
        src_file = workdir / filename
        db_file = workdir / "isolated_session.db"
        src_file.write_text(source_code, encoding="utf-8")

        runner = Path(__file__).resolve().parent / "sql_runner.py"
        on_state(JobState.RUNNING)
        run = run_in_sandbox([py, "-B", str(runner), str(src_file), str(db_file)], workdir=workdir, timeout_sec=timeout_sec)

        if run.timed_out:
            return AdapterExecutionResult(
                status=JobState.TIMED_OUT,
                compilation_status="NOT_REQUIRED",
                runtime_status="TIMED_OUT",
                duration_ms=run.duration_ms,
                sandbox_mode=run.sandbox_mode,
                sql_dialect="SQLite",
                error_category=ErrorCategory.TIMEOUT_ERROR,
                error=StructuredError(
                    category=ErrorCategory.TIMEOUT_ERROR,
                    message="SQL query execution timed out.",
                    recovery_guidance="Check for runaway recursive CTEs or large Cartesian joins.",
                ),
            )

        try:
            payload = json.loads(run.stdout or "{}")
        except json.JSONDecodeError:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="NOT_REQUIRED",
                runtime_status="FAILED",
                stdout=run.stdout,
                stderr=run.stderr or "SQL runner returned malformed output.",
                exit_code=run.exit_code,
                duration_ms=run.duration_ms,
                sandbox_mode=run.sandbox_mode,
                sql_dialect="SQLite",
                error_category=ErrorCategory.RUNTIME_ERROR,
                error=StructuredError(
                    category=ErrorCategory.RUNTIME_ERROR,
                    message="Failed to parse SQL execution response.",
                    recovery_guidance="Verify SQL syntax and try again.",
                ),
            )

        sql_results = [SqlStatementResult(**item) for item in payload.get("results", [])]
        ok = bool(payload.get("ok"))
        err_msg = payload.get("error")

        # Build human-readable tabular stdout summary as well
        text_lines: list[str] = [f"[SQLite {payload.get('sqlite_version', '')} — Isolated Temporary DB]"]
        for r in sql_results:
            if r.error:
                text_lines.append(f"Statement #{r.statement_index} ({r.statement_type}) ERROR: {r.error}")
            elif r.columns:
                text_lines.append(f"Statement #{r.statement_index} ({r.statement_type}) -> {r.row_count} row(s):")
                text_lines.append(" | ".join(r.columns))
                text_lines.append("-" * max(10, len(" | ".join(r.columns))))
                for row in r.rows[:25]:
                    text_lines.append(" | ".join(str(v) if v is not None else "NULL" for v in row))
            else:
                text_lines.append(f"Statement #{r.statement_index} ({r.statement_type}) OK ({r.rows_affected} row(s) affected)")

        if not ok:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="NOT_REQUIRED",
                runtime_status="FAILED",
                stdout="\n".join(text_lines),
                stderr=err_msg or "SQL execution error",
                exit_code=1,
                duration_ms=run.duration_ms,
                sandbox_mode=run.sandbox_mode,
                sql_results=sql_results,
                sql_dialect="SQLite",
                error_category=ErrorCategory.RUNTIME_ERROR,
                error=StructuredError(
                    category=ErrorCategory.RUNTIME_ERROR,
                    message=err_msg or "SQLite execution failed.",
                    diagnostics=[err_msg] if err_msg else [],
                    recovery_guidance="Review SQLite syntax, table/column names, and constraints.",
                ),
            )

        return AdapterExecutionResult(
            status=JobState.COMPLETED,
            compilation_status="NOT_REQUIRED",
            runtime_status="SUCCEEDED",
            stdout="\n".join(text_lines),
            stderr="",
            exit_code=0,
            duration_ms=run.duration_ms,
            sandbox_mode=run.sandbox_mode,
            sql_results=sql_results,
            sql_dialect="SQLite",
            trace_mode=TraceMode.INFERRED_EXECUTION,
        )


# Dangerous host-level commands blocked in restricted_process Bash mode
BASH_FORBIDDEN_PATTERNS = [
    (re.compile(r"\brm\s+-[a-zA-Z]*r[a-zA-Z]*f?\s+/(\s|$)"), "Recursive deletion of root filesystem is blocked."),
    (re.compile(r"(?:^|[;&|]\s*)(shutdown|reboot|halt|poweroff|mkfs|dd\s+if=|format\s+[a-z]:)\b", re.IGNORECASE | re.M), "System destructive command is blocked."),
    (re.compile(r"(?:^|[;&|]\s*)(curl|wget|nc|ncat|ssh|scp|ftp|telnet|powershell|cmd\.exe|reg\s+add|net\s+user)\b", re.IGNORECASE | re.M), "Network/host-escalation command is blocked in sandbox."),
    (re.compile(r"(/etc/passwd|/etc/shadow|/proc/|C:\\Windows|C:/Windows|/\.ssh|/\.aws|/\.env)", re.IGNORECASE), "Access to sensitive host paths is blocked in sandbox."),
    (re.compile(r":\(\)\s*\{\s*:\|:\s*&\s*\}\s*;"), "Fork bomb pattern is blocked."),
]


class BashAdapter(BaseLanguageAdapter):
    language_id = "bash"

    def execute(self, source_code, filename, workdir, stdin_data, timeout_sec, compile_timeout_sec, enable_trace, on_state):
        bash = resolve_bash_executable()
        if not bash:
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
                error=StructuredError(
                    category=ErrorCategory.INFRASTRUCTURE_ERROR,
                    message="Bash shell is not available in the execution environment.",
                    recovery_guidance="Install Git Bash or run CODEPILOT inside the Docker sandbox.",
                ),
            )

        # Enforce sandbox security policy on dangerous host operations
        for pattern, reason in BASH_FORBIDDEN_PATTERNS:
            if pattern.search(source_code):
                return AdapterExecutionResult(
                    status=JobState.FAILED,
                    compilation_status="SKIPPED",
                    runtime_status="SKIPPED",
                    stderr=f"Security policy violation: {reason}",
                    exit_code=126,
                    error_category=ErrorCategory.VALIDATION_ERROR,
                    error=StructuredError(
                        category=ErrorCategory.VALIDATION_ERROR,
                        message=f"Blocked unsafe shell operation: {reason}",
                        recovery_guidance="Remove restricted host/network commands and operate only inside the temporary workspace.",
                    ),
                )

        # Normalize CRLF to LF for bash compatibility
        normalized = source_code.replace("\r\n", "\n")
        src_file = workdir / filename
        src_file.write_text(normalized, encoding="utf-8", newline="\n")

        on_state(JobState.COMPILING)
        chk = run_in_sandbox([bash, "-n", str(src_file)], workdir=workdir, timeout_sec=compile_timeout_sec)
        if chk.exit_code != 0:
            comp_stderr = _sanitize_error_paths(chk.stderr, workdir)
            err_lines = _extract_error_lines(comp_stderr, "bash")
            return AdapterExecutionResult(
                status=JobState.FAILED,
                compilation_status="FAILED",
                runtime_status="SKIPPED",
                compile_stderr=comp_stderr,
                exit_code=chk.exit_code,
                compile_duration_ms=chk.duration_ms,
                sandbox_mode=chk.sandbox_mode,
                error_category=ErrorCategory.COMPILATION_ERROR,
                error_lines=err_lines,
                error=StructuredError(
                    category=ErrorCategory.COMPILATION_ERROR,
                    message="Bash syntax error detected.",
                    diagnostics=[l for l in comp_stderr.splitlines() if l.strip()][:10],
                    line_number=err_lines[0] if err_lines else None,
                    recovery_guidance="Fix shell syntax (quotes, if/fi, for/done) and re-run.",
                ),
            )

        on_state(JobState.RUNNING)
        bash_dir = str(Path(bash).parent)
        bash_env = {"PATH": f"{bash_dir}{os.pathsep}{os.environ.get('PATH', '')}"}
        run = run_in_sandbox([bash, str(src_file)], workdir=workdir, stdin_data=stdin_data, timeout_sec=timeout_sec, extra_env=bash_env)
        return _finalize_runtime_result(
            run=run,
            workdir=workdir,
            lang_id="bash",
            compile_status="SUCCEEDED",
            compile_duration_ms=chk.duration_ms,
        )


def _finalize_runtime_result(
    run,
    workdir: Path,
    lang_id: str,
    compile_status: str,
    compile_stdout: str = "",
    compile_stderr: str = "",
    compile_duration_ms: float = 0.0,
) -> AdapterExecutionResult:
    stdout = _sanitize_error_paths(run.stdout, workdir)
    stderr = _sanitize_error_paths(run.stderr, workdir)

    if run.timed_out:
        return AdapterExecutionResult(
            status=JobState.TIMED_OUT,
            compilation_status=compile_status,
            runtime_status="TIMED_OUT",
            compile_stdout=compile_stdout,
            compile_stderr=compile_stderr,
            stdout=stdout,
            stderr=stderr or "Execution exceeded time limit and was terminated.",
            exit_code=run.exit_code,
            duration_ms=run.duration_ms,
            compile_duration_ms=compile_duration_ms,
            output_truncated=run.output_truncated,
            sandbox_mode=run.sandbox_mode,
            error_category=ErrorCategory.TIMEOUT_ERROR,
            error=StructuredError(
                category=ErrorCategory.TIMEOUT_ERROR,
                message=f"Execution timed out after {run.duration_ms:.0f}ms.",
                recovery_guidance="Check for infinite loops, blocking stdin reads, or heavy computations.",
            ),
        )

    if run.exit_code != 0:
        err_lines = _extract_error_lines(stderr, lang_id)
        # Detect JavaScript/PHP/Ruby syntax errors reported at runtime
        is_syntax = any(k in stderr for k in ("SyntaxError", "Parse error", "unexpected token"))
        category = ErrorCategory.COMPILATION_ERROR if is_syntax else ErrorCategory.RUNTIME_ERROR
        return AdapterExecutionResult(
            status=JobState.FAILED,
            compilation_status=compile_status,
            runtime_status="FAILED",
            compile_stdout=compile_stdout,
            compile_stderr=compile_stderr,
            stdout=stdout,
            stderr=stderr,
            exit_code=run.exit_code,
            duration_ms=run.duration_ms,
            compile_duration_ms=compile_duration_ms,
            output_truncated=run.output_truncated,
            sandbox_mode=run.sandbox_mode,
            error_category=category,
            error_lines=err_lines,
            error=StructuredError(
                category=category,
                message=f"Program exited with non-zero status ({run.exit_code}).",
                diagnostics=[l for l in stderr.splitlines() if l.strip()][:12],
                line_number=err_lines[0] if err_lines else None,
                recovery_guidance="Inspect stderr diagnostics and fix the failing statement.",
            ),
        )

    return AdapterExecutionResult(
        status=JobState.COMPLETED,
        compilation_status=compile_status,
        runtime_status="SUCCEEDED",
        compile_stdout=compile_stdout,
        compile_stderr=compile_stderr,
        stdout=stdout,
        stderr=stderr,
        exit_code=0,
        duration_ms=run.duration_ms,
        compile_duration_ms=compile_duration_ms,
        output_truncated=run.output_truncated,
        sandbox_mode=run.sandbox_mode,
        trace_mode=TraceMode.STATIC_ANALYSIS,
    )


ADAPTERS: dict[str, BaseLanguageAdapter] = {
    "c": CAdapter(),
    "cpp": CppAdapter(),
    "python": PythonAdapter(),
    "java": JavaAdapter(),
    "javascript": JavaScriptAdapter(),
    "typescript": TypeScriptAdapter(),
    "go": GoAdapter(),
    "rust": RustAdapter(),
    "php": PhpAdapter(),
    "ruby": RubyAdapter(),
    "sql": SqlAdapter(),
    "bash": BashAdapter(),
}
