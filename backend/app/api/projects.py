"""Persistent Projects, Multi-File Upload, Version History, Safe Restore & Collaboration RBAC API."""

from __future__ import annotations

import io
import json
import re
import sqlite3
import uuid
import zipfile
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, Field

from app.auth.security import AuthenticatedUser, assert_project_access, require_current_user
from app.db.database import get_conn
from app.entitlements.service import (
    consume_daily_credit,
    refund_daily_credit,
    release_file_slots,
    reserve_file_slots,
    subject_for_user,
    validate_file_sizes_for_plan,
)
from app.logging_config import audit_log
from app.models.common import ErrorCategory
from app.models.execution import ExecutionResultResponse
from app.projects.service import (
    analyze_project_structure,
    compute_snapshot_diff,
    execute_project_files,
    extract_zip_safely,
    infer_file_language,
    normalize_relative_path,
)

router = APIRouter(prefix="/api/projects", tags=["projects"])


class FileInput(BaseModel):
    path: str
    content: str = ""
    language_id: Optional[str] = None


class CreateProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    primary_language: str = Field(default="python", max_length=32)
    files: list[FileInput] = Field(default_factory=list)


class SaveFileRequest(BaseModel):
    path: str
    content: str
    language_id: Optional[str] = None
    expected_revision_id: Optional[str] = None  # Optimistic concurrency lock for safe collaboration


class AddProjectFilesRequest(BaseModel):
    path: Optional[str] = None
    content: str = ""
    language_id: Optional[str] = None
    files: list[FileInput] = Field(default_factory=list)


class RenameFileRequest(BaseModel):
    old_path: str
    new_path: str


class ExecuteProjectRequest(BaseModel):
    entry_point: Optional[str] = None
    language_id: Optional[str] = None
    stdin: str = ""
    timeout_sec: float = Field(default=5.0, ge=0.5, le=30.0)


class CreateSnapshotRequest(BaseModel):
    label: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)
    snapshot_type: str = Field(default="manual")
    author_type: str = Field(default="MANUAL", pattern=r"^(MANUAL|AI_CORRECTION)$")
    debugging_session_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class RestoreSnapshotRequest(BaseModel):
    confirm: bool = True


class InviteCollaboratorRequest(BaseModel):
    username_or_email: str = Field(..., min_length=2, max_length=120)
    role: str = Field(default="editor", pattern=r"^(editor|viewer)$")


def _new_rev(path: str) -> str:
    return f"rev_{uuid.uuid4().hex[:10]}"


