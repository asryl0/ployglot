"""Code intelligence, language detection, and How I Read Your Code models."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class DetectionAlternative(BaseModel):
    language_id: str
    confidence: float
    evidence: list[str] = Field(default_factory=list)


class LanguageDetectionResult(BaseModel):
    detected_language_id: str
    confidence: float
    evidence: list[str] = Field(default_factory=list)
    alternatives: list[DetectionAlternative] = Field(default_factory=list)
    selected_language_id: str
    mismatch: bool
    advisory_message: str


class CodeSymbol(BaseModel):
    name: str
    kind: str  # function | class | variable | parameter | table | command
    line_start: int
    line_end: int
    details: str = ""


class ControlBlock(BaseModel):
    kind: str  # condition | loop | try_except | return | break | continue | io | mutation | sql_stage | shell_pipeline
    label: str
    line_start: int
    line_end: int
    parent: Optional[str] = None
    details: str = ""


class StructuralAnalysis(BaseModel):
    language_id: str
    source_revision_id: str
    parser_used: str
    parse_errors: list[str] = Field(default_factory=list)
    functions: list[CodeSymbol] = Field(default_factory=list)
    variables: list[CodeSymbol] = Field(default_factory=list)
    parameters: list[CodeSymbol] = Field(default_factory=list)
    conditions: list[ControlBlock] = Field(default_factory=list)
    loops: list[ControlBlock] = Field(default_factory=list)
    stopping_points: list[ControlBlock] = Field(default_factory=list)
    exceptions: list[ControlBlock] = Field(default_factory=list)
    io_operations: list[ControlBlock] = Field(default_factory=list)
    state_mutations: list[ControlBlock] = Field(default_factory=list)
    potential_risks: list[ControlBlock] = Field(default_factory=list)
    sql_entities: dict[str, list[str]] = Field(default_factory=dict)
    bash_entities: dict[str, list[str]] = Field(default_factory=dict)
    line_count: int = 0


class IntelligenceAnalyzeRequest(BaseModel):
    language_id: str
    source_code: str = Field(..., max_length=262144)
    filename: Optional[str] = None
    source_revision_id: str


class HowIReadSection(BaseModel):
    title: str
    kind: str  # observed_fact | inferred_behavior
    items: list[str] = Field(default_factory=list)


class IntelligenceAnalyzeResponse(BaseModel):
    source_revision_id: str
    detection: LanguageDetectionResult
    structure: StructuralAnalysis
    program_purpose: str
    purpose_is_inferred: bool = True
    sections: list[HowIReadSection] = Field(default_factory=list)
    summary_lines: list[str] = Field(default_factory=list)
