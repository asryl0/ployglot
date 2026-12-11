"""Dual-mode execution sandbox: Docker isolation when daemon is available, hardened restricted subprocess fallback."""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import settings
from app.logging_config import audit_log


@dataclass
class SandboxRunOutput:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: float
    timed_out: bool
    output_truncated: bool
    sandbox_mode: str


_DOCKER_CACHE: tuple[float, bool] = (0.0, False)
_SANDBOX_MODE_CACHE: tuple[float, str] = (0.0, "")
_CACHE_TTL_SEC = 60.0


def is_docker_daemon_available(force: bool = False) -> bool:
    global _DOCKER_CACHE
    now = time.monotonic()
    if not force and _DOCKER_CACHE[0] > 0 and (now - _DOCKER_CACHE[0]) < _CACHE_TTL_SEC:
        return _DOCKER_CACHE[1]
    docker = shutil.which("docker")
    if not docker:
        _DOCKER_CACHE = (now, False)
        return False
    try:
        proc = subprocess.run(
            [docker, "info", "--format", "{{.ServerVersion}}"],
            capture_output=True,
            text=True,
            timeout=2.5,
        )
        ok = proc.returncode == 0 and bool(proc.stdout.strip())
        _DOCKER_CACHE = (now, ok)
        return ok
    except Exception:
        _DOCKER_CACHE = (now, False)
        return False


def resolve_active_sandbox_mode(force: bool = False) -> str:
    global _SANDBOX_MODE_CACHE
    now = time.monotonic()
    if not force and _SANDBOX_MODE_CACHE[0] > 0 and (now - _SANDBOX_MODE_CACHE[0]) < _CACHE_TTL_SEC:
        return _SANDBOX_MODE_CACHE[1]
    mode = settings.codepilot_sandbox_mode
    resolved = "restricted_process"
    if mode == "docker":
        resolved = "docker" if is_docker_daemon_available(force=force) else "restricted_process"
    elif mode == "auto":
        if is_docker_daemon_available(force=force):
            try:
                proc = subprocess.run(
                    ["docker", "image", "inspect", settings.codepilot_docker_image],
                    capture_output=True,
                    timeout=2.5,
                )
                if proc.returncode == 0:
                    resolved = "docker"
            except Exception:
                pass
    _SANDBOX_MODE_CACHE = (now, resolved)
    return resolved


def _sanitized_env(workdir: Path, extra_env: Optional[dict[str, str]] = None) -> dict[str, str]:
    """Strip host secrets, API keys, and sensitive variables before spawning user code."""
    allow_keys = {
        "PATH",
        "SYSTEMROOT",
        "WINDIR",
        "COMSPEC",
        "PATHEXT",
        "OS",
        "NUMBER_OF_PROCESSORS",
        "PROCESSOR_ARCHITECTURE",
        "LANG",
        "LC_ALL",
    }
    env: dict[str, str] = {}
    for k in allow_keys:
        if k in os.environ:
            env[k] = os.environ[k]
    # Point temp and home to the isolated job directory
    env["TEMP"] = str(workdir)
    env["TMP"] = str(workdir)
    env["HOME"] = str(workdir)
    env["USERPROFILE"] = str(workdir)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["GOPROXY"] = "off"
    env["GO111MODULE"] = "off"
    if extra_env:
        env.update(extra_env)
    return env


def _kill_process_tree(pid: int) -> None:
    """Force-terminate process and all spawned children (Windows & POSIX)."""
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(pid)],
                capture_output=True,
                timeout=5.0,
            )
        else:
            import signal
            os.killpg(os.getpgid(pid), signal.SIGKILL)
    except Exception:
        pass


def _truncate_bytes(data: bytes, limit: int) -> tuple[str, bool]:
    truncated = len(data) > limit
    if truncated:
        data = data[:limit]
    text = data.decode("utf-8", errors="replace")
    if truncated:
        text += f"\n... [output truncated at {limit} bytes]"
    return text, truncated


def run_in_sandbox(
    cmd: list[str],
    workdir: Path,
    stdin_data: str = "",
    timeout_sec: float = 5.0,
    max_output_bytes: Optional[int] = None,
    extra_env: Optional[dict[str, str]] = None,
) -> SandboxRunOutput:
    """Execute a command inside the isolated job directory with strict timeout & output caps."""
    limit = max_output_bytes or settings.codepilot_max_output_bytes
    mode = resolve_active_sandbox_mode()
    start = time.perf_counter()

    if mode == "docker":
        docker_cmd = [
            "docker",
            "run",
            "--rm",
            "--network=none",
            "--read-only",
            f"--memory={settings.codepilot_max_memory_mb}m",
            "--cpus=1.0",
            "--pids-limit=64",
            "--security-opt=no-new-privileges",
            "--user=1000:1000",
            "-v",
            f"{str(workdir)}:/workspace:rw",
            "-w",
            "/workspace",
            settings.codepilot_docker_image,
            *cmd,
        ]
        run_cmd = docker_cmd
        env = None
    else:
        run_cmd = cmd
        env = _sanitized_env(workdir, extra_env)

    creationflags = 0
    preexec_fn = None
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        preexec_fn = os.setsid  # type: ignore[attr-defined]

    proc = subprocess.Popen(
        run_cmd,
        cwd=str(workdir),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        creationflags=creationflags,
        preexec_fn=preexec_fn,
    )

    timed_out = False
    try:
        raw_out, raw_err = proc.communicate(
            input=stdin_data.encode("utf-8") if stdin_data else b"",
            timeout=timeout_sec,
        )
        exit_code = proc.returncode if proc.returncode is not None else -1
    except subprocess.TimeoutExpired:
        timed_out = True
        _kill_process_tree(proc.pid)
        try:
            raw_out, raw_err = proc.communicate(timeout=2.0)
        except Exception:
            raw_out, raw_err = b"", b""
        exit_code = -9

    duration_ms = round((time.perf_counter() - start) * 1000.0, 2)
    stdout_str, out_trunc = _truncate_bytes(raw_out or b"", limit)
    stderr_str, err_trunc = _truncate_bytes(raw_err or b"", limit)

    audit_log(
        "sandbox_exec_complete",
        sandbox_mode=mode,
        exit_code=exit_code,
        duration_ms=duration_ms,
        timed_out=timed_out,
        output_truncated=out_trunc or err_trunc,
    )

    return SandboxRunOutput(
        stdout=stdout_str,
        stderr=stderr_str,
        exit_code=exit_code,
        duration_ms=duration_ms,
        timed_out=timed_out,
        output_truncated=out_trunc or err_trunc,
        sandbox_mode=mode,
    )
