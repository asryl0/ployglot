"""AST and structural code analysis engine for all 12 languages."""

from __future__ import annotations

import ast
import re
from typing import Optional

from app.models.intelligence import CodeSymbol, ControlBlock, StructuralAnalysis


def _analyze_python_ast(source_code: str, revision_id: str) -> StructuralAnalysis:
    lines = source_code.splitlines()
    analysis = StructuralAnalysis(
        language_id="python",
        source_revision_id=revision_id,
        parser_used="python_stdlib_ast",
        line_count=len(lines),
    )

    try:
        tree = ast.parse(source_code)
    except SyntaxError as exc:
        analysis.parse_errors.append(f"SyntaxError at line {exc.lineno}: {exc.msg}")
        return _analyze_generic_structured("python", source_code, revision_id, existing_errors=analysis.parse_errors)

    seen_vars: set[str] = set()
    assigned_count: dict[str, int] = {}

    def walk_block(node: ast.AST, parent_name: str = "<module>") -> None:
        for child in ast.iter_child_nodes(node):
            ln_start = getattr(child, "lineno", 1)
            ln_end = getattr(child, "end_lineno", ln_start) or ln_start

            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                params = [a.arg for a in child.args.args]
                analysis.functions.append(
                    CodeSymbol(
                        name=child.name,
                        kind="function",
                        line_start=ln_start,
                        line_end=ln_end,
                        details=f"params({', '.join(params)})",
                    )
                )
                for p in params:
                    analysis.parameters.append(
                        CodeSymbol(name=p, kind="parameter", line_start=ln_start, line_end=ln_start, details=f"in {child.name}()")
                    )
                walk_block(child, parent_name=child.name)
                continue

            if isinstance(child, ast.ClassDef):
                analysis.functions.append(
                    CodeSymbol(name=child.name, kind="class", line_start=ln_start, line_end=ln_end, details="class definition")
                )
                walk_block(child, parent_name=child.name)
                continue

            if isinstance(child, ast.If):
                test_src = ast.unparse(child.test) if hasattr(ast, "unparse") else "condition"
                analysis.conditions.append(
                    ControlBlock(kind="condition", label=f"if {test_src}", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.For):
                target_src = ast.unparse(child.target) if hasattr(ast, "unparse") else "item"
                iter_src = ast.unparse(child.iter) if hasattr(ast, "unparse") else "iterable"
                analysis.loops.append(
                    ControlBlock(kind="loop", label=f"for {target_src} in {iter_src}", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.While):
                test_src = ast.unparse(child.test) if hasattr(ast, "unparse") else "condition"
                analysis.loops.append(
                    ControlBlock(kind="loop", label=f"while {test_src}", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
                if isinstance(child.test, ast.Constant) and child.test.value is True:
                    has_break = any(isinstance(n, (ast.Break, ast.Return)) for n in ast.walk(child))
                    if not has_break:
                        analysis.potential_risks.append(
                            ControlBlock(
                                kind="risk",
                                label="Possible infinite while True loop without break/return",
                                line_start=ln_start,
                                line_end=ln_end,
                                parent=parent_name,
                            )
                        )
            elif isinstance(child, ast.Try):
                analysis.exceptions.append(
                    ControlBlock(kind="try_except", label="try / except block", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.Return):
                val = ast.unparse(child.value) if child.value and hasattr(ast, "unparse") else "None"
                analysis.stopping_points.append(
                    ControlBlock(kind="return", label=f"return {val}", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.Break):
                analysis.stopping_points.append(
                    ControlBlock(kind="break", label="break", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.Continue):
                analysis.stopping_points.append(
                    ControlBlock(kind="continue", label="continue", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, ast.Raise):
                analysis.exceptions.append(
                    ControlBlock(kind="raise", label="raise exception", line_start=ln_start, line_end=ln_end, parent=parent_name)
                )
            elif isinstance(child, (ast.Assign, ast.AugAssign)):
                targets = child.targets if isinstance(child, ast.Assign) else [child.target]
                for t in targets:
                    if isinstance(t, ast.Name):
                        assigned_count[t.id] = assigned_count.get(t.id, 0) + 1
                        if t.id not in seen_vars:
                            seen_vars.add(t.id)
                            analysis.variables.append(
                                CodeSymbol(name=t.id, kind="variable", line_start=ln_start, line_end=ln_end, details=f"in {parent_name}")
                            )
                        if isinstance(child, ast.AugAssign) or assigned_count[t.id] > 1:
                            analysis.state_mutations.append(
                                ControlBlock(kind="mutation", label=f"mutates {t.id}", line_start=ln_start, line_end=ln_end, parent=parent_name)
                            )
            elif isinstance(child, ast.Call):
                fn_name = ""
                if isinstance(child.func, ast.Name):
                    fn_name = child.func.id
                elif isinstance(child.func, ast.Attribute):
                    fn_name = child.func.attr
                if fn_name in ("print", "input", "open", "write", "read"):
                    analysis.io_operations.append(
                        ControlBlock(kind="io", label=f"{fn_name}()", line_start=ln_start, line_end=ln_end, parent=parent_name)
                    )
                if fn_name in ("exit", "quit"):
                    analysis.stopping_points.append(
                        ControlBlock(kind="exit", label=f"{fn_name}()", line_start=ln_start, line_end=ln_end, parent=parent_name)
                    )
            elif isinstance(child, ast.BinOp) and isinstance(child.op, (ast.Div, ast.FloorDiv, ast.Mod)):
                if isinstance(child.right, ast.Constant) and child.right.value == 0:
                    analysis.potential_risks.append(
                        ControlBlock(
                            kind="risk",
                            label="Direct division by zero literal",
                            line_start=ln_start,
                            line_end=ln_end,
                            parent=parent_name,
                        )
                    )

            walk_block(child, parent_name=parent_name)

    walk_block(tree)
    return analysis


def _analyze_sql(source_code: str, revision_id: str) -> StructuralAnalysis:
    lines = source_code.splitlines()
    analysis = StructuralAnalysis(
        language_id="sql",
        source_revision_id=revision_id,
        parser_used="sqlite_sql_structural_parser",
        line_count=len(lines),
    )
    tables = sorted(set(re.findall(r"\b(?:CREATE\s+TABLE(?:\s+IF\s+NOT\s+EXISTS)?|FROM|INTO|UPDATE|JOIN)\s+[`\"']?([A-Za-z_]\w*)[`\"']?", source_code, re.I)))
    joins = re.findall(r"\b((?:INNER|LEFT|RIGHT|CROSS|FULL)?\s*JOIN\s+[A-Za-z_]\w*)", source_code, re.I)
    aggs = sorted(set(re.findall(r"\b(COUNT|SUM|AVG|MIN|MAX)\s*\(", source_code, re.I)))
    filters = re.findall(r"\bWHERE\s+([^\n;]+)", source_code, re.I)
    mods = re.findall(r"\b(INSERT|UPDATE|DELETE|CREATE\s+TABLE|DROP\s+TABLE|ALTER\s+TABLE)\b", source_code, re.I)

    analysis.sql_entities = {
        "tables": tables,
        "joins": [j.strip() for j in joins],
        "filters": [f.strip() for f in filters],
        "aggregations": [a.upper() for a in aggs],
        "modifications": sorted(set(m.upper() for m in mods)),
    }

    for t in tables:
        ln = next((i + 1 for i, l in enumerate(lines) if re.search(rf"\b{re.escape(t)}\b", l, re.I)), 1)
        analysis.variables.append(CodeSymbol(name=t, kind="table", line_start=ln, line_end=ln, details="SQL table"))

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("--"):
            continue
        if re.match(r"^(CREATE|INSERT|SELECT|UPDATE|DELETE|WITH)\b", s, re.I):
            analysis.io_operations.append(ControlBlock(kind="sql_stage", label=s[:64], line_start=i, line_end=i))
        if re.search(r"\bWHERE\b", s, re.I):
            analysis.conditions.append(ControlBlock(kind="condition", label=s[:64], line_start=i, line_end=i))
        if re.search(r"\b(DELETE\s+FROM|UPDATE)\b", s, re.I) and not re.search(r"\bWHERE\b", source_code[source_code.find(s):source_code.find(s) + 120], re.I):
            analysis.potential_risks.append(ControlBlock(kind="risk", label="Data modification without WHERE clause", line_start=i, line_end=i))

    return analysis


def _analyze_bash(source_code: str, revision_id: str) -> StructuralAnalysis:
    lines = source_code.splitlines()
    analysis = StructuralAnalysis(
        language_id="bash",
        source_revision_id=revision_id,
        parser_used="bash_structural_parser",
        line_count=len(lines),
    )
    commands: list[str] = []
    pipelines: list[str] = []

    for i, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        fn_m = re.match(r"^(?:function\s+)?([A-Za-z_]\w*)\s*\(\s*\)\s*\{?", s)
        if fn_m:
            analysis.functions.append(CodeSymbol(name=fn_m.group(1), kind="function", line_start=i, line_end=i))
            continue
        var_m = re.match(r"^(?:export\s+|local\s+)?([A-Za-z_]\w*)=", s)
        if var_m:
            analysis.variables.append(CodeSymbol(name=var_m.group(1), kind="variable", line_start=i, line_end=i))
        if re.match(r"^(if|elif)\b", s):
            analysis.conditions.append(ControlBlock(kind="condition", label=s[:60], line_start=i, line_end=i))
        elif re.match(r"^(for|while|until)\b", s):
            analysis.loops.append(ControlBlock(kind="loop", label=s[:60], line_start=i, line_end=i))
        elif re.match(r"^(exit|return|break|continue)\b", s):
            analysis.stopping_points.append(ControlBlock(kind=s.split()[0], label=s[:60], line_start=i, line_end=i))
        elif "|" in s and not "||" in s:
            pipelines.append(s[:64])
            analysis.io_operations.append(ControlBlock(kind="shell_pipeline", label=s[:64], line_start=i, line_end=i))
        else:
            cmd = s.split()[0]
            if cmd not in ("fi", "done", "then", "else", "do", "{", "}"):
                commands.append(cmd)
                if cmd in ("echo", "printf", "read", "cat"):
                    analysis.io_operations.append(ControlBlock(kind="io", label=s[:60], line_start=i, line_end=i))

    analysis.bash_entities = {
        "commands": sorted(set(commands)),
        "pipelines": pipelines,
        "exit_controls": [b.label for b in analysis.stopping_points],
    }
    return analysis


def _find_brace_block_end(lines: list[str], start_line_1based: int) -> int:
    """Resolve closing brace line for brace-delimited languages so Jump-to-Code highlights full blocks."""
    depth = 0
    saw_open = False
    for i in range(start_line_1based - 1, len(lines)):
        for ch in lines[i]:
            if ch == "{":
                depth += 1
                saw_open = True
            elif ch == "}":
                depth -= 1
                if saw_open and depth <= 0:
                    return i + 1
        if not saw_open and i - (start_line_1based - 1) >= 2:
            break
    return start_line_1based


def _analyze_generic_structured(
    language_id: str,
    source_code: str,
    revision_id: str,
    existing_errors: Optional[list[str]] = None,
) -> StructuralAnalysis:
    lines = source_code.splitlines()
    analysis = StructuralAnalysis(
        language_id=language_id,
        source_revision_id=revision_id,
        parser_used=f"{language_id}_structured_parser",
        parse_errors=list(existing_errors or []),
        line_count=len(lines),
    )

    fn_patterns = [
        re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$]\w*)\s*\(([^)]*)\)"),
        re.compile(r"^\s*(?:public|private|protected)?\s*(?:static\s+)?(?:[\w<>\[\]]+\s+)+([A-Za-z_]\w*)\s*\(([^)]*)\)\s*\{"),
        re.compile(r"^\s*fn\s+([A-Za-z_]\w*)\s*\(([^)]*)\)"),
        re.compile(r"^\s*func\s+(?:\([^)]+\)\s*)?([A-Za-z_]\w*)\s*\(([^)]*)\)"),
        re.compile(r"^\s*def\s+([A-Za-z_]\w*)"),
        re.compile(r"^\s*(?:const|let|var)\s+([A-Za-z_$]\w*)\s*=\s*(?:async\s*)?\(([^)]*)\)\s*=>"),
    ]
    var_patterns = [
        re.compile(r"^\s*(?:const|let|var)\s+([A-Za-z_$]\w*)(?:\s*:\s*[^=]+)?\s*="),
        re.compile(r"^\s*(?:int|long|double|float|char|bool|string|std::string|auto|String|var)\s+([A-Za-z_]\w*)\s*="),
        re.compile(r"^\s*([A-Za-z_]\w*)\s*:="),
        re.compile(r"^\s*\$([A-Za-z_]\w*)\s*="),
    ]

    seen_vars: set[str] = set()
    for idx, line in enumerate(lines, start=1):
        s = line.strip()
        if not s or s.startswith("//") or s.startswith("/*") or s.startswith("*"):
            continue

        # Functions
        matched_fn = False
        for fp in fn_patterns:
            m = fp.match(line)
            if m and m.group(1) not in ("if", "for", "while", "switch", "catch"):
                fn_name = m.group(1)
                params = m.group(2).strip() if m.lastindex and m.lastindex >= 2 else ""
                end_ln = _find_brace_block_end(lines, idx) if language_id != "ruby" else idx
                analysis.functions.append(
                    CodeSymbol(name=fn_name, kind="function", line_start=idx, line_end=end_ln, details=f"params({params})")
                )
                matched_fn = True
                break
        if matched_fn:
            continue

        # Variables
        for vp in var_patterns:
            vm = vp.match(line)
            if vm:
                vname = vm.group(1)
                if vname not in seen_vars:
                    seen_vars.add(vname)
                    analysis.variables.append(CodeSymbol(name=vname, kind="variable", line_start=idx, line_end=idx))
                break

        # Control flow
        if re.match(r"^(if|else\s+if|elif|switch|match)\b", s):
            end_ln = _find_brace_block_end(lines, idx) if language_id != "ruby" else idx
            analysis.conditions.append(ControlBlock(kind="condition", label=s[:64], line_start=idx, line_end=end_ln))
        elif re.match(r"^(for|while|loop|do)\b", s) or ".each do" in s:
            end_ln = _find_brace_block_end(lines, idx) if language_id != "ruby" else idx
            analysis.loops.append(ControlBlock(kind="loop", label=s[:64], line_start=idx, line_end=end_ln))
        elif re.match(r"^(return|break|continue|exit|panic!)\b", s):
            kind = s.split()[0].rstrip("!;(")
            analysis.stopping_points.append(ControlBlock(kind=kind, label=s[:64], line_start=idx, line_end=idx))
        elif re.match(r"^(try|catch|throw|rescue|raise)\b", s):
            analysis.exceptions.append(ControlBlock(kind="try_except", label=s[:64], line_start=idx, line_end=idx))

        # I/O operations
        if re.search(r"\b(printf|scanf|cout|cin|console\.log|System\.out\.print|fmt\.Print|println!|echo|puts|print)\b", s):
            analysis.io_operations.append(ControlBlock(kind="io", label=s[:64], line_start=idx, line_end=idx))

        # Simple risk heuristics
        if re.search(r"while\s*\(\s*(true|1)\s*\)", s):
            analysis.potential_risks.append(ControlBlock(kind="risk", label="Potential infinite loop condition", line_start=idx, line_end=idx))
        if re.search(r"/\s*0(\s|;|\)|$)", s):
            analysis.potential_risks.append(ControlBlock(kind="risk", label="Literal division by zero", line_start=idx, line_end=idx))

    return analysis


def analyze_structure(language_id: str, source_code: str, revision_id: str) -> StructuralAnalysis:
    lang = language_id.lower()
    if lang == "python":
        return _analyze_python_ast(source_code, revision_id)
    if lang == "sql":
        return _analyze_sql(source_code, revision_id)
    if lang == "bash":
        return _analyze_bash(source_code, revision_id)
    return _analyze_generic_structured(lang, source_code, revision_id)
