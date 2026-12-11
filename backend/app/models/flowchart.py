"""Funny Visual Flowchart models."""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from app.models.execution import TraceMode


class FlowchartNodeState(str, Enum):
    BROKEN_DOWN = "BROKEN_DOWN"
    RUNNING = "RUNNING"
    STOPPED = "STOPPED"
    ERROR = "ERROR"
    WARNING = "WARNING"


class FlowchartNode(BaseModel):
    id: str
    source_file_id: str
    source_revision_id: str
    node_type: str  # entry | function | condition | loop | assignment | call | io | return | exception | sql_stage | shell_cmd | exit
    label: str
    funny_caption: str
    code_snippet: str
    line_start: int
    line_end: int
    block_name: str = "<module>"
    variables: list[str] = Field(default_factory=list)
    state: FlowchartNodeState = FlowchartNodeState.BROKEN_DOWN
    evidence_source: str = "STATIC_ANALYSIS"  # STATIC_ANALYSIS | INFERRED_EXECUTION | RUNTIME_OBSERVED
    confidence: float = 1.0
    hit_count: int = 0
    error_message: Optional[str] = None
    position_x: float = 0.0
    position_y: float = 0.0


class FlowchartEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str = ""
    edge_kind: str = "flow"  # flow | true_branch | false_branch | loop_back | error


class FlowchartGenerateRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    source_file_id: str = "main"
    source_revision_id: str
    filename: Optional[str] = None
    execution_job_id: Optional[str] = None


class FlowchartGenerateResponse(BaseModel):
    analysis_id: str
    source_file_id: str
    source_revision_id: str
    language_id: str
    representation_mode: TraceMode
    trace_revision_matches: bool = True
    stale_trace_warning: Optional[str] = None
    nodes: list[FlowchartNode] = Field(default_factory=list)
    edges: list[FlowchartEdge] = Field(default_factory=list)
    summary: str = ""
