"""Cross-file AST dependency graph, root-cause analysis, and multi-file correction engine."""

from __future__ import annotations

import ast
import difflib
import posixpath
import re
import uuid
from typing import Any, Optional

from pydantic import BaseModel, Field

from app.ai.provider import call_llm_json, is_external_ai_configured


class ProjectFileInput(BaseModel):
    path: str
    content: str
    language_id: str = "python"


class RootCauseIssue(BaseModel):
    issue_id: str
    title: str
    category: str
    severity: str  # CONFIRMED_ERROR | STRONGLY_SUSPECTED | POTENTIAL_RISK
    confidence: float
    error_location: dict[str, Any]  # {file, line}
    root_cause_location: dict[str, Any]  # {file, line}
    affected_files: list[str] = Field(default_factory=list)
    dependency_chain: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    recommended_correction: str
    uncertainty_note: Optional[str] = None


class MultiFilePatch(BaseModel):
    path: str
    original_content: str
    proposed_content: str
    unified_diff: str
    reason: str
    has_changes: bool


class CrossFileAnalysisResponse(BaseModel):
    provider_used: str
    dependency_graph: dict[str, list[str]]
    circular_dependencies: list[list[str]]
    symbol_index_summary: dict[str, list[str]]
    issues: list[RootCauseIssue]
    proposed_patches: list[MultiFilePatch] = Field(default_factory=list)
    summary: str


def _module_candidates_for_py(importing_path: str, mod_name: str, all_paths: set[str]) -> Optional[str]:
    mod_rel = mod_name.replace(".", "/")
    parent = posixpath.dirname(importing_path)
    candidates = [
        f"{mod_rel}.py",
        f"{mod_rel}/__init__.py",
    ]
    if parent:
        candidates.insert(0, posixpath.join(parent, f"{mod_rel}.py"))
        candidates.insert(1, posixpath.join(parent, f"{mod_rel}/__init__.py"))
    for c in candidates:
        norm = posixpath.normpath(c)
        if norm in all_paths:
            return norm
    return None


def _find_cycles(graph: dict[str, list[str]]) -> list[list[str]]:
    cycles: list[list[str]] = []
    visited: set[str] = set()
    stack: list[str] = []
    in_stack: set[str] = set()

    def dfs(node: str) -> None:
        visited.add(node)
        stack.append(node)
        in_stack.add(node)
        for nxt in graph.get(node, []):
            if nxt not in visited:
                dfs(nxt)
            elif nxt in in_stack:
                idx = stack.index(nxt)
                cyc = stack[idx:] + [nxt]
                if cyc not in cycles:
                    cycles.append(cyc)
        stack.pop()
        in_stack.remove(node)

    for n in sorted(graph.keys()):
        if n not in visited:
            dfs(n)
    return cycles


