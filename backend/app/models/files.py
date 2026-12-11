"""File validation models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class FileValidateRequest(BaseModel):
    filename: str = Field(..., min_length=1, max_length=255)
    content: str = Field(default="", max_length=524288)
    selected_language_id: Optional[str] = None


class FileValidateResponse(BaseModel):
    valid: bool
    sanitized_filename: str
    extension: str
    size_bytes: int
    associated_language_id: Optional[str] = None
    language_mismatch: bool = False
    error_category: Optional[str] = None
    message: str = ""
    warnings: list[str] = Field(default_factory=list)
