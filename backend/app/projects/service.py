"""Multi-file project service: secure ZIP/folder ingestion, project analysis, execution, snapshots & diffing."""

from __future__ import annotations

import asyncio
import difflib
import io
import json
import os
import posixpath
import re
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.execution.adapters import ADAPTERS
from app.execution.sandbox import resolve_active_sandbox_mode
from app.logging_config import audit_log
from app.models.common import ErrorCategory, StructuredError
from app.models.execution import ExecutionResultResponse, JobState
from app.models.languages import AvailabilityStatus
from app.registry.languages import language_registry
from app.security.code_guard import inspect_source_for_sandbox_escape

MAX_ARCHIVE_FILES = 150
MAX_UNCOMPRESSED_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_SINGLE_FILE_BYTES = 512 * 1024  # 512 KB
MAX_COMPRESSION_RATIO = 50.0

MANIFEST_FILES = {
    "requirements.txt",
    "pyproject.toml",
    "setup.py",
    "package.json",
    "tsconfig.json",
    "Cargo.toml",
    "go.mod",
    "pom.xml",
    "composer.json",
    "Gemfile",
    "Makefile",
}

ENTRY_CANDIDATES = [
    "main.py",
    "src/main.py",
    "app.py",
    "src/app.py",
    "index.js",
    "src/index.js",
    "main.js",
    "index.ts",
    "src/index.ts",
    "main.ts",
    "main.c",
    "src/main.c",
    "main.cpp",
    "src/main.cpp",
    "Main.java",
    "src/Main.java",
    "main.go",
    "src/main.rs",
    "main.rs",
    "main.php",
    "main.rb",
    "query.sql",
    "main.sh",
]


