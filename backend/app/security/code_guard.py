"""Pre-flight static sandbox-escape & host-protection guard for restricted_process execution mode."""

from __future__ import annotations

import ast
import re
from typing import Optional

from app.logging_config import audit_log

_BLOCKED_PYTHON_NAMES = frozenset({"__import__", "getattr", "eval", "exec", "compile"})
_BLOCKED_PYTHON_ATTRS = frozenset({"__import__", "getattr", "eval", "exec", "compile", "import_module"})

# Patterns blocked in restricted_process mode to prevent host escape, credential theft, and fork bombs
HOST_SENSITIVE_PATHS = re.compile(
    r"(/etc/passwd|/etc/shadow|/proc/self|/proc/\d+|C:\\\\?Windows|C:/Windows|/\.ssh|/\.aws|id_rsa|codepilot\.db)",
    re.IGNORECASE,
)

LANGUAGE_GUARDS: dict[str, list[tuple[re.Pattern[str], str]]] = {
    "python": [
        (re.compile(r"\b(os\.system|os\.popen|os\.fork|os\.exec[lv]?p?e?)\s*\("), "Direct OS shell/fork execution is blocked in restricted_process sandbox."),
        (re.compile(r"\bsubprocess\.(Popen|run|call|check_output|check_call)\b"), "Spawning external subprocesses from user Python code is blocked in restricted_process sandbox."),
        (re.compile(r"\b(ctypes\.windll|ctypes\.CDLL|winreg)\b"), "Direct native OS/registry API access is blocked in sandbox."),
        (re.compile(r"\b(urllib\.request\.urlopen|socket\.create_connection|http\.client)\b"), "Outbound network access is blocked in sandbox."),
        (re.compile(r"\b(__import__|getattr|eval|exec|compile)\s*\("), "Dynamic Python execution/reflection (__import__/getattr/eval/exec/compile) is blocked in restricted_process sandbox."),
        (re.compile(r"\bimportlib\b"), "Dynamic importlib usage is blocked in restricted_process sandbox."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths or database files is blocked."),
    ],
    "javascript": [
        (re.compile(r"""\brequire\s*\(\s*['"](?:node:)?child_process['"]\s*\)"""), "child_process execution is blocked in sandbox."),
        (re.compile(r"""\bfrom\s+['"](?:node:)?child_process['"]"""), "child_process import is blocked in sandbox."),
        (re.compile(r"\b(fetch|http\.request|https\.request|net\.connect)\s*\("), "Outbound network requests are blocked in sandbox."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths is blocked."),
    ],
    "typescript": [
        (re.compile(r"""['"](?:node:)?child_process['"]"""), "child_process is blocked in sandbox."),
        (re.compile(r"\b(fetch|http\.request|https\.request|net\.connect)\s*\("), "Outbound network requests are blocked in sandbox."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths is blocked."),
    ],
    "c": [
        (re.compile(r"\b(system|popen|execve|execvp|execl|fork|CreateProcess[AW]?|WinExec|ShellExecute[AW]?)\s*\("), "OS process spawning (system/popen/exec/fork) is blocked in restricted_process sandbox."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths is blocked."),
    ],
    "cpp": [
        (re.compile(r"\b(system|popen|execve|execvp|execl|fork|CreateProcess[AW]?|WinExec|ShellExecute[AW]?)\s*\("), "OS process spawning (system/popen/exec/fork) is blocked in restricted_process sandbox."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths is blocked."),
    ],
    "bash": [
        (re.compile(r"/dev/(tcp|udp)/"), "Bash network reverse-shell (/dev/tcp or /dev/udp) is blocked."),
        (re.compile(r"base64\s+(-d|--decode)\s*\|\s*(ba)?sh\b", re.IGNORECASE), "Obfuscated base64-to-shell execution is blocked."),
        (HOST_SENSITIVE_PATHS, "Access to sensitive host paths is blocked."),
    ],
}


def _inspect_python_ast(source_code: str) -> Optional[str]:
    """Inspect Python AST to catch dynamic import/reflection/eval patterns beyond regexes."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError:
        return None

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "importlib" or alias.name.startswith("importlib."):
                    return "Dynamic importlib usage is blocked in restricted_process sandbox."
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if mod == "importlib" or mod.startswith("importlib."):
                return "Dynamic importlib usage is blocked in restricted_process sandbox."
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id in _BLOCKED_PYTHON_NAMES:
            return f"Dynamic Python symbol '{node.id}' is blocked in restricted_process sandbox."
        elif isinstance(node, ast.Attribute):
            if node.attr in _BLOCKED_PYTHON_ATTRS:
                return f"Dynamic Python call/attribute '{node.attr}' is blocked in restricted_process sandbox."
            if isinstance(node.value, ast.Name) and node.value.id == "importlib":
                return "Dynamic importlib usage is blocked in restricted_process sandbox."
    return None


def inspect_source_for_sandbox_escape(language_id: str, source_code: str, sandbox_mode: str) -> Optional[str]:
    """Return security violation reason if unsafe host-escape pattern is detected, else None."""
    # Even in Docker mode, block obvious host-DB/credential leaks; in restricted_process enforce full guard
    rules = LANGUAGE_GUARDS.get(language_id.lower(), [])
    for pat, reason in rules:
        if sandbox_mode == "docker" and pat is not HOST_SENSITIVE_PATHS:
            continue
        if pat.search(source_code):
            audit_log(
                "security_code_guard_blocked",
                language_id=language_id,
                sandbox_mode=sandbox_mode,
                reason=reason,
            )
            return reason
    if language_id.lower() == "python" and sandbox_mode != "docker":
        ast_reason = _inspect_python_ast(source_code)
        if ast_reason:
            audit_log(
                "security_code_guard_blocked",
                language_id=language_id,
                sandbox_mode=sandbox_mode,
                reason=ast_reason,
            )
            return ast_reason
    return None
