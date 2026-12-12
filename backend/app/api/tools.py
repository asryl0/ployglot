"""Code Formatter & Quick Linter API."""

from __future__ import annotations

import ast
import json
import re
from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/tools", tags=["tools"])

_INDENT_BY_LANG: dict[str, int] = {
    "python": 4,
    "py": 4,
    "c": 4,
    "cpp": 4,
    "c++": 4,
    "java": 4,
    "javascript": 2,
    "js": 2,
    "typescript": 2,
    "ts": 2,
    "json": 2,
    "sql": 2,
}

# Match single-quoted strings, double-quoted identifiers, or -- line comments first
# so SQL keywords inside strings or comments are preserved verbatim.
_SQL_TOKEN_RE = re.compile(
    r"(?P<skip>'(?:''|[^'])*'|\"(?:\"\"|[^\"])*\"|--[^\n]*)"
    r"|(?P<kw>\b(?:CREATE\s+TABLE|INSERT\s+INTO|GROUP\s+BY|ORDER\s+BY|SELECT|FROM|WHERE|JOIN)\b)",
    re.IGNORECASE,
)


def _uppercase_sql_keywords(sql: str) -> str:
    def _replace(match: re.Match[str]) -> str:
        if match.group("skip") is not None:
            return match.group("skip")
        kw = match.group("kw")
        return re.sub(r"\s+", " ", kw).upper()

    return _SQL_TOKEN_RE.sub(_replace, sql)


class FormatCodeRequest(BaseModel):
    language_id: str = Field(..., min_length=1, max_length=32)
    source_code: str = Field(default="")


class FormatCodeResponse(BaseModel):
    formatted_code: str
    changed: bool
    lint_warnings: list[str] = Field(default_factory=list)


@router.post("/format", response_model=FormatCodeResponse)
async def format_code(req: FormatCodeRequest) -> FormatCodeResponse:
    lang = req.language_id.strip().lower()
    indent_spaces = _INDENT_BY_LANG.get(lang, 4)
    tab_replacement = " " * indent_spaces

    # Normalize CRLF / CR line endings
    normalized = req.source_code.replace("\r\n", "\n").replace("\r", "\n")

    if normalized == "":
        formatted_code = ""
        lines: list[str] = []
    else:
        raw_lines = normalized.split("\n")
        # Remove single trailing empty element produced by an existing final newline
        if raw_lines and raw_lines[-1] == "":
            raw_lines = raw_lines[:-1]
        lines = [line.replace("\t", tab_replacement).rstrip(" \t") for line in raw_lines]
        formatted_code = "\n".join(lines) + "\n"

        if lang == "sql":
            formatted_code = _uppercase_sql_keywords(formatted_code)
            lines = formatted_code.splitlines()

    lint_warnings: list[str] = []

    # Quick syntax checks
    if lang in ("python", "py") and formatted_code.strip():
        try:
            ast.parse(formatted_code)
        except SyntaxError as exc:
            line_no = exc.lineno or 1
            lint_warnings.append(f"Python syntax error at line {line_no}: {exc.msg}")
    elif lang == "json" and formatted_code.strip():
        try:
            json.loads(formatted_code)
        except json.JSONDecodeError as exc:
            lint_warnings.append(f"JSON syntax error at line {exc.lineno}: {exc.msg}")

    # Long line warnings (> 120 characters)
    for idx, line in enumerate(lines, start=1):
        if len(line) > 120:
            lint_warnings.append(f"Line {idx} exceeds 120 characters ({len(line)} chars)")

    return FormatCodeResponse(
        formatted_code=formatted_code,
        changed=(formatted_code != req.source_code),
        lint_warnings=lint_warnings,
    )