def normalize_relative_path(raw_path: str) -> str:
    """Validate and normalize a project-relative POSIX path, blocking any traversal."""
    cleaned = raw_path.replace("\\", "/").strip().lstrip("/")
    if not cleaned:
        raise ValueError("Empty file path.")
    if cleaned.startswith("/") or re.match(r"^[A-Za-z]:", cleaned):
        raise ValueError(f"Absolute path forbidden: {raw_path}")
    parts = [p for p in cleaned.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        raise ValueError(f"Path traversal detected: {raw_path}")
    norm = posixpath.join(*parts)
    if norm.startswith("..") or "/../" in norm:
        raise ValueError(f"Unsafe path rejected: {raw_path}")
    return norm


def infer_file_language(rel_path: str) -> str:
    ext = Path(rel_path).suffix.lower()
    lang = language_registry.language_for_extension(ext)
    return lang or "plaintext"


def extract_zip_safely(raw_bytes: bytes) -> tuple[list[dict[str, str]], list[str]]:
    """Securely validate and extract UTF-8 project files from a ZIP archive in memory."""
    if len(raw_bytes) > MAX_UNCOMPRESSED_BYTES:
        raise ValueError(f"Archive exceeds maximum allowed size ({MAX_UNCOMPRESSED_BYTES} bytes).")

    files: list[dict[str, str]] = []
    warnings: list[str] = []
    total_uncompressed = 0
    actual_total = 0

    try:
        zf = zipfile.ZipFile(io.BytesIO(raw_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("Uploaded file is not a valid ZIP archive.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ARCHIVE_FILES * 2:
            raise ValueError(f"Archive contains too many entries (limit {MAX_ARCHIVE_FILES} files).")

        # Strip common single top-level root folder (e.g. MyProject/src/main.py -> src/main.py)
        non_dir_names = [
            i.filename.replace("\\", "/")
            for i in infos
            if not i.is_dir() and not i.filename.startswith("__MACOSX/")
        ]
        top_prefixes = {n.split("/")[0] for n in non_dir_names if "/" in n}
        strip_prefix = f"{next(iter(top_prefixes))}/" if len(top_prefixes) == 1 and all("/" in n for n in non_dir_names) else ""

        for info in infos:
            if info.is_dir():
                continue
            raw_name = info.filename.replace("\\", "/")
            if raw_name.startswith("__MACOSX/") or raw_name.endswith(".DS_Store"):
                continue

            # Reject symlinks (UNIX mode 0120000)
            unix_mode = info.external_attr >> 16
            if (unix_mode & 0o170000) == 0o120000:
                warnings.append(f"Skipped symlink entry: {raw_name}")
                continue

            # Zip-bomb checks
            if info.file_size > MAX_SINGLE_FILE_BYTES:
                warnings.append(f"Skipped oversized file ({info.file_size} bytes): {raw_name}")
                continue
            if info.compress_size > 0 and (info.file_size / info.compress_size) > MAX_COMPRESSION_RATIO:
                raise ValueError(f"Rejected suspicious compression ratio (potential zip bomb) in '{raw_name}'.")

            total_uncompressed += info.file_size
            if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Archive expanded size exceeds maximum limit (10 MB).")

            rel = raw_name[len(strip_prefix):] if (strip_prefix and raw_name.startswith(strip_prefix)) else raw_name
            norm_path = normalize_relative_path(rel)

            # Bounded read prevents spoofed ZIP headers from triggering memory exhaustion (zip bombs)
            try:
                with zf.open(info) as zstream:
                    data = zstream.read(MAX_SINGLE_FILE_BYTES + 1)
            except zipfile.BadZipFile as exc:
                raise ValueError(f"Corrupted or tampered ZIP entry '{raw_name}': {exc}") from exc
            if len(data) > MAX_SINGLE_FILE_BYTES:
                warnings.append(f"Skipped oversized file (>{MAX_SINGLE_FILE_BYTES} bytes): {raw_name}")
                continue
            actual_total += len(data)
            if actual_total > MAX_UNCOMPRESSED_BYTES:
                raise ValueError("Archive expanded size exceeds maximum limit (10 MB).")

            if b"\x00" in data:
                warnings.append(f"Skipped binary file: {norm_path}")
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                warnings.append(f"Skipped non-UTF-8 file: {norm_path}")
                continue

            files.append(
                {
                    "path": norm_path,
                    "language_id": infer_file_language(norm_path),
                    "content": text,
                }
            )
            if len(files) >= MAX_ARCHIVE_FILES:
                warnings.append(f"Reached max file limit ({MAX_ARCHIVE_FILES}); remaining entries skipped.")
                break

    return files, warnings


def analyze_project_structure(files: list[dict[str, str]]) -> dict[str, Any]:
    """Analyze multi-file project type, languages, entry points, manifests, tests, and dependencies."""
    paths = [f["path"] for f in files]
    path_set = set(paths)
    lang_counts: dict[str, int] = {}
    config_files: list[str] = []
    test_files: list[str] = []
    source_files: list[str] = []
    declared_dependencies: list[dict[str, str]] = []

    for f in files:
        p = f["path"]
        base = posixpath.basename(p)
        lid = f.get("language_id") or infer_file_language(p)
        if lid != "plaintext":
            lang_counts[lid] = lang_counts.get(lid, 0) + 1
            source_files.append(p)
        if base in MANIFEST_FILES or base.endswith((".json", ".toml", ".yaml", ".yml", ".ini", ".cfg")):
            config_files.append(p)
        if "test" in p.lower() and lid != "plaintext":
            test_files.append(p)

        # Parse declared dependencies (never claim they are installed!)
        if base == "requirements.txt":
            for line in f["content"].splitlines():
                s = line.strip()
                if s and not s.startswith("#"):
                    declared_dependencies.append({"manifest": p, "package": s, "status": "DECLARED_NOT_VERIFIED_INSTALLED"})
        elif base == "package.json":
            try:
                pkg = json.loads(f["content"])
                for sec in ("dependencies", "devDependencies"):
                    for dep_name, dep_ver in (pkg.get(sec) or {}).items():
                        declared_dependencies.append(
                            {"manifest": p, "package": f"{dep_name}@{dep_ver}", "status": "DECLARED_NOT_VERIFIED_INSTALLED"}
                        )
            except Exception:
                pass

    primary_language = max(lang_counts.items(), key=lambda kv: kv[1])[0] if lang_counts else "python"

    # Candidate entry points
    entry_points: list[str] = []
    for cand in ENTRY_CANDIDATES:
        if cand in path_set:
            entry_points.append(cand)
    if not entry_points:
        # Look for __main__ guard or int main or public static void main
        for f in files:
            c = f["content"]
            if (
                '__name__ == "__main__"' in c
                or "__name__ == '__main__'" in c
                or "int main(" in c
                or "public static void main" in c
                or "func main()" in c
                or "fn main()" in c
            ):
                entry_points.append(f["path"])
    if not entry_points and source_files:
        entry_points.append(source_files[0])

    # Determine project type label
    if "package.json" in path_set:
        project_type = "Node.js / TypeScript Project"
    elif "requirements.txt" in path_set or "pyproject.toml" in path_set:
        project_type = "Python Multi-File Project"
    elif any(p.endswith((".c", ".cpp", ".h", ".hpp")) for p in paths):
        project_type = "C / C++ Project"
    else:
        project_type = f"{primary_language.upper()} Multi-File Project"

    return {
        "project_type": project_type,
        "primary_language": primary_language,
        "languages": lang_counts,
        "total_files": len(files),
        "source_files": source_files,
        "config_files": config_files,
        "test_files": test_files,
        "entry_points": entry_points,
        "recommended_entry_point": entry_points[0] if entry_points else "",
        "declared_dependencies": declared_dependencies,
        "dependency_note": (
            "Dependencies listed from manifests are declared requirements only and are NOT assumed installed in the sandbox."
            if declared_dependencies
            else "No external dependency manifests detected."
        ),
    }


async def execute_project_files(
    files: list[dict[str, str]],
    entry_point: str,
    language_id: Optional[str] = None,
    stdin_data: str = "",
    timeout_sec: float = 5.0,
) -> ExecutionResultResponse:
    """Execute a multi-file project preserving full folder hierarchy inside an isolated temp directory."""
    language_registry.verify_all()
    job_id = f"pjob_{uuid.uuid4().hex[:12]}"
    now = datetime.now(timezone.utc)

    norm_entry = normalize_relative_path(entry_point)
    file_map = {normalize_relative_path(f["path"]): f for f in files}
    if norm_entry not in file_map:
        return ExecutionResultResponse(
            job_id=job_id,
            source_revision_id="project",
            language_id=language_id or "python",
            filename=norm_entry,
            status=JobState.FAILED,
            compilation_status="SKIPPED",
            runtime_status="SKIPPED",
            error_category=ErrorCategory.VALIDATION_ERROR,
            error=StructuredError(
                category=ErrorCategory.VALIDATION_ERROR,
                message=f"Entry-point file '{norm_entry}' was not found in project.",
                job_id=job_id,
                recovery_guidance="Select an existing entry-point file from the project explorer.",
            ),
            submitted_at=now,
            completed_at=now,
        )

    entry_file = file_map[norm_entry]
    lang = (language_id or entry_file.get("language_id") or infer_file_language(norm_entry)).lower()

    # Pre-flight sandbox escape inspection across ALL project files before materializing or executing
    sandbox_mode = resolve_active_sandbox_mode()
    for rel_path, fdata in file_map.items():
        file_lang = (fdata.get("language_id") or infer_file_language(rel_path) or lang).lower()
        violation = inspect_source_for_sandbox_escape(file_lang, fdata.get("content", ""), sandbox_mode)
        if not violation and file_lang != lang:
            violation = inspect_source_for_sandbox_escape(lang, fdata.get("content", ""), sandbox_mode)
        if violation:
            return ExecutionResultResponse(
                job_id=job_id,
                source_revision_id=entry_file.get("revision_id", "project"),
                language_id=lang,
                filename=norm_entry,
                status=JobState.FAILED,
                compilation_status="SKIPPED",
                runtime_status="SKIPPED",
                stderr=f"Blocked by sandbox security policy in '{rel_path}': {violation}",
                error_category=ErrorCategory.VALIDATION_ERROR,
                error=StructuredError(
                    category=ErrorCategory.VALIDATION_ERROR,
                    message=f"Execution blocked by sandbox security policy in '{rel_path}': {violation}",
                    job_id=job_id,
                    recovery_guidance="Remove restricted OS, network, or host-filesystem operations and re-run.",
                ),
                submitted_at=now,
                completed_at=now,
            )

    spec = language_registry.get(lang)
    adapter = ADAPTERS.get(lang)

    if not spec or not adapter or spec.availability != AvailabilityStatus.AVAILABLE:
        return ExecutionResultResponse(
            job_id=job_id,
            source_revision_id=entry_file.get("revision_id", "project"),
            language_id=lang,
            filename=norm_entry,
            status=JobState.FAILED,
            compilation_status="SKIPPED",
            runtime_status="SKIPPED",
            error_category=ErrorCategory.INFRASTRUCTURE_ERROR,
            error=StructuredError(
                category=ErrorCategory.INFRASTRUCTURE_ERROR,
                message=f"Runtime for '{lang}' is unavailable on this host.",
                job_id=job_id,
                recovery_guidance="Install the runtime or use the CODEPILOT Docker sandbox.",
            ),
            submitted_at=now,
            completed_at=now,
        )

    workdir = Path(tempfile.mkdtemp(prefix=f"codepilot_proj_{job_id}_"))
    try:
        # Materialize the complete project hierarchy inside workdir
        for rel_path, fdata in file_map.items():
            dest = (workdir / rel_path).resolve()
            if not str(dest).startswith(str(workdir.resolve())):
                raise ValueError(f"Unsafe materialization path: {rel_path}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(fdata["content"], encoding="utf-8")

        entry_path = (workdir / norm_entry).resolve()
        entry_dir = entry_path.parent
        entry_filename = entry_path.name

        # For Python multi-file projects, ensure project root is on sys.path by running with PYTHONPATH
        state_holder = [JobState.RUNNING]

        def on_state(s: JobState) -> None:
            state_holder[0] = s

        # Execute from entry file's directory (and include workdir in PYTHONPATH via sitecustomize if nested)
        if lang == "python" and entry_dir != workdir:
            site_custom = entry_dir / "sitecustomize.py"
            if not site_custom.exists():
                site_custom.write_text(
                    f"import sys\nsys.path.insert(0, {str(workdir)!r})\n",
                    encoding="utf-8",
                )

        adapter_res = await asyncio.to_thread(
            adapter.execute,
            entry_file["content"],
            entry_filename,
            entry_dir,
            stdin_data,
            timeout_sec,
            spec.compile_timeout_sec,
            True,
            on_state,
        )

        return ExecutionResultResponse(
            job_id=job_id,
            source_revision_id=entry_file.get("revision_id", "project"),
            language_id=lang,
            filename=norm_entry,
            status=adapter_res.status,
            compilation_status=adapter_res.compilation_status,
            runtime_status=adapter_res.runtime_status,
            compile_stdout=adapter_res.compile_stdout,
            compile_stderr=adapter_res.compile_stderr,
            stdout=adapter_res.stdout,
            stderr=adapter_res.stderr,
            exit_code=adapter_res.exit_code,
            duration_ms=adapter_res.duration_ms,
            compile_duration_ms=adapter_res.compile_duration_ms,
            output_truncated=adapter_res.output_truncated,
            sandbox_mode=adapter_res.sandbox_mode,
            error_category=adapter_res.error_category,
            error=adapter_res.error,
            sql_results=adapter_res.sql_results,
            sql_dialect=adapter_res.sql_dialect,
            trace_mode=adapter_res.trace_mode,
            trace_events=adapter_res.trace_events,
            executed_lines=adapter_res.executed_lines,
            error_lines=adapter_res.error_lines,
            stopped_lines=adapter_res.stopped_lines,
            submitted_at=now,
            completed_at=datetime.now(timezone.utc),
        )
    finally:
        shutil.rmtree(workdir, ignore_errors=True)
        audit_log("project_execution_complete", job_id=job_id, entry_point=norm_entry, language_id=lang)


def compute_snapshot_diff(
    from_files: dict[str, dict[str, Any]],
    to_files: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    """Compute multi-file added/removed/modified diffs between two project snapshots."""
    all_paths = sorted(set(from_files.keys()) | set(to_files.keys()))
    diffs: list[dict[str, Any]] = []
    for p in all_paths:
        old_c = from_files.get(p, {}).get("content")
        new_c = to_files.get(p, {}).get("content")
        if old_c == new_c:
            continue
        if old_c is None:
            status = "added"
        elif new_c is None:
            status = "removed"
        else:
            status = "modified"

        old_lines = (old_c or "").splitlines()
        new_lines = (new_c or "").splitlines()
        unified = "\n".join(
            difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{p}", tofile=f"b/{p}", lineterm="")
        )
        added = sum(1 for l in unified.splitlines() if l.startswith("+") and not l.startswith("+++"))
        removed = sum(1 for l in unified.splitlines() if l.startswith("-") and not l.startswith("---"))
        diffs.append(
            {
                "path": p,
                "status": status,
                "added_lines": added,
                "removed_lines": removed,
                "unified_diff": unified,
            }
        )
    return diffs
