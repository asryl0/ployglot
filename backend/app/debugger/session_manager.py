"""Isolated interactive debugging session manager with variable state timeline."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from app.execution.sandbox import _kill_process_tree, _sanitized_env, resolve_active_sandbox_mode
from app.logging_config import audit_log
from app.projects.service import normalize_relative_path
from app.registry.languages import resolve_python_executable
from app.security.code_guard import inspect_source_for_sandbox_escape

SESSION_TTL_SEC = 300.0
MAX_SESSIONS = 20


@dataclass
class DebugSession:
    session_id: str
    owner_id: str
    language_id: str
    entry_file: str
    source_revision_id: str
    workdir: Path
    proc: subprocess.Popen
    breakpoints: dict[str, list[int]] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    current_state: dict[str, Any] = field(default_factory=dict)
    status: str = "PAUSED"  # PAUSED | TERMINATED
    last_activity: float = field(default_factory=time.monotonic)
    lock: threading.Lock = field(default_factory=threading.Lock)


class DebuggerSessionManager:
    def __init__(self) -> None:
        self._sessions: dict[str, DebugSession] = {}

    def capabilities(self) -> dict[str, Any]:
        return {
            "python": {
                "supported": True,
                "engine": "Python stdlib bdb.Bdb (isolated subprocess)",
                "features": [
                    "breakpoints",
                    "step_into",
                    "step_over",
                    "step_out",
                    "continue",
                    "restart",
                    "call_stack",
                    "visual_variable_tracking",
                    "state_timeline",
                ],
            },
            "other_languages": {
                "supported": False,
                "reason": "Interactive step-by-step protocol adapters (GDB/LLDB/Node Inspector) are not attached on this host; run-time execution and static/flowchart analysis remain available.",
            },
        }

    def _cleanup_expired(self) -> None:
        now = time.monotonic()
        for sid in list(self._sessions.keys()):
            sess = self._sessions[sid]
            if (now - sess.last_activity) > SESSION_TTL_SEC or sess.status == "TERMINATED":
                self.stop_session(sid, sess.owner_id, force=True)

    def _read_event(self, proc: subprocess.Popen, timeout_sec: float = 8.0) -> dict[str, Any]:
        result: list[str] = []

        def reader() -> None:
            if proc.stdout:
                line = proc.stdout.readline()
                if line:
                    result.append(line)

        t = threading.Thread(target=reader, daemon=True)
        t.start()
        t.join(timeout=timeout_sec)
        if t.is_alive():
            _kill_process_tree(proc.pid)
            return {"event": "terminated", "stderr": "Debugger step timed out and session was terminated.", "stdout": ""}
        if not result:
            return {"event": "terminated", "stdout": "", "stderr": ""}
        try:
            return json.loads(result[0])
        except Exception:
            return {"event": "terminated", "stdout": "", "stderr": result[0]}

    def start_session(
        self,
        owner_id: str,
        language_id: str,
        files: list[dict[str, str]],
        entry_file: str,
        source_revision_id: str,
        breakpoints: Optional[dict[str, list[int]]] = None,
        stop_on_entry: bool = True,
    ) -> dict[str, Any]:
        self._cleanup_expired()
        lang = language_id.lower()
        if lang != "python":
            return {
                "supported": False,
                "language_id": lang,
                "message": f"Interactive step-by-step debugging is currently supported for Python (bdb). '{lang.upper()}' debugger protocol is not available on this host.",
            }

        if len(self._sessions) >= MAX_SESSIONS:
            # Evict oldest session
            oldest = min(self._sessions.values(), key=lambda s: s.last_activity)
            self.stop_session(oldest.session_id, oldest.owner_id, force=True)

        sandbox_mode = resolve_active_sandbox_mode()
        for f in files:
            violation = inspect_source_for_sandbox_escape(lang, f.get("content", ""), sandbox_mode)
            if violation:
                raise ValueError(f"Blocked by sandbox security policy: {violation}")

        sid = f"dbg_{uuid.uuid4().hex[:10]}"
        workdir = Path(tempfile.mkdtemp(prefix=f"codepilot_dbg_{sid}_"))
        proc: Optional[subprocess.Popen] = None
        try:
            norm_entry = normalize_relative_path(entry_file)

            for f in files:
                rel = normalize_relative_path(f["path"])
                dest = (workdir / rel).resolve()
                if not str(dest).startswith(str(workdir.resolve())):
                    raise ValueError(f"Unsafe debug file path: {f['path']}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(f["content"], encoding="utf-8")

            py = resolve_python_executable()
            worker = Path(__file__).resolve().parent / "python_dap_worker.py"
            env = _sanitized_env(workdir)

            proc = subprocess.Popen(
                [py, "-u", "-B", str(worker), str(workdir), norm_entry],
                cwd=str(workdir),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                env=env,
            )

            bp_map = breakpoints or {}
            assert proc.stdin is not None
            proc.stdin.write(json.dumps({"breakpoints": bp_map, "stop_on_entry": stop_on_entry}) + "\n")
            proc.stdin.flush()

            first_ev = self._read_event(proc)
            status = "TERMINATED" if first_ev.get("event") == "terminated" else "PAUSED"

            sess = DebugSession(
                session_id=sid,
                owner_id=owner_id,
                language_id=lang,
                entry_file=norm_entry,
                source_revision_id=source_revision_id,
                workdir=workdir,
                proc=proc,
                breakpoints=bp_map,
                history=[first_ev],
                current_state=first_ev,
                status=status,
            )
        except Exception:
            if proc is not None:
                try:
                    if proc.poll() is None:
                        _kill_process_tree(proc.pid)
                except Exception:
                    pass
                try:
                    proc.wait(timeout=2)
                except Exception:
                    pass
                for stream in (proc.stdin, proc.stdout, proc.stderr):
                    if stream is not None:
                        try:
                            stream.close()
                        except Exception:
                            pass
            shutil.rmtree(workdir, ignore_errors=True)
            raise

        self._sessions[sid] = sess
        audit_log("debug_session_started", session_id=sid, owner_id=owner_id, entry_file=norm_entry)

        if status == "TERMINATED":
            self._cleanup_process(sess)

        return self._format_response(sess)

    def send_command(self, session_id: str, owner_id: str, cmd: str, breakpoints: Optional[dict[str, list[int]]] = None) -> dict[str, Any]:
        sess = self._sessions.get(session_id)
        if not sess:
            raise KeyError(f"Debug session '{session_id}' not found.")
        if sess.owner_id != owner_id:
            raise PermissionError("Forbidden: debug session belongs to another user.")

        with sess.lock:
            sess.last_activity = time.monotonic()
            if sess.status == "TERMINATED":
                return self._format_response(sess)

            assert sess.proc.stdin is not None
            payload: dict[str, Any] = {"cmd": cmd}
            if cmd == "set_breakpoints" and breakpoints is not None:
                sess.breakpoints = breakpoints
                payload["breakpoints"] = breakpoints

            try:
                sess.proc.stdin.write(json.dumps(payload) + "\n")
                sess.proc.stdin.flush()
            except Exception:
                sess.status = "TERMINATED"
                self._cleanup_process(sess)
                return self._format_response(sess)

            ev = self._read_event(sess.proc)
            if ev.get("event") == "breakpoints_updated":
                return self._format_response(sess)

            sess.current_state = ev
            sess.history.append(ev)
            if ev.get("event") == "terminated" or cmd == "stop":
                sess.status = "TERMINATED"
                self._cleanup_process(sess)
            return self._format_response(sess)

    def stop_session(self, session_id: str, owner_id: str, force: bool = False) -> dict[str, Any]:
        sess = self._sessions.get(session_id)
        if not sess:
            return {"stopped": True, "session_id": session_id}
        if not force and sess.owner_id != owner_id:
            raise PermissionError("Forbidden: debug session belongs to another user.")
        sess.status = "TERMINATED"
        self._cleanup_process(sess)
        self._sessions.pop(session_id, None)
        audit_log("debug_session_stopped", session_id=session_id)
        return {"stopped": True, "session_id": session_id}

    def _cleanup_process(self, sess: DebugSession) -> None:
        try:
            if sess.proc.poll() is None:
                _kill_process_tree(sess.proc.pid)
        except Exception:
            pass
        try:
            sess.proc.wait(timeout=2)
        except Exception:
            pass
        for stream in (sess.proc.stdin, sess.proc.stdout, sess.proc.stderr):
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass
        shutil.rmtree(sess.workdir, ignore_errors=True)

    def _format_response(self, sess: DebugSession) -> dict[str, Any]:
        return {
            "supported": True,
            "session_id": sess.session_id,
            "language_id": sess.language_id,
            "entry_file": sess.entry_file,
            "source_revision_id": sess.source_revision_id,
            "status": sess.status,
            "breakpoints": sess.breakpoints,
            "current_state": sess.current_state,
            "timeline_length": len(sess.history),
            "timeline": sess.history,
        }


debugger_manager = DebuggerSessionManager()