def analyze_cross_file_project(
    files: list[ProjectFileInput],
    stderr: str = "",
    compile_stderr: str = "",
    entry_point: Optional[str] = None,
) -> tuple[dict[str, list[str]], list[list[str]], dict[str, list[str]], list[RootCauseIssue], list[MultiFilePatch]]:
    """Build real AST/import dependency graph and identify evidence-backed cross-file root causes."""
    file_map = {f.path: f for f in files}
    all_paths = set(file_map.keys())
    dep_graph: dict[str, list[str]] = {p: [] for p in sorted(all_paths)}

    # Symbol index: path -> {func_name: {line, min_args, max_args}}
    py_defs: dict[str, dict[str, dict[str, Any]]] = {}
    py_trees: dict[str, ast.Module] = {}
    symbol_summary: dict[str, list[str]] = {}
    issues: list[RootCauseIssue] = []
    patches: list[MultiFilePatch] = []

    # 1. Parse all Python files with real stdlib AST
    for p, f in file_map.items():
        if p.endswith(".py") or f.language_id == "python":
            py_defs[p] = {}
            symbol_summary[p] = []
            try:
                tree = ast.parse(f.content, filename=p)
                py_trees[p] = tree
                for node in tree.body:
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        n_args = len(node.args.args)
                        n_defaults = len(node.args.defaults)
                        has_vararg = node.args.vararg is not None
                        py_defs[p][node.name] = {
                            "line": node.lineno,
                            "min_args": n_args - n_defaults,
                            "max_args": None if has_vararg else n_args,
                            "kind": "function",
                        }
                        symbol_summary[p].append(f"def {node.name}({', '.join(a.arg for a in node.args.args)})")
                    elif isinstance(node, ast.ClassDef):
                        py_defs[p][node.name] = {"line": node.lineno, "min_args": 0, "max_args": None, "kind": "class"}
                        symbol_summary[p].append(f"class {node.name}")
                    elif isinstance(node, ast.Assign):
                        for t in node.targets:
                            if isinstance(t, ast.Name):
                                py_defs[p][t.id] = {"line": node.lineno, "kind": "variable"}
                                symbol_summary[p].append(f"var {t.id}")
            except SyntaxError as exc:
                issues.append(
                    RootCauseIssue(
                        issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                        title=f"Syntax Error in {p}",
                        category="SYNTAX_ERROR",
                        severity="CONFIRMED_ERROR",
                        confidence=0.99,
                        error_location={"file": p, "line": exc.lineno},
                        root_cause_location={"file": p, "line": exc.lineno},
                        affected_files=[p],
                        dependency_chain=[p],
                        evidence=[f"Python AST SyntaxError in {p} line {exc.lineno}: {exc.msg}"],
                        recommended_correction=f"Fix Python syntax error in {p} at line {exc.lineno}.",
                    )
                )
        else:
            # JS/TS/C/C++ import & include edge extraction
            symbol_summary[p] = []
            for m in re.finditer(r'(?:import\s+.*?from\s+|require\s*\(\s*)["\'](\.[^"\']+)["\']', f.content):
                rel = m.group(1)
                parent = posixpath.dirname(p)
                for ext in ("", ".js", ".ts", "/index.js", "/index.ts"):
                    cand = posixpath.normpath(posixpath.join(parent, rel + ext))
                    if cand in all_paths and cand not in dep_graph[p]:
                        dep_graph[p].append(cand)
                        break
            for m in re.finditer(r'#include\s*"([^"]+)"', f.content):
                rel = m.group(1)
                cand = posixpath.normpath(posixpath.join(posixpath.dirname(p), rel))
                if cand in all_paths and cand not in dep_graph[p]:
                    dep_graph[p].append(cand)

    # 2. Check Python cross-file imports, missing symbols, and signature mismatches
    for p, tree in py_trees.items():
        # Map local alias -> (target_file, original_symbol_name)
        imported_symbols: dict[str, tuple[str, str]] = {}
        imported_modules: dict[str, str] = {}

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    target = _module_candidates_for_py(p, alias.name, all_paths)
                    if target:
                        if target not in dep_graph[p]:
                            dep_graph[p].append(target)
                        imported_modules[alias.asname or alias.name] = target

            elif isinstance(node, ast.ImportFrom) and node.module:
                target = _module_candidates_for_py(p, node.module, all_paths)
                if target:
                    if target not in dep_graph[p]:
                        dep_graph[p].append(target)
                    target_defs = py_defs.get(target, {})
                    for alias in node.names:
                        if alias.name == "*":
                            continue
                        if alias.name not in target_defs:
                            close = difflib.get_close_matches(alias.name, list(target_defs.keys()), n=1, cutoff=0.6)
                            suggestion = (
                                f"Symbol '{alias.name}' does not exist in '{target}'. Did you mean '{close[0]}'?"
                                if close
                                else f"Define '{alias.name}' in '{target}' or update the import in '{p}' line {node.lineno}."
                            )
                            issues.append(
                                RootCauseIssue(
                                    issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                                    title=f"Missing Imported Symbol '{alias.name}' from {target}",
                                    category="CROSS_FILE_IMPORT_ERROR",
                                    severity="CONFIRMED_ERROR",
                                    confidence=0.97,
                                    error_location={"file": p, "line": node.lineno},
                                    root_cause_location={"file": target, "line": target_defs[close[0]]["line"] if close else 1},
                                    affected_files=[p, target],
                                    dependency_chain=[p, target],
                                    evidence=[
                                        f"{p}:{node.lineno} imports '{alias.name}' from '{node.module}' ({target}).",
                                        f"AST inspection of '{target}' found symbols: {sorted(target_defs.keys())}.",
                                    ],
                                    recommended_correction=suggestion,
                                )
                            )
                            # Propose safe multi-file patch if close match exists!
                            if close:
                                old_src = file_map[p].content
                                new_src = re.sub(rf"\b{re.escape(alias.name)}\b", close[0], old_src)
                                if new_src != old_src:
                                    udiff = "\n".join(
                                        difflib.unified_diff(
                                            old_src.splitlines(),
                                            new_src.splitlines(),
                                            fromfile=f"a/{p}",
                                            tofile=f"b/{p}",
                                            lineterm="",
                                        )
                                    )
                                    patches.append(
                                        MultiFilePatch(
                                            path=p,
                                            original_content=old_src,
                                            proposed_content=new_src,
                                            unified_diff=udiff,
                                            reason=f"Align imported symbol '{alias.name}' with defined symbol '{close[0]}' in '{target}'.",
                                            has_changes=True,
                                        )
                                    )
                        else:
                            imported_symbols[alias.asname or alias.name] = (target, alias.name)

        # Check cross-file function call arity mismatches
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            target_info: Optional[tuple[str, str]] = None
            if isinstance(node.func, ast.Name) and node.func.id in imported_symbols:
                target_info = imported_symbols[node.func.id]
            elif (
                isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id in imported_modules
            ):
                target_file = imported_modules[node.func.value.id]
                target_info = (target_file, node.func.attr)

            if not target_info:
                continue
            t_file, t_sym = target_info
            t_defs = py_defs.get(t_file, {})
            if t_sym not in t_defs:
                issues.append(
                    RootCauseIssue(
                        issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                        title=f"Undefined Cross-File Function '{t_sym}' in {t_file}",
                        category="UNDEFINED_CROSS_FILE_SYMBOL",
                        severity="CONFIRMED_ERROR",
                        confidence=0.96,
                        error_location={"file": p, "line": node.lineno},
                        root_cause_location={"file": t_file, "line": 1},
                        affected_files=[p, t_file],
                        dependency_chain=[p, t_file],
                        evidence=[f"{p}:{node.lineno} calls '{t_sym}()', which is not defined in '{t_file}'."],
                        recommended_correction=f"Implement '{t_sym}' in '{t_file}' or fix the call in '{p}:{node.lineno}'.",
                    )
                )
                continue

            sig = t_defs[t_sym]
            if sig.get("kind") == "function" and not node.keywords and not any(isinstance(a, ast.Starred) for a in node.args):
                n_passed = len(node.args)
                min_a = sig["min_args"]
                max_a = sig["max_args"]
                if n_passed < min_a or (max_a is not None and n_passed > max_a):
                    issues.append(
                        RootCauseIssue(
                            issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                            title=f"Signature Mismatch Calling {t_sym}() Across Files",
                            category="CROSS_FILE_SIGNATURE_MISMATCH",
                            severity="CONFIRMED_ERROR",
                            confidence=0.98,
                            error_location={"file": p, "line": node.lineno},
                            root_cause_location={"file": t_file, "line": sig["line"]},
                            affected_files=[p, t_file],
                            dependency_chain=[p, t_file],
                            evidence=[
                                f"{p}:{node.lineno} passes {n_passed} positional argument(s) to '{t_sym}()'.",
                                f"{t_file}:{sig['line']} defines '{t_sym}' expecting {min_a}..{max_a} argument(s).",
                            ],
                            recommended_correction=(
                                f"Update the call in '{p}:{node.lineno}' to pass {min_a}..{max_a} argument(s), "
                                f"or adjust '{t_sym}' parameters in '{t_file}:{sig['line']}'."
                            ),
                        )
                    )

    # 3. Circular dependency detection
    cycles = _find_cycles(dep_graph)
    for cyc in cycles:
        issues.append(
            RootCauseIssue(
                issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                title=f"Circular Import Cycle Detected ({' -> '.join(cyc)})",
                category="CIRCULAR_DEPENDENCY",
                severity="POTENTIAL_RISK",
                confidence=0.95,
                error_location={"file": cyc[0], "line": 1},
                root_cause_location={"file": cyc[-2], "line": 1},
                affected_files=list(dict.fromkeys(cyc)),
                dependency_chain=cyc,
                evidence=[f"Import graph cycle: {' -> '.join(cyc)}"],
                recommended_correction="Extract shared types/helpers into a third leaf module or defer the import inside a function.",
            )
        )

    # 4. Runtime multi-file traceback correlation (separate Error Location vs Root Cause)
    err_blob = (compile_stderr + "\n" + stderr).strip()
    if err_blob:
        frames = re.findall(r'File "([^"]+)", line (\d+)', err_blob)
        matched_frames: list[tuple[str, int]] = []
        for raw_f, ln_s in frames:
            norm_f = raw_f.replace("\\", "/")
            for p in all_paths:
                if norm_f.endswith(p) or norm_f.endswith(posixpath.basename(p)):
                    matched_frames.append((p, int(ln_s)))
                    break
        if len(matched_frames) >= 2:
            caller_f, caller_ln = matched_frames[0]
            root_f, root_ln = matched_frames[-1]
            last_err = next((l.strip() for l in reversed(err_blob.splitlines()) if l.strip()), "Runtime error")
            issues.append(
                RootCauseIssue(
                    issue_id=f"cf_{uuid.uuid4().hex[:8]}",
                    title=f"Cross-File Runtime Error: {last_err[:64]}",
                    category="CROSS_FILE_RUNTIME_ERROR",
                    severity="CONFIRMED_ERROR",
                    confidence=0.97,
                    error_location={"file": caller_f, "line": caller_ln},
                    root_cause_location={"file": root_f, "line": root_ln},
                    affected_files=list(dict.fromkeys(f for f, _ in matched_frames)),
                    dependency_chain=[f"{f}:{l}" for f, l in matched_frames],
                    evidence=[f"Runtime traceback: {' -> '.join(f'{f}:{l}' for f, l in matched_frames)}", f"Exception: {last_err}"],
                    recommended_correction=f"Inspect root-cause line {root_ln} in '{root_f}' and how '{caller_f}:{caller_ln}' invokes it.",
                )
            )

    return dep_graph, cycles, symbol_summary, issues, patches