def _load_project_files(project_id: str) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT id, path, language_id, content, revision_id, updated_by, updated_at "
            "FROM project_files WHERE project_id = ? ORDER BY path ASC",
            (project_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def _save_snapshot_internal(
    project_id: str,
    created_by: str,
    label: str,
    description: str = "",
    snapshot_type: str = "manual",
    metadata: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    files = _load_project_files(project_id)
    files_map = {
        f["path"]: {
            "content": f["content"],
            "language_id": f["language_id"],
            "revision_id": f["revision_id"],
        }
        for f in files
    }
    snap_id = f"snap_{uuid.uuid4().hex[:10]}"
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO project_snapshots
                (id, project_id, created_by, label, description, snapshot_type, files_json, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                snap_id,
                project_id,
                created_by,
                label,
                description,
                snapshot_type,
                json.dumps(files_map),
                json.dumps(metadata or {}),
                now,
            ),
        )
    return {
        "id": snap_id,
        "project_id": project_id,
        "created_by": created_by,
        "label": label,
        "description": description,
        "snapshot_type": snapshot_type,
        "file_count": len(files_map),
        "metadata": metadata or {},
        "created_at": now,
    }


@router.get("")
async def list_projects(user: AuthenticatedUser = Depends(require_current_user)) -> dict:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT p.*,
                   CASE WHEN p.owner_id = ? THEN 'owner' ELSE c.role END AS user_role,
                   (SELECT COUNT(*) FROM project_files pf WHERE pf.project_id = p.id) AS file_count
            FROM projects p
            LEFT JOIN project_collaborators c ON c.project_id = p.id AND c.user_id = ?
            WHERE p.owner_id = ? OR c.user_id = ?
            ORDER BY p.updated_at DESC
            """,
            (user.id, user.id, user.id, user.id),
        ).fetchall()
    return {"projects": [dict(r) for r in rows]}


@router.post("")
async def create_project(
    req: CreateProjectRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    proj_id = f"proj_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc).isoformat()

    dedup_files: dict[str, dict[str, str]] = {}
    for f in req.files:
        try:
            np = normalize_relative_path(f.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        dedup_files[np] = {
            "path": np,
            "language_id": f.language_id or infer_file_language(np),
            "content": f.content,
        }
    normalized_files: list[dict[str, str]] = list(dedup_files.values())

    analysis = analyze_project_structure(normalized_files) if normalized_files else None
    entry_point = analysis["recommended_entry_point"] if analysis else ""
    primary_lang = analysis["primary_language"] if (analysis and normalized_files) else req.primary_language

    owner_subj = subject_for_user(user.id)
    file_sizes = [(nf["path"], len(nf["content"].encode("utf-8"))) for nf in normalized_files]
    reserve_file_slots(
        owner_subj,
        len(normalized_files),
        file_sizes=file_sizes,
        reason="project_create",
        metadata={"project_id": proj_id},
    )

    try:
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO projects (id, owner_id, name, description, primary_language, entry_point, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (proj_id, user.id, req.name.strip(), req.description.strip(), primary_lang, entry_point, "{}", now, now),
            )
            for nf in normalized_files:
                conn.execute(
                    """
                    INSERT INTO project_files (id, project_id, path, language_id, content, revision_id, updated_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"pf_{uuid.uuid4().hex[:10]}",
                        proj_id,
                        nf["path"],
                        nf["language_id"],
                        nf["content"],
                        _new_rev(nf["path"]),
                        user.username,
                        now,
                    ),
                )
    except Exception:
        release_file_slots(owner_subj, len(normalized_files), reason="project_create_rollback")
        raise

    if normalized_files:
        _save_snapshot_internal(proj_id, user.username, "Initial Project State", "Created project", "auto")

    audit_log("project_created", project_id=proj_id, owner_id=user.id, files=len(normalized_files))
    return await get_project(proj_id, user)


