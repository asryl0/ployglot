"""Language registry models."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class AvailabilityStatus(str, Enum):
    AVAILABLE = "AVAILABLE"
    UNAVAILABLE = "UNAVAILABLE"


class LanguageSpec(BaseModel):
    id: str
    display_name: str
    extensions: list[str]
    default_filename: str
    monaco_language: str
    runtime_name: str
    availability: AvailabilityStatus = AvailabilityStatus.UNAVAILABLE
    availability_detail: str = ""
    version: Optional[str] = None
    compilation_strategy: str
    execution_strategy: str
    input_handling: str = "stdin"
    timeout_sec: float = 5.0
    compile_timeout_sec: float = 15.0
    memory_limit_mb: int = 256
    output_limit_bytes: int = 65536
    error_classification: str = "compiler_and_runtime"
    analysis_adapter: str
    dialect: Optional[str] = None
    supports_line_trace: bool = False


class LanguagesResponse(BaseModel):
    languages: list[LanguageSpec]
    available_count: int
    total_count: int
    sandbox_mode: str
