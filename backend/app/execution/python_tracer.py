"""Standalone Python trace wrapper executed in the isolated job subprocess.

Records genuine line-level execution events using sys.settrace without altering
program stdout/stderr or exit code.
"""

from __future__ import annotations

import json
import os
import runpy
import sys
import traceback
from pathlib import Path

MAX_TRACE_EVENTS = 500


def _safe_repr(val: object) -> str:
    try:
        r = repr(val)
        return r if len(r) <= 60 else r[:57] + "..."
    except Exception:
        return "<unrepr>"


def main() -> int:
    if len(sys.argv) < 3:
        sys.stderr.write("Usage: python_tracer.py <script_path> <trace_out_json>\n")
        return 2

    script_path = str(Path(sys.argv[1]).resolve())
    trace_out = Path(sys.argv[2])
    target_norm = os.path.normcase(script_path)

    events: list[dict] = []
    step = 0

    def tracer(frame, event, arg):
        nonlocal step
        if step >= MAX_TRACE_EVENTS:
            return None
        filename = os.path.normcase(os.path.abspath(frame.f_code.co_filename))
        if filename != target_norm:
            return tracer
        if event in ("line", "call", "return", "exception"):
            step += 1
            loc_preview = {}
            for k, v in list(frame.f_locals.items())[:8]:
                if not k.startswith("__"):
                    loc_preview[k] = _safe_repr(v)
            events.append(
                {
                    "step": step,
                    "event_type": event,
                    "line": frame.f_lineno,
                    "function_name": frame.f_code.co_name,
                    "locals_preview": loc_preview,
                }
            )
        return tracer

    # Adjust sys.argv and sys.path to mirror `python3 -B main.py`
    sys.argv = [script_path]
    script_dir = str(Path(script_path).parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

    exit_code = 0
    sys.settrace(tracer)
    try:
        runpy.run_path(script_path, run_name="__main__")
    except SystemExit as exc:
        if isinstance(exc.code, int):
            exit_code = exc.code
        elif exc.code is None:
            exit_code = 0
        else:
            sys.stderr.write(f"{exc.code}\n")
            exit_code = 1
    except SyntaxError:
        sys.settrace(None)
        traceback.print_exc()
        exit_code = 1
    except BaseException:
        sys.settrace(None)
        traceback.print_exc()
        exit_code = 1
    finally:
        sys.settrace(None)
        try:
            trace_out.write_text(json.dumps(events), encoding="utf-8")
        except Exception:
            pass

    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
