"""'How I Read Your Code' evidence-grounded explanation builder."""

from __future__ import annotations

from typing import Optional

from app.intelligence.analyzer import analyze_structure
from app.intelligence.detector import detect_language
from app.models.intelligence import HowIReadSection, IntelligenceAnalyzeResponse


def build_how_i_read_report(
    language_id: str,
    source_code: str,
    source_revision_id: str,
    filename: Optional[str] = None,
) -> IntelligenceAnalyzeResponse:
    detection = detect_language(source_code, language_id, filename)
    structure = analyze_structure(language_id, source_code, source_revision_id)

    # Infer concise program purpose (explicitly marked as inferred)
    lang = language_id.lower()
    if lang == "sql":
        tables = structure.sql_entities.get("tables", [])
        mods = structure.sql_entities.get("modifications", [])
        purpose = (
            f"SQLite script operating on table(s): {', '.join(tables) or 'none detected'} "
            f"with operations: {', '.join(mods) or 'queries only'}."
        )
    elif lang == "bash":
        cmds = structure.bash_entities.get("commands", [])[:6]
        purpose = f"Shell script orchestrating commands ({', '.join(cmds) or 'basic shell statements'}) across {structure.line_count} line(s)."
    else:
        fn_names = [f.name for f in structure.functions[:5]]
        if fn_names:
            purpose = (
                f"{lang.upper()} program defining {len(structure.functions)} function/class unit(s) "
                f"({', '.join(fn_names)}) with {len(structure.conditions)} branch(es) and {len(structure.loops)} loop(s)."
            )
        else:
            purpose = (
                f"Top-level {lang.upper()} script ({structure.line_count} lines) with "
                f"{len(structure.variables)} variable(s), {len(structure.conditions)} condition(s), and {len(structure.io_operations)} I/O call(s)."
            )

    sections: list[HowIReadSection] = [
        HowIReadSection(
            title="1. Language & Detection Evidence",
            kind="observed_fact",
            items=[
                f"Selected language (authoritative): {detection.selected_language_id.upper()}",
                f"Detected language (advisory): {detection.detected_language_id.upper()} ({int(detection.confidence * 100)}% confidence)",
                *[f"Evidence: {e}" for e in detection.evidence],
            ],
        ),
        HowIReadSection(
            title="2. Program Purpose (Inferred)",
            kind="inferred_behavior",
            items=[purpose],
        ),
        HowIReadSection(
            title="3. Main Functions & Units",
            kind="observed_fact",
            items=[f"Line {f.line_start}: {f.kind} {f.name} {f.details}".strip() for f in structure.functions]
            or ["No named functions/classes detected (top-level execution)."],
        ),
        HowIReadSection(
            title="4. Important Variables & Parameters",
            kind="observed_fact",
            items=[f"Line {v.line_start}: {v.kind} {v.name} {v.details}".strip() for v in (structure.variables + structure.parameters)[:12]]
            or ["No explicit variables detected."],
        ),
        HowIReadSection(
            title="5. Conditions & Branching",
            kind="observed_fact",
            items=[f"Line {c.line_start}: {c.label}" for c in structure.conditions[:10]]
            or ["No conditional branches detected."],
        ),
        HowIReadSection(
            title="6. Loops & Iteration",
            kind="observed_fact",
            items=[f"Line {l.line_start}: {l.label}" for l in structure.loops[:10]]
            or ["No loops detected."],
        ),
        HowIReadSection(
            title="7. Execution Stopping Points",
            kind="observed_fact",
            items=[f"Line {s.line_start}: {s.label}" for s in structure.stopping_points[:10]]
            or ["Program runs to natural end-of-file without explicit return/break/exit."],
        ),
        HowIReadSection(
            title="8. Potential Problem Areas",
            kind="inferred_behavior",
            items=(
                [f"Parse error: {pe}" for pe in structure.parse_errors]
                + [f"Line {r.line_start}: {r.label}" for r in structure.potential_risks]
            )
            or ["No obvious static hazards detected. Run the code to verify runtime behavior."],
        ),
    ]

    if lang == "sql" and structure.sql_entities:
        sections.append(
            HowIReadSection(
                title="SQL Structural Breakdown",
                kind="observed_fact",
                items=[
                    f"Tables: {', '.join(structure.sql_entities.get('tables', [])) or 'none'}",
                    f"Joins: {', '.join(structure.sql_entities.get('joins', [])) or 'none'}",
                    f"Aggregations: {', '.join(structure.sql_entities.get('aggregations', [])) or 'none'}",
                    f"Filters: {', '.join(structure.sql_entities.get('filters', [])) or 'none'}",
                ],
            )
        )

    if lang == "bash" and structure.bash_entities:
        sections.append(
            HowIReadSection(
                title="Bash Structural Breakdown",
                kind="observed_fact",
                items=[
                    f"Commands: {', '.join(structure.bash_entities.get('commands', [])) or 'none'}",
                    f"Pipelines: {len(structure.bash_entities.get('pipelines', []))}",
                    f"Exit controls: {', '.join(structure.bash_entities.get('exit_controls', [])) or 'none'}",
                ],
            )
        )

    summary_lines = [
        f"Parser: {structure.parser_used}",
        f"Units: {len(structure.functions)} functions/classes, {len(structure.variables)} variables, {len(structure.conditions)} conditions, {len(structure.loops)} loops",
    ]

    return IntelligenceAnalyzeResponse(
        source_revision_id=source_revision_id,
        detection=detection,
        structure=structure,
        program_purpose=purpose,
        purpose_is_inferred=True,
        sections=sections,
        summary_lines=summary_lines,
    )