async def run_cross_file_analysis(
    files: list[ProjectFileInput],
    stderr: str = "",
    compile_stderr: str = "",
    entry_point: Optional[str] = None,
) -> CrossFileAnalysisResponse:
    dep_graph, cycles, symbol_summary, issues, patches = analyze_cross_file_project(
        files=files,
        stderr=stderr,
        compile_stderr=compile_stderr,
        entry_point=entry_point,
    )
    provider = "deterministic-cross-file-ast"

    if is_external_ai_configured() and (issues or stderr or compile_stderr):
        sys_p = (
            "You are CODEPILOT's cross-file root-cause engine. Given the AST dependency graph, "
            "static findings, runtime stderr, and project files, return JSON with 'summary' (string)."
        )
        usr_p = (
            f"Dependency graph: {dep_graph}\n"
            f"Static issues: {[i.model_dump() for i in issues]}\n"
            f"Stderr: {stderr[:1000]}\n"
            f"Files: {[f.path for f in files]}"
        )
        llm_data, used_p, _ = await call_llm_json(sys_p, usr_p)
        if llm_data and isinstance(llm_data.get("summary"), str):
            provider = used_p
            summary = llm_data["summary"]
        else:
            summary = f"Analyzed {len(files)} file(s): found {len(issues)} cross-file issue(s) and {len(cycles)} cycle(s)."
    else:
        summary = (
            f"Analyzed {len(files)} file(s) with AST dependency mapping: "
            f"{len(issues)} issue(s), {len(cycles)} circular dependency cycle(s), {len(patches)} proposed patch(es)."
        )

    return CrossFileAnalysisResponse(
        provider_used=provider,
        dependency_graph=dep_graph,
        circular_dependencies=cycles,
        symbol_index_summary=symbol_summary,
        issues=issues,
        proposed_patches=patches,
        summary=summary,
    )
