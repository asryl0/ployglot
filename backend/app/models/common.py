"""Common error taxonomy and shared models."""

from __future__ import annotations

from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, Field


class ErrorCategory(str, Enum):
    LANGUAGE_MISMATCH = "LANGUAGE_MISMATCH"
    VALIDATION_ERROR = "VALIDATION_ERROR"
    COMPILATION_ERROR = "COMPILATION_ERROR"
    RUNTIME_ERROR = "RUNTIME_ERROR"
    TIMEOUT_ERROR = "TIMEOUT_ERROR"
    RESOURCE_LIMIT_ERROR = "RESOURCE_LIMIT_ERROR"
    INFRASTRUCTURE_ERROR = "INFRASTRUCTURE_ERROR"
    AI_SERVICE_ERROR = "AI_SERVICE_ERROR"


class StructuredError(BaseModel):
    category: ErrorCategory
    message: str
    job_id: Optional[str] = None
    diagnostics: list[str] = Field(default_factory=list)
    line_number: Optional[int] = None
    recovery_guidance: str = ""
    details: dict[str, Any] = Field(default_factory=dict)
