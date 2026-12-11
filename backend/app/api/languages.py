"""Language registry endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from app.execution.sandbox import resolve_active_sandbox_mode
from app.models.languages import AvailabilityStatus, LanguagesResponse
from app.registry.languages import language_registry

router = APIRouter(prefix="/api", tags=["languages"])


@router.get("/languages", response_model=LanguagesResponse)
async def get_languages(refresh: bool = False) -> LanguagesResponse:
    if refresh:
        language_registry.verify_all(force=True)
    specs = language_registry.all_specs()
    avail_count = sum(1 for s in specs if s.availability == AvailabilityStatus.AVAILABLE)
    return LanguagesResponse(
        languages=specs,
        available_count=avail_count,
        total_count=len(specs),
        sandbox_mode=resolve_active_sandbox_mode(),
    )
