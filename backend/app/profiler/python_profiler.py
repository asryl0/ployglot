"""Isolated Python cProfile + tracemalloc profiler subprocess worker."""

from __future__ import annotations

import cProfile
import io
import json
import pstats
import runpy
import sys
import time
import tracemalloc
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 3:
        return 2

    script_path = Path(sys.argv[1]).resolve()
    report_path = Path(sys.argv[2]).resolve()

    script_dir = str(script_path.parent)
    if script_dir not in sys.path:
        sys.path.insert(0, script_dir)

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    orig_out, orig_err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = out_buf, err_buf

    profiler = cProfile.Profile()
    tracemalloc.start()
    start = time.perf_counter()
    exit_code = 0
    error_msg = None

    try:
        profiler.enable()
        runpy.run_path(str(script_path), run_name="__main__")
        profiler.disable()
    except SystemExit as exc:
        profiler.disable()
        exit_code = exc.code if isinstance(exc.code, int) else 0
    except Exception as exc:
        profiler.disable()
        exit_code = 1
        error_msg = f"{type(exc).__name__}: {exc}"
    finally:
        elapsed_ms = round((time.perf_counter() - start) * 1000.0, 3)
        current_bytes, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        sys.stdout, sys.stderr = orig_out, orig_err

    stats = pstats.Stats(profiler)
    functions = []
    target_norm = str(script_path).lower()
    for (fname, lineno, funcname), (cc, nc, tt, ct, _callers) in stats.stats.items():
        if fname.lower() == target_norm or Path(fname).parent == script_path.parent:
            functions.append(
                {
                    "function": funcname,
                    "file": Path(fname).name,
                    "line": lineno,
                    "call_count": nc,
                    "primitive_calls": cc,
                    "total_time_ms": round(tt * 1000.0, 3),
                    "cumulative_time_ms": round(ct * 1000.0, 3),
                }
            )
    functions.sort(key=lambda x: x["cumulative_time_ms"], reverse=True)

    payload = {
        "exit_code": exit_code,
        "duration_ms": elapsed_ms,
        "current_memory_kb": round(current_bytes / 1024.0, 2),
        "peak_memory_kb": round(peak_bytes / 1024.0, 2),
        "functions": functions[:20],
        "stdout": out_buf.getvalue()[:16384],
        "stderr": err_buf.getvalue()[:16384],
        "error": error_msg,
    }
    report_path.write_text(json.dumps(payload), encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
