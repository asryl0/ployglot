"""Backend-authoritative 12-language registry with real runtime verification."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Optional

from app.config import settings
from app.logging_config import audit_log
from app.models.languages import AvailabilityStatus, LanguageSpec


def resolve_python_executable() -> str:
    return sys.executable


def resolve_bash_executable() -> Optional[str]:
    candidates = [
        r"C:\Program Files\Git\usr\bin\bash.exe",
        r"C:\Program Files\Git\bin\bash.exe",
        shutil.which("bash"),
    ]
    for cand in candidates:
        if cand and os.path.isfile(cand):
            # Avoid WSL shim C:\Windows\System32\bash.exe unless no Git Bash exists
            if "system32" in cand.lower():
                continue
            return cand
    return shutil.which("bash")


def resolve_tsc_command() -> Optional[list[str]]:
    """Return command prefix to invoke tsc safely even when workspace path contains '&'."""
    node = shutil.which("node")
    root = settings.workspace_root
    js_candidates = [
        root / "frontend" / "node_modules" / "typescript" / "bin" / "tsc",
        root / "backend" / "node_modules" / "typescript" / "bin" / "tsc",
        root / "node_modules" / "typescript" / "bin" / "tsc",
    ]
    if node:
        for cand in js_candidates:
            if cand.is_file():
                return [node, str(cand)]
    tsc = shutil.which("tsc")
    return [tsc] if tsc else None


def resolve_tsc_executable() -> Optional[str]:
    cmd = resolve_tsc_command()
    return cmd[-1] if cmd else None


def _run_probe(cmd: list[str], cwd: Optional[str] = None, timeout: float = 20.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        out = (proc.stdout or proc.stderr or "").strip()
        return proc.returncode == 0, out
    except Exception as exc:
        return False, str(exc)


def _smoke_verify_language(lang_id: str) -> tuple[AvailabilityStatus, Optional[str], str]:
    """Actually compile/run a minimal program to verify real toolchain availability."""
    with tempfile.TemporaryDirectory(prefix=f"cp_probe_{lang_id}_", ignore_cleanup_errors=True) as tmp:
        tmp_path = Path(tmp)

        if lang_id == "c":
            gcc = shutil.which("gcc")
            if not gcc:
                return AvailabilityStatus.UNAVAILABLE, None, "gcc not found on PATH"
            ok_v, v_out = _run_probe([gcc, "--version"])
            src = tmp_path / "main.c"
            exe = tmp_path / ("app.exe" if os.name == "nt" else "app")
            src.write_text('#include <stdio.h>\nint main(void){printf("OK");return 0;}\n', encoding="utf-8")
            ok_c, c_out = _run_probe([gcc, "-O0", str(src), "-o", str(exe)], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"gcc smoke compile failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([str(exe)], cwd=tmp)
            if not ok_r or "OK" not in r_out:
                return AvailabilityStatus.UNAVAILABLE, None, f"gcc smoke run failed: {r_out[:160]}"
            return AvailabilityStatus.AVAILABLE, (v_out.splitlines()[0] if ok_v and v_out else "gcc"), "Verified via real compile+run"

        if lang_id == "cpp":
            gpp = shutil.which("g++")
            if not gpp:
                return AvailabilityStatus.UNAVAILABLE, None, "g++ not found on PATH"
            ok_v, v_out = _run_probe([gpp, "--version"])
            src = tmp_path / "main.cpp"
            exe = tmp_path / ("app.exe" if os.name == "nt" else "app")
            src.write_text('#include <iostream>\nint main(){std::cout << "OK";return 0;}\n', encoding="utf-8")
            ok_c, c_out = _run_probe([gpp, "-O0", str(src), "-o", str(exe)], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"g++ smoke compile failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([str(exe)], cwd=tmp)
            if not ok_r or "OK" not in r_out:
                return AvailabilityStatus.UNAVAILABLE, None, f"g++ smoke run failed: {r_out[:160]}"
            return AvailabilityStatus.AVAILABLE, (v_out.splitlines()[0] if ok_v and v_out else "g++"), "Verified via real compile+run"

        if lang_id == "python":
            py = resolve_python_executable()
            ok_v, v_out = _run_probe([py, "--version"])
            ok_r, r_out = _run_probe([py, "-B", "-c", "print('OK')"])
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.strip(), "Verified via real python3 execution"
            return AvailabilityStatus.UNAVAILABLE, None, f"python3 probe failed: {r_out[:160]}"

        if lang_id == "java":
            javac = shutil.which("javac")
            java = shutil.which("java")
            if not javac or not java:
                return AvailabilityStatus.UNAVAILABLE, None, "JDK (javac/java) not found on PATH"
            ok_v, v_out = _run_probe([javac, "-version"])
            src = tmp_path / "Main.java"
            src.write_text('public class Main{public static void main(String[] a){System.out.print("OK");}}\n', encoding="utf-8")
            ok_c, c_out = _run_probe([javac, str(src)], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"javac smoke compile failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([java, "-cp", tmp, "Main"], cwd=tmp)
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.splitlines()[0] if v_out else "JDK", "Verified via real javac+java"
            return AvailabilityStatus.UNAVAILABLE, None, f"java smoke run failed: {r_out[:160]}"

        if lang_id == "javascript":
            node = shutil.which("node")
            if not node:
                return AvailabilityStatus.UNAVAILABLE, None, "node not found on PATH"
            ok_v, v_out = _run_probe([node, "--version"])
            ok_r, r_out = _run_probe([node, "-e", "process.stdout.write('OK')"])
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, f"Node.js {v_out.strip()}", "Verified via real Node.js execution"
            return AvailabilityStatus.UNAVAILABLE, None, f"node probe failed: {r_out[:160]}"

        if lang_id == "typescript":
            node = shutil.which("node")
            tsc_cmd = resolve_tsc_command()
            if not node:
                return AvailabilityStatus.UNAVAILABLE, None, "node not found on PATH"
            if not tsc_cmd:
                return AvailabilityStatus.UNAVAILABLE, None, "TypeScript compiler (tsc) not found"
            ok_v, v_out = _run_probe([*tsc_cmd, "--version"])
            src = tmp_path / "main.ts"
            src.write_text('const msg: string = "OK"; console.log(msg);\n', encoding="utf-8")
            ok_c, c_out = _run_probe([*tsc_cmd, str(src), "--target", "ES2020", "--module", "commonjs", "--outDir", tmp], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"tsc smoke compile failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([node, str(tmp_path / "main.js")], cwd=tmp)
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.strip(), "Verified via real tsc+node execution"
            return AvailabilityStatus.UNAVAILABLE, None, f"ts smoke run failed: {r_out[:160]}"

        if lang_id == "go":
            go_bin = shutil.which("go")
            if not go_bin:
                return AvailabilityStatus.UNAVAILABLE, None, "go toolchain not found on PATH"
            ok_v, v_out = _run_probe([go_bin, "version"])
            src = tmp_path / "main.go"
            exe = tmp_path / ("app.exe" if os.name == "nt" else "app")
            src.write_text('package main\nimport "fmt"\nfunc main(){fmt.Print("OK")}\n', encoding="utf-8")
            ok_c, c_out = _run_probe([go_bin, "build", "-o", str(exe), str(src)], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"go build probe failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([str(exe)], cwd=tmp)
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.strip(), "Verified via real go build+run"
            return AvailabilityStatus.UNAVAILABLE, None, f"go run probe failed: {r_out[:160]}"

        if lang_id == "rust":
            rustc = shutil.which("rustc")
            if not rustc:
                return AvailabilityStatus.UNAVAILABLE, None, "rustc not found on PATH"
            ok_v, v_out = _run_probe([rustc, "--version"])
            if not ok_v:
                return AvailabilityStatus.UNAVAILABLE, None, f"rustc toolchain unusable: {v_out[:160]}"
            src = tmp_path / "main.rs"
            exe = tmp_path / ("app.exe" if os.name == "nt" else "app")
            src.write_text('fn main(){print!("OK");}\n', encoding="utf-8")
            ok_c, c_out = _run_probe([rustc, str(src), "-o", str(exe)], cwd=tmp)
            if not ok_c:
                return AvailabilityStatus.UNAVAILABLE, None, f"rustc smoke compile failed: {c_out[:160]}"
            ok_r, r_out = _run_probe([str(exe)], cwd=tmp)
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.strip(), "Verified via real rustc+run"
            return AvailabilityStatus.UNAVAILABLE, None, f"rust smoke run failed: {r_out[:160]}"

        if lang_id == "php":
            php = shutil.which("php")
            if not php:
                return AvailabilityStatus.UNAVAILABLE, None, "php CLI not found on PATH"
            ok_v, v_out = _run_probe([php, "-v"])
            ok_r, r_out = _run_probe([php, "-r", "echo 'OK';"])
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.splitlines()[0] if v_out else "PHP", "Verified via real php CLI"
            return AvailabilityStatus.UNAVAILABLE, None, f"php probe failed: {r_out[:160]}"

        if lang_id == "ruby":
            ruby = shutil.which("ruby")
            if not ruby:
                return AvailabilityStatus.UNAVAILABLE, None, "ruby interpreter not found on PATH"
            ok_v, v_out = _run_probe([ruby, "--version"])
            ok_r, r_out = _run_probe([ruby, "-e", "print 'OK'"])
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.strip(), "Verified via real ruby interpreter"
            return AvailabilityStatus.UNAVAILABLE, None, f"ruby probe failed: {r_out[:160]}"

        if lang_id == "sql":
            py = resolve_python_executable()
            ok_r, r_out = _run_probe([py, "-c", "import sqlite3; c=sqlite3.connect(':memory:'); print(sqlite3.sqlite_version, c.execute('SELECT 1').fetchone()[0])"])
            if ok_r and " 1" in r_out:
                ver = r_out.split()[0]
                return AvailabilityStatus.AVAILABLE, f"SQLite {ver}", "Verified via isolated SQLite subprocess engine"
            return AvailabilityStatus.UNAVAILABLE, None, f"SQLite probe failed: {r_out[:160]}"

        if lang_id == "bash":
            bash = resolve_bash_executable()
            if not bash:
                return AvailabilityStatus.UNAVAILABLE, None, "bash shell not found"
            ok_v, v_out = _run_probe([bash, "--version"])
            ok_r, r_out = _run_probe([bash, "-c", "printf 'OK'"])
            if ok_r and "OK" in r_out:
                return AvailabilityStatus.AVAILABLE, v_out.splitlines()[0] if v_out else "GNU Bash", "Verified via restricted bash execution"
            return AvailabilityStatus.UNAVAILABLE, None, f"bash probe failed: {r_out[:160]}"

    return AvailabilityStatus.UNAVAILABLE, None, "Unknown language"


def _build_base_specs() -> dict[str, LanguageSpec]:
    specs = [
        LanguageSpec(
            id="c",
            display_name="C",
            extensions=[".c"],
            default_filename="main.c",
            monaco_language="c",
            runtime_name="GCC",
            compilation_strategy="gcc -O0 -Wall -Wextra -g main.c -o app",
            execution_strategy="./app",
            error_classification="gcc_compiler_and_native_runtime",
            analysis_adapter="c_structural_parser",
        ),
        LanguageSpec(
            id="cpp",
            display_name="C++",
            extensions=[".cpp", ".cc", ".cxx"],
            default_filename="main.cpp",
            monaco_language="cpp",
            runtime_name="G++",
            compilation_strategy="g++ -O0 -Wall -Wextra -g main.cpp -o app",
            execution_strategy="./app",
            error_classification="gpp_compiler_and_native_runtime",
            analysis_adapter="cpp_structural_parser",
        ),
        LanguageSpec(
            id="python",
            display_name="Python",
            extensions=[".py"],
            default_filename="main.py",
            monaco_language="python",
            runtime_name="Python 3",
            compilation_strategy="bytecode_syntax_check",
            execution_strategy="python3 -B main.py",
            error_classification="python_syntax_and_traceback",
            analysis_adapter="python_ast_parser",
            supports_line_trace=True,
        ),
        LanguageSpec(
            id="java",
            display_name="Java",
            extensions=[".java"],
            default_filename="Main.java",
            monaco_language="java",
            runtime_name="JDK",
            compilation_strategy="javac <PublicClass>.java",
            execution_strategy="java <PublicClass>",
            error_classification="javac_and_jvm_runtime",
            analysis_adapter="java_structural_parser",
        ),
        LanguageSpec(
            id="javascript",
            display_name="JavaScript",
            extensions=[".js"],
            default_filename="main.js",
            monaco_language="javascript",
            runtime_name="Node.js",
            compilation_strategy="interpreted_v8",
            execution_strategy="node main.js",
            error_classification="v8_syntax_and_runtime",
            analysis_adapter="js_structural_parser",
        ),
        LanguageSpec(
            id="typescript",
            display_name="TypeScript",
            extensions=[".ts"],
            default_filename="main.ts",
            monaco_language="typescript",
            runtime_name="TypeScript compiler + Node.js",
            compilation_strategy="tsc main.ts --target ES2020 --module commonjs",
            execution_strategy="node main.js",
            error_classification="tsc_diagnostics_and_v8_runtime",
            analysis_adapter="ts_structural_parser",
        ),
        LanguageSpec(
            id="go",
            display_name="Go",
            extensions=[".go"],
            default_filename="main.go",
            monaco_language="go",
            runtime_name="Go toolchain",
            compilation_strategy="go build -o app main.go (GOPROXY=off)",
            execution_strategy="./app",
            error_classification="go_compiler_and_runtime",
            analysis_adapter="go_structural_parser",
        ),
        LanguageSpec(
            id="rust",
            display_name="Rust",
            extensions=[".rs"],
            default_filename="main.rs",
            monaco_language="rust",
            runtime_name="rustc",
            compilation_strategy="rustc main.rs -o app",
            execution_strategy="./app",
            error_classification="rustc_diagnostics_and_panic",
            analysis_adapter="rust_structural_parser",
        ),
        LanguageSpec(
            id="php",
            display_name="PHP",
            extensions=[".php"],
            default_filename="main.php",
            monaco_language="php",
            runtime_name="PHP CLI",
            compilation_strategy="interpreted_php",
            execution_strategy="php main.php",
            error_classification="php_parse_and_runtime",
            analysis_adapter="php_structural_parser",
        ),
        LanguageSpec(
            id="ruby",
            display_name="Ruby",
            extensions=[".rb"],
            default_filename="main.rb",
            monaco_language="ruby",
            runtime_name="Ruby interpreter",
            compilation_strategy="interpreted_ruby",
            execution_strategy="ruby main.rb",
            error_classification="ruby_syntax_and_runtime",
            analysis_adapter="ruby_structural_parser",
        ),
        LanguageSpec(
            id="sql",
            display_name="SQL",
            extensions=[".sql"],
            default_filename="query.sql",
            monaco_language="sql",
            runtime_name="SQLite",
            compilation_strategy="sqlite_statement_parser",
            execution_strategy="isolated temporary SQLite database per job",
            input_handling="sql_script",
            error_classification="sqlite_error_reporting",
            analysis_adapter="sql_structural_parser",
            dialect="SQLite",
        ),
        LanguageSpec(
            id="bash",
            display_name="Bash",
            extensions=[".sh"],
            default_filename="main.sh",
            monaco_language="shell",
            runtime_name="Bash shell",
            compilation_strategy="bash -n syntax_check",
            execution_strategy="restricted bash main.sh",
            error_classification="bash_syntax_and_exit_status",
            analysis_adapter="bash_structural_parser",
        ),
    ]
    return {s.id: s for s in specs}


class LanguageRegistry:
    """Authoritative backend language registry."""

    def __init__(self) -> None:
        self._specs: dict[str, LanguageSpec] = _build_base_specs()
        self._extension_map: dict[str, str] = {}
        for spec in self._specs.values():
            for ext in spec.extensions:
                self._extension_map[ext.lower()] = spec.id
        self._verified = False

    def verify_all(self, force: bool = False) -> None:
        if self._verified and not force:
            return
        for lang_id, spec in self._specs.items():
            status, version, detail = _smoke_verify_language(lang_id)
            spec.availability = status
            spec.version = version
            spec.availability_detail = detail
            spec.timeout_sec = settings.codepilot_default_timeout_sec
            spec.compile_timeout_sec = settings.codepilot_compile_timeout_sec
            spec.memory_limit_mb = settings.codepilot_max_memory_mb
            spec.output_limit_bytes = settings.codepilot_max_output_bytes
        self._verified = True
        audit_log(
            "language_registry_verified",
            available=[s.id for s in self._specs.values() if s.availability == AvailabilityStatus.AVAILABLE],
            unavailable=[s.id for s in self._specs.values() if s.availability == AvailabilityStatus.UNAVAILABLE],
        )

    def get(self, language_id: str) -> Optional[LanguageSpec]:
        return self._specs.get(language_id.lower())

    def all_specs(self) -> list[LanguageSpec]:
        if not self._verified:
            self.verify_all()
        return list(self._specs.values())

    def language_for_extension(self, ext: str) -> Optional[str]:
        return self._extension_map.get(ext.lower())

    def supported_extensions(self) -> list[str]:
        return sorted(self._extension_map.keys())


language_registry = LanguageRegistry()
