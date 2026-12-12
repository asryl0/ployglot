"""Read-Only Project Share Links API."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.auth.security import AuthenticatedUser, assert_project_access, require_current_user
from app.db.database import get_conn
from app.logging_config import audit_log

router = APIRouter(tags=["share"])


@router.post("/api/projects/{project_id}/share-link")
async def create_share_link(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    with get_conn() as conn:
        existing = conn.execute(
            "SELECT token, created_at FROM project_share_links WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (project_id,),
        ).fetchone()
        if existing:
            token = existing["token"]
            created_at = existing["created_at"]
        else:
            token = secrets.token_urlsafe(24)
            created_at = datetime.now(timezone.utc).isoformat()
            conn.execute(
                """
                INSERT INTO project_share_links (token, project_id, created_by, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (token, project_id, user.id, created_at),
            )
            audit_log("project_share_link_created", project_id=project_id, by=user.id)

    return {
        "project_id": project_id,
        "share_token": token,
        "share_url": f"/api/share/{token}",
        "created_at": created_at,
    }


@router.delete("/api/projects/{project_id}/share-link")
async def revoke_share_links(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM project_share_links WHERE project_id = ?", (project_id,))
        revoked_count = cur.rowcount
    audit_log("project_share_links_revoked", project_id=project_id, by=user.id, count=revoked_count)
    return {
        "revoked": True,
        "project_id": project_id,
        "revoked_count": revoked_count,
    }


@router.get("/api/share/{share_token}")
async def get_shared_project(share_token: str) -> dict:
    if not share_token or len(share_token) > 128:
        raise HTTPException(status_code=404, detail="Share link not found or has been revoked.")

    with get_conn() as conn:
        row = conn.execute(
            """
            SELECT p.id, p.name, p.description, p.primary_language
            FROM project_share_links s
            JOIN projects p ON p.id = s.project_id
            WHERE s.token = ?
            """,
            (share_token,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Share link not found or has been revoked.")

        file_rows = conn.execute(
            """
            SELECT path, language_id, content
            FROM project_files
            WHERE project_id = ?
            ORDER BY path ASC
            """,
            (row["id"],),
        ).fetchall()

    files = [
        {
            "path": f["path"],
            "language_id": f["language_id"],
            "content": f["content"],
        }
        for f in file_rows
    ]
    return {
        "name": row["name"],
        "description": row["description"],
        "primary_language": row["primary_language"],
        "read_only": True,
        "files": files,
    }
