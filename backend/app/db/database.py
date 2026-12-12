"""SQLite persistence layer with WAL mode, foreign keys, and safe schema initialization."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from app.config import settings


def get_db_path() -> Path:
    override = os.environ.get("CODEPILOT_DB_PATH")
    if override:
        p = Path(override)
    elif os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"):
        p = Path("/tmp") / "codepilot.db"
    else:
        p = settings.workspace_root / "backend" / "data" / "codepilot.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(get_db_path()), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    primary_language TEXT NOT NULL DEFAULT 'python',
    entry_point TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_files (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    language_id TEXT NOT NULL DEFAULT 'python',
    content TEXT NOT NULL DEFAULT '',
    revision_id TEXT NOT NULL,
    updated_by TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL,
    UNIQUE(project_id, path)
);

CREATE TABLE IF NOT EXISTS project_snapshots (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    created_by TEXT NOT NULL,
    label TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    snapshot_type TEXT NOT NULL DEFAULT 'manual',
    files_json TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS project_collaborators (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK(role IN ('owner', 'editor', 'viewer')),
    invited_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(project_id, user_id)
);

CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);
CREATE INDEX IF NOT EXISTS idx_files_project ON project_files(project_id);
CREATE INDEX IF NOT EXISTS idx_snapshots_project ON project_snapshots(project_id);
CREATE INDEX IF NOT EXISTS idx_collab_user ON project_collaborators(user_id);

CREATE TABLE IF NOT EXISTS debug_reports (
    session_id TEXT PRIMARY KEY,
    project_id TEXT,
    language_id TEXT NOT NULL,
    overall_status TEXT NOT NULL,
    report_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_debug_reports_created ON debug_reports(created_at DESC);

CREATE TABLE IF NOT EXISTS login_lockouts (
    lock_key TEXT PRIMARY KEY,
    fail_count INTEGER NOT NULL DEFAULT 0,
    first_fail_ts REAL NOT NULL,
    locked_until_ts REAL NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS project_share_links (
    token TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_share_links_project ON project_share_links(project_id);

CREATE TABLE IF NOT EXISTS entitlement_accounts (
    subject_key TEXT PRIMARY KEY,
    subject_type TEXT NOT NULL,
    plan TEXT NOT NULL DEFAULT 'free',
    active_items INTEGER NOT NULL DEFAULT 0,
    ip_hash TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entitlement_daily_usage (
    subject_key TEXT NOT NULL,
    usage_date TEXT NOT NULL,
    ai_debug_used INTEGER NOT NULL DEFAULT 0,
    executions_used INTEGER NOT NULL DEFAULT 0,
    flowcharts_used INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (subject_key, usage_date)
);

CREATE TABLE IF NOT EXISTS workspace_items (
    id TEXT PRIMARY KEY,
    subject_key TEXT NOT NULL,
    filename TEXT NOT NULL,
    language_id TEXT NOT NULL DEFAULT 'python',
    size_bytes INTEGER NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(subject_key, filename)
);
CREATE INDEX IF NOT EXISTS idx_workspace_items_subject ON workspace_items(subject_key);

CREATE TABLE IF NOT EXISTS usage_ledger (
    id TEXT PRIMARY KEY,
    subject_key TEXT NOT NULL,
    event_type TEXT NOT NULL,
    resource TEXT NOT NULL,
    delta INTEGER NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    reference_id TEXT NOT NULL DEFAULT '',
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_usage_ledger_subject ON usage_ledger(subject_key, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_usage_ledger_ref ON usage_ledger(reference_id, event_type);
"""


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA_SQL)
