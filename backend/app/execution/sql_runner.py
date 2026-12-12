"""Standalone isolated SQLite execution worker invoked as a subprocess per SQL job."""

from __future__ import annotations

import json
import re
import sqlite3
import sys
from pathlib import Path

MAX_ROWS_PER_STATEMENT = 500
MAX_STATEMENTS = 100

FORBIDDEN_PRAGMAS = re.compile(r"\b(ATTACH|LOAD_EXTENSION)\b", re.IGNORECASE)


def _sqlite_authorizer(
    action_code: int,
    arg1: str | None,
    arg2: str | None,
    db_name: str | None,
    trigger_name: str | None,
) -> int:
    if action_code in (sqlite3.SQLITE_ATTACH, sqlite3.SQLITE_DETACH):
        return sqlite3.SQLITE_DENY
    if action_code == sqlite3.SQLITE_FUNCTION and (
        (arg1 and str(arg1).lower() == "load_extension")
        or (arg2 and str(arg2).lower() == "load_extension")
    ):
        return sqlite3.SQLITE_DENY
    return sqlite3.SQLITE_OK


def split_sql_statements(sql_text: str) -> list[str]:
    """Split SQL text into executable statements using sqlite3.complete_statement."""
    statements: list[str] = []
    buf: list[str] = []
    for line in sql_text.splitlines(keepends=True):
        stripped = line.strip()
        if not buf and (not stripped or stripped.startswith("--")):
            continue
        buf.append(line)
        joined = "".join(buf)
        if sqlite3.complete_statement(joined):
            cleaned = joined.strip()
            if cleaned and cleaned != ";":
                statements.append(cleaned)
            buf = []
    leftover = "".join(buf).strip()
    if leftover and not all(l.strip().startswith("--") or not l.strip() for l in leftover.splitlines()):
        statements.append(leftover)
    return statements


def classify_statement(stmt: str) -> str:
    tokens = re.sub(r"^\s*(--[^\n]*\n\s*|/\*.*?\*/\s*)*", "", stmt, flags=re.DOTALL).strip().split()
    if not tokens:
        return "UNKNOWN"
    head = tokens[0].upper()
    if head in {"SELECT", "WITH", "EXPLAIN", "PRAGMA"}:
        return head
    if head in {"CREATE", "DROP", "ALTER"}:
        return f"{head}_{tokens[1].upper()}" if len(tokens) > 1 else head
    return head


def main() -> int:
    if len(sys.argv) < 3:
        sys.stderr.write("Usage: sql_runner.py <sql_file> <db_file>\n")
        return 2

    sql_file = Path(sys.argv[1])
    db_file = Path(sys.argv[2])

    sql_text = sql_file.read_text(encoding="utf-8")

    if FORBIDDEN_PRAGMAS.search(sql_text):
        payload = {
            "ok": False,
            "dialect": "SQLite",
            "error": "Forbidden SQL operation detected (ATTACH DATABASE / LOAD_EXTENSION are blocked in sandbox).",
            "results": [],
        }
        sys.stdout.write(json.dumps(payload))
        return 1

    statements = split_sql_statements(sql_text)
    if len(statements) > MAX_STATEMENTS:
        payload = {
            "ok": False,
            "dialect": "SQLite",
            "error": f"Too many SQL statements ({len(statements)} > {MAX_STATEMENTS}).",
            "results": [],
        }
        sys.stdout.write(json.dumps(payload))
        return 1

    conn = sqlite3.connect(str(db_file))
    conn.set_authorizer(_sqlite_authorizer)
    conn.execute("PRAGMA foreign_keys = ON;")

    # Protect against runaway recursive CTEs via progress handler
    steps = 0
    max_steps = 200_000

    def progress_handler() -> int:
        nonlocal steps
        steps += 1
        return 1 if steps > max_steps else 0

    conn.set_progress_handler(progress_handler, 1000)

    results = []
    overall_ok = True
    first_error = None

    try:
        cursor = conn.cursor()
        for idx, stmt in enumerate(statements, start=1):
            stmt_type = classify_statement(stmt)
            try:
                cursor.execute(stmt)
                if cursor.description is not None:
                    columns = [col[0] for col in cursor.description]
                    raw_rows = cursor.fetchmany(MAX_ROWS_PER_STATEMENT)
                    rows = [list(r) for r in raw_rows]
                    results.append(
                        {
                            "statement_index": idx,
                            "statement": stmt,
                            "statement_type": stmt_type,
                            "columns": columns,
                            "rows": rows,
                            "row_count": len(rows),
                            "rows_affected": 0,
                            "error": None,
                        }
                    )
                else:
                    conn.commit()
                    results.append(
                        {
                            "statement_index": idx,
                            "statement": stmt,
                            "statement_type": stmt_type,
                            "columns": [],
                            "rows": [],
                            "row_count": 0,
                            "rows_affected": max(cursor.rowcount, 0),
                            "error": None,
                        }
                    )
            except sqlite3.Error as exc:
                overall_ok = False
                err_msg = f"SQLite error in statement #{idx}: {exc}"
                if first_error is None:
                    first_error = err_msg
                results.append(
                    {
                        "statement_index": idx,
                        "statement": stmt,
                        "statement_type": stmt_type,
                        "columns": [],
                        "rows": [],
                        "row_count": 0,
                        "rows_affected": 0,
                        "error": err_msg,
                    }
                )
                break
    finally:
        conn.close()

    payload = {
        "ok": overall_ok,
        "dialect": "SQLite",
        "sqlite_version": sqlite3.sqlite_version,
        "error": first_error,
        "results": results,
    }
    sys.stdout.write(json.dumps(payload, default=str))
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
