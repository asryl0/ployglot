"""File upload & validation endpoint (prevents path traversal, checks encoding/size/extension)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.entitlements.service import (
    EntitlementSubject,
    delete_workspace_item_atomic,
    get_entitlements_snapshot,
    list_workspace_items,
    resolve_entitlement_subject,
    save_workspace_items_atomic,
)
from app.models.common import ErrorCategory
from app.models.files import FileValidateRequest, FileValidateResponse
from app.registry.languages import language_registry

router = APIRouter(prefix="/api/files", tags=["files"])

SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


class WorkspaceFileUploadItem(BaseModel):
    filename: str
    content: str
    language_id: Optional[str] = None


class WorkspaceUploadRequest(BaseModel):
    filename: Optional[str] = None
    content: Optional[str] = None
    language_id: Optional[str] = None
    files: list[WorkspaceFileUploadItem] = Field(default_factory=list)


@router.post("/validate", response_model=FileValidateResponse)
async def validate_file(req: FileValidateRequest) -> FileValidateResponse:
    raw_name = req.filename.strip()
    warnings: list[str] = []

    # Path traversal check
    if ".." in raw_name or "/" in raw_name or "\\" in raw_name:
        return FileValidateResponse(
            valid=False,
            sanitized_filename=Path(raw_name).name,
            extension=Path(raw_name).suffix.lower(),
            size_bytes=len(req.content.encode("utf-8", errors="ignore")),
            error_category=ErrorCategory.VALIDATION_ERROR.value,
            message="Invalid filename: path separators and traversal sequences ('..') are forbidden.",
        )

    sanitized = Path(raw_name).name
    if not SAFE_NAME_RE.match(sanitized):
        return FileValidateResponse(
            valid=False,
            sanitized_filename=sanitized,
            extension=Path(sanitized).suffix.lower(),
            size_bytes=len(req.content.encode("utf-8", errors="ignore")),
            error_category=ErrorCategory.VALIDATION_ERROR.value,
            message="Filename contains unsupported characters. Use letters, digits, dots, hyphens, or underscores.",
        )

    # Null-byte / binary content check
    if "\x00" in req.content:
        return FileValidateResponse(
            valid=False,
            sanitized_filename=sanitized,
            extension=Path(sanitized).suffix.lower(),
            size_bytes=len(req.content.encode("utf-8", errors="ignore")),
            error_category=ErrorCategory.VALIDATION_ERROR.value,
            message="Binary or non-UTF-8 content detected. Only plain-text source files are accepted.",
        )

    size_bytes = len(req.content.encode("utf-8"))
    if size_bytes > settings.codepilot_max_upload_bytes:
        return FileValidateResponse(
            valid=False,
            sanitized_filename=sanitized,
            extension=Path(sanitized).suffix.lower(),
            size_bytes=size_bytes,
            error_category=ErrorCategory.VALIDATION_ERROR.value,
            message=f"File exceeds maximum size limit ({settings.codepilot_max_upload_bytes} bytes).",
        )

    ext = Path(sanitized).suffix.lower()
    lang_id = language_registry.language_for_extension(ext)
    if not lang_id:
        supported = ", ".join(language_registry.supported_extensions())
        return FileValidateResponse(
            valid=False,
            sanitized_filename=sanitized,
            extension=ext,
            size_bytes=size_bytes,
            error_category=ErrorCategory.LANGUAGE_MISMATCH.value,
            message=f"Unsupported file extension '{ext or '(none)'}'. Supported extensions: {supported}",
        )

    mismatch = False
    if req.selected_language_id and req.selected_language_id.lower() != lang_id:
        mismatch = True
        warnings.append(
            f"Uploaded file '{sanitized}' maps to {lang_id.upper()}, which differs from currently selected {req.selected_language_id.upper()}."
        )

    return FileValidateResponse(
        valid=True,
        sanitized_filename=sanitized,
        extension=ext,
        size_bytes=size_bytes,
        associated_language_id=lang_id,
        language_mismatch=mismatch,
        message=f"Validated '{sanitized}' ({size_bytes} bytes) for {lang_id.upper()}.",
        warnings=warnings,
    )


@router.get("/workspace")
async def get_workspace_files(
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> dict:
    return {
        "files": list_workspace_items(subject),
        "entitlements": get_entitlements_snapshot(subject),
    }


@router.post("/upload")
async def upload_workspace_files(
    req: WorkspaceUploadRequest,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> dict:
    batch: list[WorkspaceFileUploadItem] = list(req.files)
    if not batch and req.filename is not None and req.content is not None:
        batch = [WorkspaceFileUploadItem(filename=req.filename, content=req.content, language_id=req.language_id)]
    if not batch:
        raise HTTPException(status_code=400, detail="No files provided for upload.")

    validated_items: list[dict[str, str]] = []
    for item in batch:
        raw_name = item.filename.strip()
        if ".." in raw_name or "/" in raw_name or "\\" in raw_name:
            raise HTTPException(status_code=400, detail=f"Invalid filename '{item.filename}': path traversal is forbidden.")
        sanitized = Path(raw_name).name
        if not SAFE_NAME_RE.match(sanitized):
            raise HTTPException(status_code=400, detail=f"Filename '{sanitized}' contains unsupported characters.")
        if "\x00" in item.content:
            raise HTTPException(status_code=400, detail=f"Binary or non-UTF-8 content detected in '{sanitized}'.")
        ext = Path(sanitized).suffix.lower()
        lang_id = language_registry.language_for_extension(ext) or (item.language_id or "python")
        validated_items.append({"filename": sanitized, "content": item.content, "language_id": lang_id})

    saved, _ = save_workspace_items_atomic(subject, validated_items)
    return {
        "uploaded": saved,
        "entitlements": get_entitlements_snapshot(subject),
    }


@router.delete("/{item_id}")
async def delete_workspace_file(
    item_id: str,
    subject: EntitlementSubject = Depends(resolve_entitlement_subject),
) -> dict:
    deleted = delete_workspace_item_atomic(subject, item_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Workspace file '{item_id}' not found.")
    return {
        "deleted": True,
        "item_id": item_id,
        "entitlements": get_entitlements_snapshot(subject),
    }
