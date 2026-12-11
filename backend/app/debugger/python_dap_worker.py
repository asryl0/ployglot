"""Real interactive Python step-by-step debugger worker using stdlib bdb.Bdb.

Communicates over newline-delimited JSON on original stdin/stdout while capturing
user program stdout/stderr cleanly in StringIO buffers.
"""

from __future__ import annotations

import bdb
import io
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any


def _serialize_value(val: Any, depth: int = 0) -> tuple[str, Any]:
    """Return (repr_str, structured_preview) safely without exposing huge blobs."""
    if depth > 2:
        return repr(val)[:60], None
    if val is None or isinstance(val, (bool, int, float)):
        return repr(val), val
    if isinstance(val, str):
        r = repr(val)
        return (r if len(r) <= 100 else r[:97] + "..."), (val if len(val) <= 100 else val[:97] + "...")
    if isinstance(val, (list, tuple, set)):
        items = list(val)[:12]
        preview = [_serialize_value(x, depth + 1)[1] for x in items]
        r = repr(val)
        return (r if len(r) <= 120 else r[:117] + "..."), preview
    if isinstance(val, dict):
        items = list(val.items())[:12]
        preview = {str(k): _serialize_value(v, depth + 1)[1] for k, v in items}
        r = repr(val)
        return (r if len(r) <= 120 else r[:117] + "..."), preview
    r = repr(val)
    return (r if len(r) <= 100 else r[:97] + "..."), None


class CodePilotDebugger(bdb.Bdb):
    def __init__(self, workdir: Path, entry_file: Path, proto_in, proto_out, out_buf: io.StringIO, err_buf: io.StringIO):
        super().__init__()
        self.workdir = workdir.resolve()
        self.entry_file = entry_file.resolve()
        self.proto_in = proto_in
        self.proto_out = proto_out
        self.out_buf = out_buf
        self.err_buf = err_buf
        self.prev_vars: dict[str, str] = {}
        self.step_index = 0
        self.stop_on_entry = True
        self.initial_continue = False

    def _emit(self, payload: dict[str, Any]) -> None:
        self.proto_out.write(json.dumps(payload, default=str) + "\n")
        self.proto_out.flush()

    def _rel_path(self, filename: str) -> str | None:
        try:
            p = Path(filename).resolve()
            rel = p.relative_to(self.workdir)
            return rel.as_posix()
        except Exception:
            return None

    def _collect_variables(self, frame) -> list[dict[str, Any]]:
        variables: list[dict[str, Any]] = []
        current_map: dict[str, str] = {}

        for name, val in frame.f_locals.items():
            if name.startswith("__") or callable(val) and getattr(val, "__module__", "") == "builtins":
                continue
            if type(val).__name__ == "module":
                continue
            val_repr, structured = _serialize_value(val)
            current_map[name] = val_repr
            prev = self.prev_vars.get(name)
            changed = (name not in self.prev_vars) or (prev != val_repr)
            variables.append(
                {
                    "name": name,
                    "value": val_repr,
                    "type": type(val).__name__,
                    "scope": "local" if frame.f_code.co_name != "<module>" else "module",
                    "function": frame.f_code.co_name,
                    "structured": structured,
                    "previous_value": prev,
                    "changed": changed,
                }
            )
        self.prev_vars = current_map
        return variables

    def _collect_stack(self, frame) -> list[dict[str, Any]]:
        stack: list[dict[str, Any]] = []
        cur = frame
        while cur is not None:
            rel = self._rel_path(cur.f_code.co_filename)
            if rel is not None:
                stack.append(
                    {
                        "file": rel,
                        "line": cur.f_lineno,
                        "function": cur.f_code.co_name,
                    }
                )
            cur = cur.f_back
        return stack

    def _wait_command(self, frame, event_kind: str, exception_msg: str | None = None) -> None:
        rel = self._rel_path(frame.f_code.co_filename)
        if rel is None:
            self.set_continue()
            return

        self.step_index += 1
        self._emit(
            {
                "event": event_kind,
                "step": self.step_index,
                "file": rel,
                "line": frame.f_lineno,
                "function": frame.f_code.co_name,
                "variables": self._collect_variables(frame),
                "call_stack": self._collect_stack(frame),
                "stdout": self.out_buf.getvalue(),
                "stderr": self.err_buf.getvalue(),
                "exception": exception_msg,
            }
        )

        while True:
            raw = self.proto_in.readline()
            if not raw:
                self.set_quit()
                return
            try:
                cmd_obj = json.loads(raw)
            except Exception:
                continue
            cmd = cmd_obj.get("cmd")
            if cmd == "set_breakpoints":
                self.clear_all_breaks()
                for rel_f, line_list in (cmd_obj.get("breakpoints") or {}).items():
                    full_f = str((self.workdir / rel_f).resolve())
                    for ln in line_list:
                        self.set_break(full_f, int(ln))
                self._emit({"event": "breakpoints_updated", "breakpoints": cmd_obj.get("breakpoints") or {}})
            elif cmd == "step_into":
                self.set_step()
                return
            elif cmd == "step_over":
                self.set_next(frame)
                return
            elif cmd == "step_out":
                self.set_return(frame)
                return
            elif cmd == "continue":
                self.set_continue()
                return
            elif cmd == "stop":
                self.set_quit()
                return

    def user_line(self, frame) -> None:
        rel = self._rel_path(frame.f_code.co_filename)
        if rel is None:
            return
        if self.stop_on_entry:
            self.stop_on_entry = False
            if self.initial_continue and not self.get_break(self.canonic(frame.f_code.co_filename), frame.f_lineno):
                self.set_continue()
                return
        self._wait_command(frame, "stopped")

    def user_exception(self, frame, exc_info) -> None:
        rel = self._rel_path(frame.f_code.co_filename)
        if rel is None:
            return
        exc_type, exc_val, _ = exc_info
        if exc_type is bdb.BdbQuit:
            return
        self._wait_command(frame, "exception", exception_msg=f"{exc_type.__name__}: {exc_val}")


