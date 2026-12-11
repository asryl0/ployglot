"""File upload & validation endpoint (prevents path traversal, checks encoding/size/extension)."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi import APIRouter

from app.config import settings
from app.models.common import ErrorCategory
from app.models.files import FileValidateRequest, FileValidateResponse
from app.registry.languages import language_registry

router = APIRouter(prefix="/api/files", tags=["files"])

SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.\-]+$")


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
