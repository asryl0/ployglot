"""Performance profiling, static complexity estimation, and before/after benchmark service."""

from __future__ import annotations

import ast
import asyncio
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Optional

from app.execution.manager import execution_manager
from app.execution.sandbox import resolve_active_sandbox_mode, run_in_sandbox
from app.models.execution import ExecuteSubmitRequest
from app.registry.languages import resolve_python_executable, resolve_tsc_command
from app.security.code_guard import inspect_source_for_sandbox_escape


def _safe_profile_filename(filename: str, expected_ext: str, default_name: str) -> str:
    """Strip any directory components to prevent path traversal outside temp workdir."""
    base = Path((filename or "").replace("\\", "/")).name
    if not base or base in (".", "..") or not base.endswith(expected_ext):
        return default_name
    return base


def _estimate_python_complexity(source_code: str) -> dict[str, Any]:
    """Static complexity heuristic — ALWAYS clearly labeled STATIC_ESTIMATE, never measured."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return {
            "source": "STATIC_ESTIMATE",
            "estimated_time_complexity": "Unknown (syntax error)",
            "estimated_space_complexity": "Unknown",
            "max_loop_nesting": 0,
            "recursive_functions": [],
            "bottleneck_hints": [],
        }

    max_depth = 0
    recursive_fns: list[str] = []
    hints: list[dict[str, Any]] = []

    def walk_loops(node: ast.AST, depth: int = 0) -> None:
        nonlocal max_depth
        if isinstance(node, (ast.For, ast.While)):
            depth += 1
            if depth > max_depth:
                max_depth = depth
            if depth >= 2:
                hints.append(
                    {
                        "source": "STATIC_ESTIMATE",
                        "line": getattr(node, "lineno", 1),
                        "problem": f"Nested loop (depth {depth}) detected.",
                        "why_inefficient": "Nested iterations scale polynomially with input size.",
                        "proposed_improvement": "Consider hash-map lookups (dict/set), precomputation, or sorting to reduce inner-loop scans.",
                        "expected_benefit": "Can reduce O(n^2) to O(n) or O(n log n) depending on workload.",
                        "trade_off": "Slightly higher memory usage for auxiliary hash structures.",
                        "measured": False,
                    }
                )
        for ch in ast.iter_child_nodes(node):
            walk_loops(ch, depth)

    walk_loops(tree)

    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            calls = [
                c.func.id
                for c in ast.walk(node)
                if isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == node.name
            ]
            if len(calls) >= 2:
                recursive_fns.append(node.name)
                hints.append(
                    {
                        "source": "STATIC_ESTIMATE",
                        "line": node.lineno,
                        "problem": f"Multiple recursive calls inside '{node.name}()'.",
                        "why_inefficient": "Branching recursion without memoization can cause exponential O(2^n) recomputation.",
                        "proposed_improvement": "Use @functools.lru_cache or bottom-up dynamic programming.",
                        "expected_benefit": "Reduces repeated subproblem calls dramatically.",
                        "trade_off": "Cache memory proportional to distinct states.",
                        "measured": False,
                    }
                )

    if recursive_fns:
        time_est = "Potentially O(2^n) (unmemoized branching recursion)"
    elif max_depth == 0:
        time_est = "O(1)"
    elif max_depth == 1:
        time_est = "O(n)"
    elif max_depth == 2:
        time_est = "O(n^2)"
    else:
        time_est = f"O(n^{max_depth})"

    return {
        "source": "STATIC_ESTIMATE",
        "estimated_time_complexity": time_est,
        "estimated_space_complexity": "O(n) (heuristic — depends on allocations)",
        "max_loop_nesting": max_depth,
        "recursive_functions": recursive_fns,
        "bottleneck_hints": hints,
    }


async def profile_code(
    language_id: str,
    source_code: str,
    filename: str = "main.py",
    source_revision_id: str = "rev_prof",
    stdin: str = "",
    timeout_sec: float = 10.0,
) -> dict[str, Any]:
    lang = language_id.lower()
    static_est = _estimate_python_complexity(source_code) if lang == "python" else {
        "source": "STATIC_ESTIMATE",
        "estimated_time_complexity": "Static AST complexity estimator currently targets Python; wall-clock timing is measured.",
        "estimated_space_complexity": "UNAVAILABLE",
        "max_loop_nesting": None,
        "recursive_functions": [],
        "bottleneck_hints": [],
    }

    violation = inspect_source_for_sandbox_escape(lang, source_code, resolve_active_sandbox_mode())
    if violation:
        err_msg = f"Blocked by sandbox security policy: {violation}"
        return {
            "language_id": lang,
            "source_revision_id": source_revision_id,
            "measurement_mode": "BLOCKED_BY_SECURITY_POLICY",
            "profiling_available": True,
            "timed_out": False,
            "measured": {
                "duration_ms": 0.0,
                "peak_memory_kb": None,
                "current_memory_kb": None,
                "functions": [],
                "exit_code": 1,
                "stdout": "",
                "stderr": err_msg,
            },
            "static_complexity": static_est,
            "error": err_msg,
        }

    if lang == "python":
        workdir = Path(tempfile.mkdtemp(prefix="codepilot_prof_"))
        try:
            src_file = workdir / _safe_profile_filename(filename, ".py", "main.py")
            src_file.write_text(source_code, encoding="utf-8")
            report_file = workdir / "profile_report.json"
            worker = Path(__file__).resolve().parent / "python_profiler.py"
            py = resolve_python_executable()
            run = await asyncio.to_thread(
                run_in_sandbox,
                [py, "-B", str(worker), str(src_file), str(report_file)],
                workdir,
                stdin,
                timeout_sec,
            )
            if run.timed_out or not report_file.is_file():
                return {
                    "language_id": lang,
                    "source_revision_id": source_revision_id,
                    "measurement_mode": "MEASURED_RUNTIME",
                    "profiling_available": True,
                    "timed_out": run.timed_out,
                    "measured": {
                        "duration_ms": run.duration_ms,
                        "peak_memory_kb": None,
                        "current_memory_kb": None,
                        "functions": [],
                        "exit_code": run.exit_code,
                    },
                    "static_complexity": static_est,
                    "error": "Profiling timed out or exited before report generation." if run.timed_out else run.stderr,
                }
            data = json.loads(report_file.read_text(encoding="utf-8"))
            return {
                "language_id": lang,
                "source_revision_id": source_revision_id,
                "measurement_mode": "MEASURED_RUNTIME (cProfile + tracemalloc)",
                "profiling_available": True,
                "timed_out": False,
                "measured": {
                    "duration_ms": data["duration_ms"],
                    "peak_memory_kb": data["peak_memory_kb"],
                    "current_memory_kb": data["current_memory_kb"],
                    "functions": data["functions"],
                    "exit_code": data["exit_code"],
                    "stdout": data["stdout"],
                    "stderr": data["stderr"],
                },
                "static_complexity": static_est,
                "error": data.get("error"),
            }
        finally:
            shutil.rmtree(workdir, ignore_errors=True)

    # JavaScript real Node.js hrtime + heap/RSS memory profiling
    if lang == "javascript":
        node = shutil.which("node")
        if node:
            workdir = Path(tempfile.mkdtemp(prefix="codepilot_jsprof_"))
            try:
                src_file = workdir / _safe_profile_filename(filename, ".js", "main.js")
                src_file.write_text(source_code, encoding="utf-8")
                report_file = workdir / "js_profile.json"
                worker = Path(__file__).resolve().parent / "js_profiler.cjs"
                run = await asyncio.to_thread(
                    run_in_sandbox,
                    [node, str(worker), str(src_file), str(report_file)],
                    workdir,
                    stdin,
                    timeout_sec,
                )
                if not run.timed_out and report_file.is_file():
                    data = json.loads(report_file.read_text(encoding="utf-8"))
                    return {
                        "language_id": lang,
                        "source_revision_id": source_revision_id,
                        "measurement_mode": "MEASURED_RUNTIME (Node.js hrtime + process.memoryUsage)",
                        "profiling_available": True,
                        "timed_out": False,
                        "measured": {
                            "duration_ms": data["duration_ms"],
                            "peak_memory_kb": data["peak_memory_kb"],
                            "current_memory_kb": data["current_memory_kb"],
                            "functions": [],
                            "exit_code": data["exit_code"],
                            "stdout": data["stdout"],
                            "stderr": data["stderr"],
                        },
                        "static_complexity": static_est,
                        "error": data.get("error"),
                    }
            finally:
                shutil.rmtree(workdir, ignore_errors=True)

    # TypeScript real compilation (tsc -> dist/) + Node.js hrtime + heap/RSS memory profiling
    if lang == "typescript":
        node = shutil.which("node")
        tsc_cmd = resolve_tsc_command()
        if node and tsc_cmd:
            workdir = Path(tempfile.mkdtemp(prefix="codepilot_tsprof_"))
            try:
                src_file = workdir / _safe_profile_filename(filename, ".ts", "main.ts")
                src_file.write_text(source_code, encoding="utf-8")
                out_dir = workdir / "dist"
                out_dir.mkdir(exist_ok=True)

                comp = await asyncio.to_thread(
                    run_in_sandbox,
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
                    workdir,
                    "",
                    max(timeout_sec, 15.0),
                )
                if comp.timed_out or comp.exit_code != 0:
                    comp_err = (comp.stdout + "\n" + comp.stderr).strip()
                    return {
                        "language_id": lang,
                        "source_revision_id": source_revision_id,
                        "measurement_mode": "MEASURED_RUNTIME (TypeScript tsc + Node.js hrtime + process.memoryUsage)",
                        "profiling_available": True,
                        "timed_out": comp.timed_out,
                        "measured": {
                            "duration_ms": 0.0,
                            "compile_duration_ms": comp.duration_ms,
                            "peak_memory_kb": None,
                            "current_memory_kb": None,
                            "functions": [],
                            "exit_code": comp.exit_code,
                            "stdout": "",
                            "stderr": comp_err,
                        },
                        "static_complexity": static_est,
                        "error": "TypeScript compilation timed out." if comp.timed_out else (comp_err or "TypeScript compilation failed."),
                    }

                js_file = out_dir / (src_file.stem + ".js")
                report_file = workdir / "ts_profile.json"
                worker = Path(__file__).resolve().parent / "js_profiler.cjs"
                run = await asyncio.to_thread(
                    run_in_sandbox,
                    [node, str(worker), str(js_file), str(report_file)],
                    workdir,
                    stdin,
                    timeout_sec,
                )
                if not run.timed_out and report_file.is_file():
                    data = json.loads(report_file.read_text(encoding="utf-8"))
                    return {
                        "language_id": lang,
                        "source_revision_id": source_revision_id,
                        "measurement_mode": "MEASURED_RUNTIME (TypeScript tsc + Node.js hrtime + process.memoryUsage)",
                        "profiling_available": True,
                        "timed_out": False,
                        "measured": {
                            "duration_ms": data["duration_ms"],
                            "compile_duration_ms": comp.duration_ms,
                            "peak_memory_kb": data["peak_memory_kb"],
                            "current_memory_kb": data["current_memory_kb"],
                            "functions": [],
                            "exit_code": data["exit_code"],
                            "stdout": data["stdout"],
                            "stderr": data["stderr"],
                        },
                        "static_complexity": static_est,
                        "error": data.get("error"),
                    }
            finally:
                shutil.rmtree(workdir, ignore_errors=True)

    # Non-Python/JS/TS available languages: honest real wall-clock measurement via existing sandbox
    safe_fallback_name = Path((filename or "").replace("\\", "/")).name or "main"
    if safe_fallback_name in (".", ".."):
        safe_fallback_name = "main"
    exec_res = await execution_manager.execute_and_wait(
        ExecuteSubmitRequest(
            language_id=lang,
            source_code=source_code,
            filename=safe_fallback_name,
            source_revision_id=source_revision_id,
            stdin=stdin,
            timeout_sec=timeout_sec,
            enable_trace=False,
        )
    )
    return {
        "language_id": lang,
        "source_revision_id": source_revision_id,
        "measurement_mode": "MEASURED_WALL_CLOCK_ONLY",
        "profiling_available": True,
        "timed_out": exec_res.status.value == "TIMED_OUT",
        "measured": {
            "duration_ms": exec_res.duration_ms,
            "compile_duration_ms": exec_res.compile_duration_ms,
            "peak_memory_kb": None,
            "current_memory_kb": None,
            "functions": [],
            "exit_code": exec_res.exit_code,
            "stdout": exec_res.stdout,
            "stderr": exec_res.stderr,
            "note": f"Per-function CPU and memory profiling is unavailable for {lang.upper()} on this host; wall-clock duration is genuinely measured.",
        },
        "static_complexity": static_est,
        "error": exec_res.error.message if exec_res.error else None,
    }


async def compare_performance(
    language_id: str,
    original_source: str,
    optimized_source: str,
    filename: str = "main.py",
    stdin: str = "",
) -> dict[str, Any]:
    before = await profile_code(language_id, original_source, filename, "bench_before", stdin)
    after = await profile_code(language_id, optimized_source, filename, "bench_after", stdin)

    b_ms = before["measured"]["duration_ms"] or 0.0
    a_ms = after["measured"]["duration_ms"] or 0.0
    speedup = round(b_ms / a_ms, 2) if (a_ms > 0 and b_ms > 0) else None
    delta_ms = round(a_ms - b_ms, 3)

    b_mem = before["measured"].get("peak_memory_kb")
    a_mem = after["measured"].get("peak_memory_kb")
    mem_delta = round(a_mem - b_mem, 2) if (b_mem is not None and a_mem is not None) else None

    return {
        "language_id": language_id,
        "before": before,
        "after": after,
        "comparison": {
            "source": "MEASURED_RUNTIME",
            "duration_delta_ms": delta_ms,
            "speedup_factor": speedup,
            "peak_memory_delta_kb": mem_delta,
            "outputs_match": before["measured"].get("stdout") == after["measured"].get("stdout"),
        },
    }
