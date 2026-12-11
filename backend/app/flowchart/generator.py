"""Funny Visual Flowchart generator backed by real structural analysis and execution traces."""

from __future__ import annotations

import uuid
from typing import Optional

from app.execution.manager import execution_manager
from app.intelligence.analyzer import analyze_structure
from app.models.execution import ExecutionResultResponse, JobState, TraceMode
from app.models.flowchart import (
    FlowchartEdge,
    FlowchartGenerateRequest,
    FlowchartGenerateResponse,
    FlowchartNode,
    FlowchartNodeState,
)

# Bounded in-memory store for GET /api/flowchart/{analysis_id}
MAX_STORED_FLOWCHARTS = 100
_FLOWCHART_STORE: dict[str, FlowchartGenerateResponse] = {}


def get_flowchart_by_id(analysis_id: str) -> Optional[FlowchartGenerateResponse]:
    return _FLOWCHART_STORE.get(analysis_id)


def _snippet(lines: list[str], line_start: int, line_end: int) -> str:
    s = max(1, line_start) - 1
    e = min(len(lines), max(line_start, line_end))
    chunk = lines[s:e]
    text = "\n".join(chunk[:3]).strip()
    return text if len(text) <= 120 else text[:117] + "..."


def _funny_caption(node_type: str, state: FlowchartNodeState, lang: str) -> str:
    if state == FlowchartNodeState.ERROR:
        if lang == "bash":
            return "Shell command did not cooperate."
        return "Runtime error. We lost the plot."
    if state == FlowchartNodeState.WARNING:
        return "Careful here — this line looks suspicious."

    mapping = {
        "entry": "The program woke up.",
        "function": "Function called for backup.",
        "condition": "Decision time. Choose wisely.",
        "loop": "Loop entered. Here we go again.",
        "assignment": "Variable changed its identity.",
        "io": "SQL query is asking questions." if lang == "sql" else "Speaking to the outside world.",
        "return": "Return statement: I'm out.",
        "break": "Emergency exit from the loop.",
        "continue": "Skipping ahead to the next round.",
        "exit": "Hard stop. Lights out.",
        "exception": "Safety net deployed just in case.",
        "sql_stage": "SQL query is asking questions.",
        "shell_pipeline": "Piping output down the assembly line.",
        "compile_error": "Compiler disagrees with your plan.",
    }
    return mapping.get(node_type, "Doing honest engineering work.")


