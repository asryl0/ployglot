"""Interactive step-by-step debugger API endpoints."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.security import AuthenticatedUser, optional_current_user
from app.debugger.session_manager import debugger_manager

router = APIRouter(prefix="/api/debugger", tags=["debugger"])


class DebugFileItem(BaseModel):
    path: str
    content: str


class DebugStartRequest(BaseModel):
    language_id: str = "python"
    entry_file: str = "main.py"
    source_revision_id: str = "rev_dbg"
    files: list[DebugFileItem]
    breakpoints: dict[str, list[int]] = Field(default_factory=dict)
    stop_on_entry: bool = True


class DebugCommandRequest(BaseModel):
    cmd: str = Field(..., pattern=r"^(continue|step_over|step_into|step_out|stop|set_breakpoints)$")
    breakpoints: Optional[dict[str, list[int]]] = None


@router.get("/capabilities")
async def get_debugger_capabilities() -> dict:
    return debugger_manager.capabilities()


@router.post("/start")
async def start_debug_session(
    req: DebugStartRequest,
    user: Optional[AuthenticatedUser] = Depends(optional_current_user),
) -> dict:
    owner_id = user.id if user else "anonymous_local"
    return debugger_manager.start_session(
        owner_id=owner_id,
        language_id=req.language_id,
        files=[f.model_dump() for f in req.files],
        entry_file=req.entry_file,
        source_revision_id=req.source_revision_id,
        breakpoints=req.breakpoints,
        stop_on_entry=req.stop_on_entry,
    )


@router.post("/{session_id}/command")
async def debug_command(
    session_id: str,
    req: DebugCommandRequest,
    user: Optional[AuthenticatedUser] = Depends(optional_current_user),
) -> dict:
    owner_id = user.id if user else "anonymous_local"
    try:
        return debugger_manager.send_command(session_id, owner_id, req.cmd, req.breakpoints)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@router.delete("/{session_id}")
async def stop_debug_session(
    session_id: str,
    user: Optional[AuthenticatedUser] = Depends(optional_current_user),
) -> dict:
    owner_id = user.id if user else "anonymous_local"
    try:
        return debugger_manager.stop_session(session_id, owner_id)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