def main() -> int:
    if len(sys.argv) < 3:
        return 2
    workdir = Path(sys.argv[1]).resolve()
    entry_file = (workdir / sys.argv[2]).resolve()

    proto_in = sys.stdin
    proto_out = sys.stdout
    out_buf = io.StringIO()
    err_buf = io.StringIO()

    # Wait for initial config message (breakpoints, stop_on_entry)
    init_raw = proto_in.readline()
    init_cfg = json.loads(init_raw) if init_raw else {}

    dbg = CodePilotDebugger(workdir, entry_file, proto_in, proto_out, out_buf, err_buf)
    dbg.stop_on_entry = bool(init_cfg.get("stop_on_entry", True))
    dbg.initial_continue = not dbg.stop_on_entry
    for rel_f, line_list in (init_cfg.get("breakpoints") or {}).items():
        full_f = str((workdir / rel_f).resolve())
        for ln in line_list:
            dbg.set_break(full_f, int(ln))

    if str(workdir) not in sys.path:
        sys.path.insert(0, str(workdir))
    if str(entry_file.parent) not in sys.path:
        sys.path.insert(0, str(entry_file.parent))

    source = entry_file.read_text(encoding="utf-8")
    sys.stdout = out_buf
    sys.stderr = err_buf
    try:
        code_obj = compile(source, str(entry_file), "exec")
        globs = {"__name__": "__main__", "__file__": str(entry_file)}
        dbg.run(code_obj, globs, globs)
    except bdb.BdbQuit:
        pass
    except Exception:
        traceback.print_exc(file=err_buf)
    finally:
        sys.stdout = proto_out
        sys.stderr = sys.__stderr__

    dbg._emit(
        {
            "event": "terminated",
            "step": dbg.step_index + 1,
            "stdout": out_buf.getvalue(),
            "stderr": err_buf.getvalue(),
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
