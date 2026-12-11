"""Cross-file AI root-cause analysis API endpoint."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel

from app.intelligence.cross_file import (
    CrossFileAnalysisResponse,
    ProjectFileInput,
    run_cross_file_analysis,
)

router = APIRouter(prefix="/api/debug", tags=["cross-file-debug"])


class CrossFileAnalyzeRequest(BaseModel):
    files: list[ProjectFileInput]
    entry_point: Optional[str] = None
    stderr: str = ""
    compile_stderr: str = ""


@router.post("/cross-file", response_model=CrossFileAnalysisResponse)
async def cross_file_analyze(req: CrossFileAnalyzeRequest) -> CrossFileAnalysisResponse:
    return await run_cross_file_analysis(
        files=req.files,
        stderr=req.stderr,
        compile_stderr=req.compile_stderr,
        entry_point=req.entry_point,
    )
