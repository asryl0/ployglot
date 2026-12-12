"""Central configuration for CODEPILOT backend."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(Path(__file__).resolve().parents[1] / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    codepilot_env: str = "development"
    codepilot_host: str = "127.0.0.1"
    codepilot_port: int = 8000

    # Sandbox settings
    codepilot_sandbox_mode: Literal["auto", "docker", "restricted_process"] = "auto"
    codepilot_docker_image: str = "codepilot-sandbox:latest"

    # Execution & security limits
    codepilot_max_concurrent_jobs: int = 4
    codepilot_default_timeout_sec: float = 5.0
    codepilot_compile_timeout_sec: float = 15.0
    codepilot_max_output_bytes: int = 65536
    codepilot_max_source_bytes: int = 262144
    codepilot_max_memory_mb: int = 256
    codepilot_max_upload_bytes: int = 524288

    # AI provider settings (never hardcoded; optional)
    codepilot_ai_provider: Literal["auto", "gemini", "openai", "deterministic"] = "auto"
    gemini_api_key: Optional[str] = None
    gemini_model: str = "gemini-3.5-flash-lite"
    openai_api_key: Optional[str] = None
    openai_model: str = "gpt-4o-mini"

    # CORS
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    @property
    def workspace_root(self) -> Path:
        return Path(__file__).resolve().parents[2]


settings = Settings()