@router.post("/upload-zip")
async def upload_project_zip(
    file: UploadFile = File(...),
    name: Optional[str] = None,
    description: str = "",
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    raw = await file.read()
    try:
        extracted, warnings = extract_zip_safely(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if not extracted:
        raise HTTPException(status_code=400, detail="ZIP archive contained no supported UTF-8 source files.")

    proj_name = (name or (file.filename or "Uploaded Project").rsplit(".", 1)[0]).strip() or "Uploaded Project"
    created = await create_project(
        CreateProjectRequest(
            name=proj_name,
            description=description,
            files=[FileInput(**f) for f in extracted],
        ),
        user=user,
    )
    created["upload_warnings"] = warnings
    return created


@router.get("/{project_id}")
async def get_project(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    role = assert_project_access(project_id, user, min_role="viewer")
    with get_conn() as conn:
        proj = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    files = _load_project_files(project_id)
    analysis = analyze_project_structure(files)
    return {
        "project": {**dict(proj), "user_role": role},
        "files": files,
        "analysis": analysis,
    }


@router.get("/{project_id}/export-zip")
async def export_project_zip(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> Response:
    assert_project_access(project_id, user, min_role="viewer")
    with get_conn() as conn:
        proj = conn.execute("SELECT name FROM projects WHERE id = ?", (project_id,)).fetchone()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")

    files = _load_project_files(project_id)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", proj["name"] or "project").strip("._-") or "project"

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            rel_path = f["path"].lstrip("/").replace("\\", "/")
            zf.writestr(rel_path, (f["content"] or "").encode("utf-8"))

    zip_bytes = buf.getvalue()
    audit_log("project_exported_zip", project_id=project_id, by=user.id, file_count=len(files))
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{safe_name}.zip"'},
    )


@router.post("/{project_id}/archive")
async def archive_project(
    project_id: str,
    archived: bool = True,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute("SELECT config_json FROM projects WHERE id = ?", (project_id,)).fetchone()
        cfg = json.loads(row["config_json"] or "{}") if row else {}
        cfg["archived"] = archived
        conn.execute("UPDATE projects SET config_json = ?, updated_at = ? WHERE id = ?", (json.dumps(cfg), now, project_id))
    audit_log("project_archived", project_id=project_id, archived=archived, by=user.id)
    return {"project_id": project_id, "archived": archived}


@router.delete("/{project_id}")
async def delete_project(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    with get_conn() as conn:
        cnt_row = conn.execute("SELECT COUNT(*) AS cnt FROM project_files WHERE project_id = ?", (project_id,)).fetchone()
        file_count = int(cnt_row["cnt"]) if cnt_row else 0
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
    if file_count > 0:
        release_file_slots(subject_for_user(user.id), file_count, reason="project_deleted", metadata={"project_id": project_id})
    audit_log("project_deleted", project_id=project_id, by=user.id)
    return {"deleted": True, "project_id": project_id}


def _get_project_owner_subject(project_id: str, fallback_user_id: str):
    with get_conn() as conn:
        row = conn.execute("SELECT owner_id FROM projects WHERE id = ?", (project_id,)).fetchone()
    return subject_for_user(row["owner_id"] if row else fallback_user_id)


@router.post("/{project_id}/files")
async def add_project_files(
    project_id: str,
    req: AddProjectFilesRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    batch: list[FileInput] = list(req.files)
    if not batch and req.path is not None:
        batch = [FileInput(path=req.path, content=req.content, language_id=req.language_id)]
    if not batch:
        raise HTTPException(status_code=400, detail="No files provided.")

    dedup_files: dict[str, dict[str, str]] = {}
    for f in batch:
        try:
            np = normalize_relative_path(f.path)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        dedup_files[np] = {
            "path": np,
            "language_id": f.language_id or infer_file_language(np),
            "content": f.content,
        }

    owner_subj = _get_project_owner_subject(project_id, user.id)
    file_sizes = [(p, len(v["content"].encode("utf-8"))) for p, v in dedup_files.items()]
    with get_conn() as conn:
        existing_rows = conn.execute("SELECT id, path FROM project_files WHERE project_id = ?", (project_id,)).fetchall()
        existing_by_path = {r["path"]: r["id"] for r in existing_rows}

    new_count = sum(1 for p in dedup_files if p not in existing_by_path)
    reserve_file_slots(
        owner_subj,
        new_count,
        file_sizes=file_sizes,
        reason="project_files_add",
        metadata={"project_id": project_id, "paths": list(dedup_files.keys())},
    )

    now = datetime.now(timezone.utc).isoformat()
    created_or_updated: list[dict[str, Any]] = []
    try:
        with get_conn() as conn:
            for p, info in dedup_files.items():
                new_rev = _new_rev(p)
                if p in existing_by_path:
                    fid = existing_by_path[p]
                    conn.execute(
                        "UPDATE project_files SET content = ?, language_id = ?, revision_id = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                        (info["content"], info["language_id"], new_rev, user.username, now, fid),
                    )
                else:
                    fid = f"pf_{uuid.uuid4().hex[:10]}"
                    conn.execute(
                        """
                        INSERT INTO project_files (id, project_id, path, language_id, content, revision_id, updated_by, updated_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (fid, project_id, p, info["language_id"], info["content"], new_rev, user.username, now),
                    )
                created_or_updated.append({"id": fid, "path": p, "language_id": info["language_id"], "revision_id": new_rev})
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
    except Exception:
        if new_count > 0:
            release_file_slots(owner_subj, new_count, reason="project_files_add_rollback")
        raise

    return {"files": created_or_updated}


@router.put("/{project_id}/files")
async def save_project_file(
    project_id: str,
    req: SaveFileRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    try:
        norm_path = normalize_relative_path(req.path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc).isoformat()
    lang_id = req.language_id or infer_file_language(norm_path)
    new_rev = _new_rev(norm_path)
    owner_subj = _get_project_owner_subject(project_id, user.id)
    validate_file_sizes_for_plan(owner_subj, [(norm_path, len(req.content.encode("utf-8")))])

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, content, revision_id, updated_by FROM project_files WHERE project_id = ? AND path = ?",
            (project_id, norm_path),
        ).fetchone()

        # Optimistic concurrency control: prevent silent last-write-wins overwrites!
        if existing and req.expected_revision_id and existing["revision_id"] != req.expected_revision_id:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "REVISION_CONFLICT",
                    "message": f"File '{norm_path}' was modified by '{existing['updated_by']}' since your revision.",
                    "current_revision_id": existing["revision_id"],
                    "current_content": existing["content"],
                },
            )

    reserved_slot = False
    if not existing:
        reserve_file_slots(
            owner_subj,
            1,
            reason="project_file_create",
            metadata={"project_id": project_id, "path": norm_path},
        )
        reserved_slot = True

    try:
        with get_conn() as conn:
            if existing:
                conn.execute(
                    """
                    UPDATE project_files
                    SET content = ?, language_id = ?, revision_id = ?, updated_by = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    (req.content, lang_id, new_rev, user.username, now, existing["id"]),
                )
                file_id = existing["id"]
            else:
                file_id = f"pf_{uuid.uuid4().hex[:10]}"
                conn.execute(
                    """
                    INSERT INTO project_files (id, project_id, path, language_id, content, revision_id, updated_by, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (file_id, project_id, norm_path, lang_id, req.content, new_rev, user.username, now),
                )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
    except Exception:
        if reserved_slot:
            release_file_slots(owner_subj, 1, reason="project_file_create_rollback")
        raise

    return {
        "id": file_id,
        "path": norm_path,
        "language_id": lang_id,
        "revision_id": new_rev,
        "updated_by": user.username,
        "updated_at": now,
    }


@router.post("/{project_id}/files/rename")
async def rename_project_file(
    project_id: str,
    req: RenameFileRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    try:
        old_p = normalize_relative_path(req.old_path)
        new_p = normalize_relative_path(req.new_path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id FROM project_files WHERE project_id = ? AND path = ?", (project_id, old_p)
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail=f"File '{old_p}' not found.")
        try:
            conn.execute(
                "UPDATE project_files SET path = ?, language_id = ?, updated_by = ?, updated_at = ? WHERE id = ?",
                (new_p, infer_file_language(new_p), user.username, now, row["id"]),
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail=f"A file already exists at '{new_p}'.") from exc
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
    return {"old_path": old_p, "new_path": new_p}


@router.delete("/{project_id}/files")
async def delete_project_file(
    project_id: str,
    path: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    try:
        norm_p = normalize_relative_path(path)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    owner_subj = _get_project_owner_subject(project_id, user.id)
    with get_conn() as conn:
        cur = conn.execute("DELETE FROM project_files WHERE project_id = ? AND path = ?", (project_id, norm_p))
        deleted_count = cur.rowcount
    if deleted_count > 0:
        release_file_slots(owner_subj, deleted_count, reason="project_file_deleted", metadata={"project_id": project_id, "path": norm_p})
    return {"deleted": True, "path": norm_p}


@router.post("/{project_id}/execute", response_model=ExecutionResultResponse)
async def run_project(
    project_id: str,
    req: ExecuteProjectRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> ExecutionResultResponse:
    assert_project_access(project_id, user, min_role="viewer")
    files = _load_project_files(project_id)
    if not files:
        raise HTTPException(status_code=400, detail="Project has no files to execute.")
    analysis = analyze_project_structure(files)
    entry = req.entry_point or analysis["recommended_entry_point"]
    if not entry:
        raise HTTPException(status_code=400, detail="Could not determine entry-point file; please specify entry_point.")

    subj = subject_for_user(user.id)
    ref_id = f"proj_exec_{project_id}_{uuid.uuid4().hex[:8]}"
    consume_daily_credit(subj, "executions_daily", reference_id=ref_id, reason="project_execute")
    try:
        res = await execute_project_files(
            files=files,
            entry_point=entry,
            language_id=req.language_id,
            stdin_data=req.stdin,
            timeout_sec=req.timeout_sec,
        )
        if res.error_category == ErrorCategory.INFRASTRUCTURE_ERROR:
            refund_daily_credit(subj, "executions_daily", reference_id=ref_id, reason="INFRASTRUCTURE_ERROR")
        return res
    except ValueError as exc:
        refund_daily_credit(subj, "executions_daily", reference_id=ref_id, reason="VALIDATION_ERROR")
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception:
        refund_daily_credit(subj, "executions_daily", reference_id=ref_id, reason="INFRASTRUCTURE_ERROR")
        raise


# ---------------------------------------------------------------------------
# VERSION HISTORY, SNAPSHOTS, DIFF & SAFE RESTORATION
# ---------------------------------------------------------------------------
@router.get("/{project_id}/snapshots")
async def list_snapshots(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="viewer")
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, project_id, created_by, label, description, snapshot_type, metadata_json, created_at
            FROM project_snapshots
            WHERE project_id = ?
            ORDER BY created_at DESC
            """,
            (project_id,),
        ).fetchall()
    items = []
    for r in rows:
        d = dict(r)
        d["metadata"] = json.loads(d.pop("metadata_json") or "{}")
        items.append(d)
    return {"snapshots": items}


@router.post("/{project_id}/snapshots")
async def create_snapshot(
    project_id: str,
    req: CreateSnapshotRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    merged_meta = {
        **req.metadata,
        "author_type": req.author_type,
        "debugging_session_id": req.debugging_session_id,
    }
    return _save_snapshot_internal(
        project_id=project_id,
        created_by=user.username,
        label=req.label,
        description=req.description,
        snapshot_type="ai_correction" if req.author_type == "AI_CORRECTION" else req.snapshot_type,
        metadata=merged_meta,
    )


@router.get("/{project_id}/snapshots/compare")
async def compare_snapshots(
    project_id: str,
    from_snapshot_id: str,
    to_snapshot_id: str = "CURRENT",
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="viewer")
    with get_conn() as conn:
        from_row = conn.execute(
            "SELECT id, label, files_json, created_at FROM project_snapshots WHERE id = ? AND project_id = ?",
            (from_snapshot_id, project_id),
        ).fetchone()
        if not from_row:
            raise HTTPException(status_code=404, detail="Source snapshot not found.")
        from_files = json.loads(from_row["files_json"])

        if to_snapshot_id == "CURRENT":
            cur_files = _load_project_files(project_id)
            to_files = {f["path"]: {"content": f["content"], "language_id": f["language_id"]} for f in cur_files}
            to_label = "Current Working State"
        else:
            to_row = conn.execute(
                "SELECT id, label, files_json, created_at FROM project_snapshots WHERE id = ? AND project_id = ?",
                (to_snapshot_id, project_id),
            ).fetchone()
            if not to_row:
                raise HTTPException(status_code=404, detail="Target snapshot not found.")
            to_files = json.loads(to_row["files_json"])
            to_label = to_row["label"]

    diffs = compute_snapshot_diff(from_files, to_files)
    return {
        "from_snapshot_id": from_snapshot_id,
        "from_label": from_row["label"],
        "to_snapshot_id": to_snapshot_id,
        "to_label": to_label,
        "changed_file_count": len(diffs),
        "diffs": diffs,
    }


@router.post("/{project_id}/snapshots/{snapshot_id}/restore")
async def restore_snapshot(
    project_id: str,
    snapshot_id: str,
    req: RestoreSnapshotRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="editor")
    if not req.confirm:
        raise HTTPException(status_code=400, detail="Explicit confirmation is required to restore a snapshot.")

    with get_conn() as conn:
        snap = conn.execute(
            "SELECT id, label, files_json FROM project_snapshots WHERE id = ? AND project_id = ?",
            (snapshot_id, project_id),
        ).fetchone()
        if not snap:
            raise HTTPException(status_code=404, detail="Snapshot not found.")

    # Always preserve a recoverable backup of current working state before restoring!
    backup = _save_snapshot_internal(
        project_id=project_id,
        created_by=user.username,
        label=f"Pre-restore backup (before restoring '{snap['label']}')",
        description="Automatic safety snapshot created before restoration.",
        snapshot_type="pre_restore",
    )

    target_files: dict[str, dict[str, Any]] = json.loads(snap["files_json"])
    now = datetime.now(timezone.utc).isoformat()
    with get_conn() as conn:
        conn.execute("DELETE FROM project_files WHERE project_id = ?", (project_id,))
        for path, fdata in target_files.items():
            conn.execute(
                """
                INSERT INTO project_files (id, project_id, path, language_id, content, revision_id, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    f"pf_{uuid.uuid4().hex[:10]}",
                    project_id,
                    path,
                    fdata.get("language_id") or infer_file_language(path),
                    fdata.get("content", ""),
                    _new_rev(path),
                    user.username,
                    now,
                ),
            )
        conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))

    audit_log("snapshot_restored", project_id=project_id, snapshot_id=snapshot_id, backup_id=backup["id"])
    return {
        "restored_snapshot_id": snapshot_id,
        "backup_snapshot": backup,
        "restored_file_count": len(target_files),
    }


# ---------------------------------------------------------------------------
# COLLABORATION RBAC (INVITE, LIST, REVOKE)
# ---------------------------------------------------------------------------
@router.get("/{project_id}/collaborators")
async def list_collaborators(
    project_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="viewer")
    with get_conn() as conn:
        owner = conn.execute(
            """
            SELECT u.id AS user_id, u.username, u.email, 'owner' AS role, p.created_at
            FROM projects p JOIN users u ON u.id = p.owner_id
            WHERE p.id = ?
            """,
            (project_id,),
        ).fetchone()
        collabs = conn.execute(
            """
            SELECT u.id AS user_id, u.username, u.email, c.role, c.invited_by, c.created_at
            FROM project_collaborators c JOIN users u ON u.id = c.user_id
            WHERE c.project_id = ?
            ORDER BY c.created_at ASC
            """,
            (project_id,),
        ).fetchall()
    return {"owner": dict(owner) if owner else None, "collaborators": [dict(c) for c in collabs]}


@router.post("/{project_id}/collaborators")
async def invite_collaborator(
    project_id: str,
    req: InviteCollaboratorRequest,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    ident = req.username_or_email.strip().lower()
    with get_conn() as conn:
        target = conn.execute(
            "SELECT id, username, email FROM users WHERE lower(username) = ? OR lower(email) = ?",
            (ident, ident),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail=f"User '{req.username_or_email}' not found.")
        if target["id"] == user.id:
            raise HTTPException(status_code=400, detail="Project owner already has full access.")
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            """
            INSERT INTO project_collaborators (id, project_id, user_id, role, invited_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(project_id, user_id) DO UPDATE SET role = excluded.role
            """,
            (f"col_{uuid.uuid4().hex[:10]}", project_id, target["id"], req.role, user.username, now),
        )
    audit_log("collaborator_invited", project_id=project_id, target_user=target["username"], role=req.role)
    return {"user_id": target["id"], "username": target["username"], "email": target["email"], "role": req.role}


@router.delete("/{project_id}/collaborators/{target_user_id}")
async def revoke_collaborator(
    project_id: str,
    target_user_id: str,
    user: AuthenticatedUser = Depends(require_current_user),
) -> dict:
    assert_project_access(project_id, user, min_role="owner")
    with get_conn() as conn:
        conn.execute(
            "DELETE FROM project_collaborators WHERE project_id = ? AND user_id = ?",
            (project_id, target_user_id),
        )
    audit_log("collaborator_revoked", project_id=project_id, target_user_id=target_user_id)
    return {"revoked": True, "user_id": target_user_id}