def generate_flowchart(req: FlowchartGenerateRequest) -> FlowchartGenerateResponse:
    analysis_id = f"fc_{uuid.uuid4().hex[:10]}"
    lang = req.language_id.lower()
    lines = req.source_code.splitlines() or [""]
    structure = analyze_structure(lang, req.source_code, req.source_revision_id)

    # Resolve optional execution job & enforce strict source revision matching!
    job: Optional[ExecutionResultResponse] = None
    trace_revision_matches = True
    stale_warning: Optional[str] = None
    rep_mode = TraceMode.STATIC_ANALYSIS

    if req.execution_job_id:
        candidate = execution_manager.get_job(req.execution_job_id)
        if candidate:
            if candidate.source_revision_id == req.source_revision_id:
                job = candidate
                rep_mode = candidate.trace_mode
            else:
                trace_revision_matches = False
                stale_warning = (
                    f"Execution trace from job {candidate.job_id} belongs to an older revision "
                    f"({candidate.source_revision_id}) and was invalidated for current revision ({req.source_revision_id})."
                )
                rep_mode = TraceMode.STATIC_ANALYSIS

    executed_set = set(job.executed_lines) if job else set()
    error_set = set(job.error_lines) if job else set()
    stopped_set = set(job.stopped_lines) if job else set()
    hit_counts: dict[int, int] = {}
    if job and job.trace_events:
        for ev in job.trace_events:
            hit_counts[ev.line] = hit_counts.get(ev.line, 0) + 1

    risk_lines = {r.line_start for r in structure.potential_risks}

    def resolve_state(line_start: int, line_end: int, node_type: str) -> tuple[FlowchartNodeState, str, int, Optional[str]]:
        span = set(range(line_start, max(line_start, line_end) + 1))
        hits = sum(hit_counts.get(ln, 0) for ln in span)

        if job and (span & error_set):
            err_msg = job.error.message if job.error else (job.compile_stderr or job.stderr)[:140]
            return FlowchartNodeState.ERROR, TraceMode.RUNTIME_OBSERVED.value, hits, err_msg

        if span & risk_lines:
            return FlowchartNodeState.WARNING, TraceMode.STATIC_ANALYSIS.value, hits, "Static risk detected on this range."

        if job and job.trace_mode == TraceMode.RUNTIME_OBSERVED:
            if span & stopped_set:
                return FlowchartNodeState.STOPPED, TraceMode.RUNTIME_OBSERVED.value, hits, None
            if span & executed_set:
                return FlowchartNodeState.RUNNING, TraceMode.RUNTIME_OBSERVED.value, hits, None

        if node_type in ("return", "break", "exit"):
            return FlowchartNodeState.STOPPED, TraceMode.STATIC_ANALYSIS.value, hits, None

        return FlowchartNodeState.BROKEN_DOWN, TraceMode.STATIC_ANALYSIS.value, hits, None

    # Collect ordered structural items by line number
    items: list[tuple[int, int, str, str, str, list[str]]] = []
    # (line_start, line_end, node_type, label, block_name, vars)

    for fn in structure.functions:
        items.append((fn.line_start, fn.line_end, "function", f"{fn.kind} {fn.name} {fn.details}".strip(), fn.name, []))
    for cond in structure.conditions:
        items.append((cond.line_start, cond.line_end, "condition", cond.label, cond.parent or "<module>", []))
    for lp in structure.loops:
        items.append((lp.line_start, lp.line_end, "loop", lp.label, lp.parent or "<module>", []))
    for mut in structure.state_mutations[:8]:
        items.append((mut.line_start, mut.line_end, "assignment", mut.label, mut.parent or "<module>", [mut.label.replace("mutates ", "")]))
    if not structure.state_mutations:
        for v in structure.variables[:6]:
            items.append((v.line_start, v.line_end, "assignment", f"define {v.name}", "<module>", [v.name]))
    for io_op in structure.io_operations[:10]:
        ntype = io_op.kind if io_op.kind in ("sql_stage", "shell_pipeline") else "io"
        items.append((io_op.line_start, io_op.line_end, ntype, io_op.label, io_op.parent or "<module>", []))
    for exc in structure.exceptions[:6]:
        items.append((exc.line_start, exc.line_end, "exception", exc.label, exc.parent or "<module>", []))
    for stp in structure.stopping_points[:8]:
        items.append((stp.line_start, stp.line_end, stp.kind, stp.label, stp.parent or "<module>", []))

    # Deduplicate overlapping identical (line_start, node_type) and sort by line_start
    seen_keys: set[tuple[int, str]] = set()
    ordered_items = []
    for it in sorted(items, key=lambda x: (x[0], x[2])):
        key = (it[0], it[2])
        if key not in seen_keys:
            seen_keys.add(key)
            ordered_items.append(it)

    nodes: list[FlowchartNode] = []
    edges: list[FlowchartEdge] = []

    # Entry node
    entry_state = FlowchartNodeState.RUNNING if (job and job.trace_mode == TraceMode.RUNTIME_OBSERVED and job.executed_lines) else FlowchartNodeState.BROKEN_DOWN
    if job and job.compilation_status == "FAILED":
        entry_state = FlowchartNodeState.ERROR

    entry_id = f"node_{req.source_file_id}_entry"
    nodes.append(
        FlowchartNode(
            id=entry_id,
            source_file_id=req.source_file_id,
            source_revision_id=req.source_revision_id,
            node_type="entry",
            label=f"Start ({req.filename or lang.upper()})",
            funny_caption=(
                "Compiler disagrees with your plan."
                if (job and job.compilation_status == "FAILED")
                else _funny_caption("entry", entry_state, lang)
            ),
            code_snippet=_snippet(lines, 1, min(2, len(lines))),
            line_start=1,
            line_end=1,
            block_name="<entry>",
            state=entry_state,
            evidence_source=rep_mode.value,
            error_message=(job.error.message if (job and job.compilation_status == "FAILED" and job.error) else None),
            position_x=300.0,
            position_y=40.0,
        )
    )

    prev_id = entry_id
    y_cursor = 190.0

    for idx, (ls, le, ntype, label, block_name, var_refs) in enumerate(ordered_items[:24]):
        node_id = f"node_{req.source_file_id}_{ntype}_{ls}_{idx}"
        state, ev_src, hits, err_msg = resolve_state(ls, le, ntype)
        # Stagger x slightly for branches/loops for visual clarity
        x_pos = 300.0
        if ntype == "condition":
            x_pos = 160.0
        elif ntype == "loop":
            x_pos = 440.0
        elif ntype == "function":
            x_pos = 300.0

        nodes.append(
            FlowchartNode(
                id=node_id,
                source_file_id=req.source_file_id,
                source_revision_id=req.source_revision_id,
                node_type=ntype,
                label=label[:56],
                funny_caption=_funny_caption(ntype, state, lang),
                code_snippet=_snippet(lines, ls, le),
                line_start=ls,
                line_end=le,
                block_name=block_name,
                variables=var_refs,
                state=state,
                evidence_source=ev_src,
                confidence=1.0 if ev_src == TraceMode.RUNTIME_OBSERVED.value else 0.85,
                hit_count=hits,
                error_message=err_msg,
                position_x=x_pos,
                position_y=y_cursor,
            )
        )

        edge_kind = "error" if state == FlowchartNodeState.ERROR else ("true_branch" if ntype == "condition" else "flow")
        edges.append(
            FlowchartEdge(
                id=f"edge_{prev_id}_to_{node_id}",
                source=prev_id,
                target=node_id,
                label="error" if edge_kind == "error" else ("branch" if ntype == "condition" else ""),
                edge_kind=edge_kind,
            )
        )
        if ntype == "loop":
            edges.append(
                FlowchartEdge(
                    id=f"edge_loop_{node_id}",
                    source=node_id,
                    target=node_id,
                    label="repeat",
                    edge_kind="loop_back",
                )
            )
        prev_id = node_id
        y_cursor += 155.0

    # If execution had an error on a line not covered by structural nodes, add an explicit error node!
    if job and job.status in (JobState.FAILED, JobState.TIMED_OUT):
        err_ln = job.error_lines[0] if job.error_lines else 1
        already_has_err = any(n.state == FlowchartNodeState.ERROR for n in nodes)
        if not already_has_err:
            err_id = f"node_{req.source_file_id}_error_{err_ln}"
            is_compile = job.compilation_status == "FAILED"
            nodes.append(
                FlowchartNode(
                    id=err_id,
                    source_file_id=req.source_file_id,
                    source_revision_id=req.source_revision_id,
                    node_type="compile_error" if is_compile else "exception",
                    label=(job.error.category.value if job.error else "EXECUTION_ERROR"),
                    funny_caption=(
                        "Compiler disagrees with your plan."
                        if is_compile
                        else _funny_caption("exception", FlowchartNodeState.ERROR, lang)
                    ),
                    code_snippet=_snippet(lines, err_ln, err_ln),
                    line_start=err_ln,
                    line_end=err_ln,
                    block_name="<error>",
                    state=FlowchartNodeState.ERROR,
                    evidence_source=TraceMode.RUNTIME_OBSERVED.value,
                    error_message=job.error.message if job.error else (job.stderr or job.compile_stderr)[:180],
                    position_x=300.0,
                    position_y=y_cursor,
                )
            )
            edges.append(
                FlowchartEdge(
                    id=f"edge_{prev_id}_to_{err_id}",
                    source=prev_id,
                    target=err_id,
                    label="halted",
                    edge_kind="error",
                )
            )
            prev_id = err_id
            y_cursor += 155.0

    # Terminal exit node
    exit_id = f"node_{req.source_file_id}_exit"
    exit_state = (
        FlowchartNodeState.ERROR
        if (job and job.status in (JobState.FAILED, JobState.TIMED_OUT))
        else (FlowchartNodeState.STOPPED if (job and job.status == JobState.COMPLETED) else FlowchartNodeState.BROKEN_DOWN)
    )
    nodes.append(
        FlowchartNode(
            id=exit_id,
            source_file_id=req.source_file_id,
            source_revision_id=req.source_revision_id,
            node_type="exit",
            label=(
                f"Exited (code {job.exit_code})"
                if (job and job.exit_code is not None)
                else "End of Program (Static)"
            ),
            funny_caption=(
                "Runtime error. We lost the plot."
                if exit_state == FlowchartNodeState.ERROR
                else "Return statement: I'm out."
            ),
            code_snippet=_snippet(lines, len(lines), len(lines)),
            line_start=len(lines),
            line_end=len(lines),
            block_name="<exit>",
            state=exit_state,
            evidence_source=rep_mode.value,
            position_x=300.0,
            position_y=y_cursor,
        )
    )
    edges.append(FlowchartEdge(id=f"edge_{prev_id}_to_{exit_id}", source=prev_id, target=exit_id, edge_kind="flow"))

    summary = (
        f"Generated {len(nodes)} nodes ({rep_mode.value}) from {structure.parser_used} "
        f"for revision {req.source_revision_id}."
    )

    resp = FlowchartGenerateResponse(
        analysis_id=analysis_id,
        source_file_id=req.source_file_id,
        source_revision_id=req.source_revision_id,
        language_id=lang,
        representation_mode=rep_mode,
        trace_revision_matches=trace_revision_matches,
        stale_trace_warning=stale_warning,
        nodes=nodes,
        edges=edges,
        summary=summary,
    )
    if len(_FLOWCHART_STORE) >= MAX_STORED_FLOWCHARTS:
        oldest_key = next(iter(_FLOWCHART_STORE))
        _FLOWCHART_STORE.pop(oldest_key, None)
    _FLOWCHART_STORE[analysis_id] = resp
    return resp
