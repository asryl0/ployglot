"""Comprehensive automated acceptance test suite for CODEPILOT (Tests A through H + SQL + Bash)."""

from __future__ import annotations

import asyncio
import os
import time
import pytest
from fastapi.testclient import TestClient

from app.db.database import init_db
from app.main import app
from app.registry.languages import language_registry


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_acc") / "acceptance.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)
    os.environ["CODEPILOT_ENTITLEMENT_BURST"] = "0"
    init_db()
    language_registry.verify_all(force=True)
    with TestClient(app) as c:
        reg = c.post(
            "/api/auth/register",
            json={"username": "acc_runner", "email": "acc_runner@example.com", "password": "StrongPass99!"},
        )
        assert reg.status_code == 200, reg.text
        c.headers.update({"Authorization": f"Bearer {reg.json()['token']}"})
        yield c
    os.environ.pop("CODEPILOT_DB_PATH", None)
    os.environ.pop("CODEPILOT_ENTITLEMENT_BURST", None)


def _submit_and_wait(client: TestClient, payload: dict, max_wait: float = 20.0) -> dict:
    sub = client.post("/api/execute/submit", json=payload)
    assert sub.status_code == 200, sub.text
    job_id = sub.json()["job_id"]
    deadline = time.time() + max_wait
    while time.time() < deadline:
        res = client.get(f"/api/execute/{job_id}/result")
        assert res.status_code == 200
        data = res.json()
        if data["status"] in ("COMPLETED", "FAILED", "TIMED_OUT", "CANCELLED"):
            return data
        time.sleep(0.08)
    return client.get(f"/api/execute/{job_id}/result").json()


# ---------------------------------------------------------------------------
# TEST A — LANGUAGE ISOLATION & REGISTRY
# ---------------------------------------------------------------------------
def test_a_language_registry_all_12_and_strict_routing(client: TestClient):
    resp = client.get("/api/languages")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_count"] == 12
    ids = {l["id"] for l in data["languages"]}
    assert ids == {
        "c", "cpp", "python", "java", "javascript", "typescript",
        "go", "rust", "php", "ruby", "sql", "bash",
    }

    # Strict mismatch check: submit .py file while language_id is 'c' -> LANGUAGE_MISMATCH
    res = _submit_and_wait(
        client,
        {
            "language_id": "c",
            "source_code": "print('hi')",
            "filename": "wrong.py",
            "source_revision_id": "rev_mismatch_1",
        },
    )
    assert res["status"] == "FAILED"
    assert res["error_category"] == "LANGUAGE_MISMATCH"


# ---------------------------------------------------------------------------
# TEST B — REAL EXECUTION ACROSS AVAILABLE LANGUAGES + HONEST UNAVAILABLE REPORTING
# ---------------------------------------------------------------------------
REAL_PROGRAMS = {
    "python": ("main.py", "x = 21 * 2\nprint(f'PY={x}')\n", "PY=42"),
    "c": ("main.c", '#include <stdio.h>\nint main(void){printf("C=%d\\n", 6*7);return 0;}\n', "C=42"),
    "cpp": ("main.cpp", '#include <iostream>\nint main(){std::cout << "CPP=" << (20+22) << std::endl;return 0;}\n', "CPP=42"),
    "javascript": ("main.js", 'const v = 40 + 2; console.log("JS=" + v);\n', "JS=42"),
    "typescript": ("main.ts", 'const v: number = 40 + 2; console.log(`TS=${v}`);\n', "TS=42"),
    "sql": (
        "query.sql",
        "CREATE TABLE t (id INTEGER PRIMARY KEY, val INTEGER);\n"
        "INSERT INTO t (val) VALUES (42);\n"
        "SELECT val FROM t;\n",
        "42",
    ),
    "bash": ("main.sh", '#!/usr/bin/env bash\nVAL=$((21*2))\necho "SH=$VAL"\n', "SH=42"),
}


@pytest.mark.parametrize("lang_id", list(REAL_PROGRAMS.keys()))
def test_b_real_execution_available_languages(client: TestClient, lang_id: str):
    langs = {l["id"]: l for l in client.get("/api/languages").json()["languages"]}
    spec = langs[lang_id]
    if spec["availability"] != "AVAILABLE":
        pytest.skip(f"{lang_id} unavailable on host: {spec['availability_detail']}")

    filename, code, expected = REAL_PROGRAMS[lang_id]
    res = _submit_and_wait(
        client,
        {
            "language_id": lang_id,
            "source_code": code,
            "filename": filename,
            "source_revision_id": f"rev_real_{lang_id}_1",
        },
    )
    assert res["status"] == "COMPLETED", f"{lang_id} failed: {res}"
    assert res["exit_code"] == 0
    assert expected in res["stdout"]


def test_b_edit_and_reexecute_updates_revision(client: TestClient):
    r1 = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "print('REV_ONE')\n",
            "filename": "main.py",
            "source_revision_id": "rev_1",
        },
    )
    r2 = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "print('REV_TWO')\n",
            "filename": "main.py",
            "source_revision_id": "rev_2",
        },
    )
    assert "REV_ONE" in r1["stdout"]
    assert "REV_TWO" in r2["stdout"]
    assert r1["source_revision_id"] != r2["source_revision_id"]


def test_b_unavailable_runtime_returns_infrastructure_error(client: TestClient):
    langs = {l["id"]: l for l in client.get("/api/languages").json()["languages"]}
    unavail = [lid for lid, s in langs.items() if s["availability"] == "UNAVAILABLE"]
    if not unavail:
        pytest.skip("All 12 languages available")
    lid = unavail[0]
    ext = langs[lid]["extensions"][0]
    res = _submit_and_wait(
        client,
        {
            "language_id": lid,
            "source_code": "// test",
            "filename": f"main{ext}",
            "source_revision_id": f"rev_unavail_{lid}",
        },
    )
    assert res["status"] == "FAILED"
    assert res["error_category"] == "INFRASTRUCTURE_ERROR"


# ---------------------------------------------------------------------------
# TEST C — FILE MANAGEMENT VALIDATION
# ---------------------------------------------------------------------------
def test_c_file_validation_and_security(client: TestClient):
    # Supported extension
    ok = client.post(
        "/api/files/validate",
        json={"filename": "demo.cpp", "content": "int main(){return 0;}"},
    )
    assert ok.status_code == 200
    assert ok.json()["valid"] is True
    assert ok.json()["associated_language_id"] == "cpp"

    # Unsupported extension rejected
    bad_ext = client.post(
        "/api/files/validate",
        json={"filename": "payload.exe", "content": "not allowed"},
    )
    assert bad_ext.json()["valid"] is False
    assert bad_ext.json()["error_category"] == "LANGUAGE_MISMATCH"

    # Path traversal rejected
    trav = client.post(
        "/api/files/validate",
        json={"filename": "../../etc/passwd.py", "content": "print(1)"},
    )
    assert trav.json()["valid"] is False
    assert trav.json()["error_category"] == "VALIDATION_ERROR"


# ---------------------------------------------------------------------------
# TEST D — ERROR HANDLING (SYNTAX, COMPILE, RUNTIME, INFINITE LOOP, OUTPUT OVERFLOW)
# ---------------------------------------------------------------------------
def test_d_syntax_compile_runtime_timeout_overflow(client: TestClient):
    # 1. Python syntax error
    syn = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "def broken(\n  pass\n",
            "filename": "main.py",
            "source_revision_id": "rev_syn",
        },
    )
    assert syn["status"] == "FAILED"
    assert syn["error_category"] == "COMPILATION_ERROR"

    # 2. C compilation error
    c_err = _submit_and_wait(
        client,
        {
            "language_id": "c",
            "source_code": "int main(void) { int x = 1 return x; }\n",
            "filename": "main.c",
            "source_revision_id": "rev_cerr",
        },
    )
    assert c_err["status"] == "FAILED"
    assert c_err["error_category"] == "COMPILATION_ERROR"

    # 3. Python runtime crash
    rt = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "a = 10\nb = 0\nprint(a / b)\n",
            "filename": "main.py",
            "source_revision_id": "rev_rt",
        },
    )
    assert rt["status"] == "FAILED"
    assert rt["error_category"] == "RUNTIME_ERROR"
    assert "ZeroDivisionError" in rt["stderr"]

    # 4. Infinite loop timeout
    inf = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "while True:\n    pass\n",
            "filename": "main.py",
            "source_revision_id": "rev_inf",
            "timeout_sec": 1.0,
        },
    )
    assert inf["status"] == "TIMED_OUT"
    assert inf["error_category"] == "TIMEOUT_ERROR"

    # 5. Output overflow truncation
    ovf = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": "print('A' * 200000)\n",
            "filename": "main.py",
            "source_revision_id": "rev_ovf",
        },
    )
    assert ovf["status"] == "COMPLETED"
    assert ovf["output_truncated"] is True


# ---------------------------------------------------------------------------
# TEST E & F — AI DEBUGGING & VERIFIED AUTO-CORRECTION
# ---------------------------------------------------------------------------
def test_e_and_f_grounded_debugging_and_verified_autocorrection(client: TestClient):
    broken_code = "def greet(name)\n    print('Hello', name)\ngreet('CodePilot')\n"

    # Execute first to gather real evidence
    exec_res = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": broken_code,
            "filename": "main.py",
            "source_revision_id": "rev_bug_1",
        },
    )
    assert exec_res["status"] == "FAILED"

    # Analyze with real evidence
    dbg = client.post(
        "/api/debug/analyze",
        json={
            "language_id": "python",
            "source_code": broken_code,
            "filename": "main.py",
            "source_revision_id": "rev_bug_1",
            "execution_evidence": {
                "job_id": exec_res["job_id"],
                "status": exec_res["status"],
                "compile_stderr": exec_res["compile_stderr"],
                "stderr": exec_res["stderr"],
                "exit_code": exec_res["exit_code"],
                "error_category": exec_res["error_category"],
            },
        },
    )
    assert dbg.status_code == 200
    dbg_data = dbg.json()
    assert len(dbg_data["issues"]) >= 1
    assert dbg_data["issues"][0]["severity"] == "CONFIRMED_ERROR"

    # Propose correction
    cor = client.post(
        "/api/debug/correct",
        json={
            "language_id": "python",
            "source_code": broken_code,
            "filename": "main.py",
            "source_revision_id": "rev_bug_1",
            "execution_evidence": {
                "job_id": exec_res["job_id"],
                "status": exec_res["status"],
                "compile_stderr": exec_res["compile_stderr"],
                "stderr": exec_res["stderr"],
                "exit_code": exec_res["exit_code"],
                "error_category": exec_res["error_category"],
            },
        },
    )
    assert cor.status_code == 200
    cor_data = cor.json()
    assert cor_data["original_source"] == broken_code
    assert cor_data["has_changes"] is True
    assert "def greet(name):" in cor_data["proposed_source"]

    # Verify without tests -> EXECUTED (not falsely VERIFIED!)
    ver_no_tests = client.post(
        "/api/debug/verify",
        json={
            "correction_id": cor_data["correction_id"],
            "language_id": "python",
            "original_source": broken_code,
            "corrected_source": cor_data["proposed_source"],
            "filename": "main.py",
            "proposed_revision_id": cor_data["proposed_revision_id"],
            "test_cases": [],
        },
    ).json()
    assert ver_no_tests["verification_status"] == "EXECUTED"

    # Verify with real test case -> VERIFIED
    ver_with_test = client.post(
        "/api/debug/verify",
        json={
            "correction_id": cor_data["correction_id"],
            "language_id": "python",
            "original_source": broken_code,
            "corrected_source": cor_data["proposed_source"],
            "filename": "main.py",
            "proposed_revision_id": cor_data["proposed_revision_id"],
            "test_cases": [
                {
                    "name": "Greets CodePilot",
                    "stdin": "",
                    "expected_stdout_contains": "Hello CodePilot",
                    "expected_exit_code": 0,
                }
            ],
        },
    ).json()
    assert ver_with_test["verification_status"] == "VERIFIED"
    assert ver_with_test["tests_passed"] == 1


# ---------------------------------------------------------------------------
# TEST G — ISOLATION AND CONCURRENCY
# ---------------------------------------------------------------------------
def test_g_concurrent_execution_isolation(client: TestClient):
    # Submit 5 independent Python jobs simultaneously and confirm zero output/file mixing
    job_ids = []
    for i in range(5):
        sub = client.post(
            "/api/execute/submit",
            json={
                "language_id": "python",
                "source_code": (
                    f"from pathlib import Path\n"
                    f"Path('marker.txt').write_text('JOB_{i}')\n"
                    f"print(Path('marker.txt').read_text())\n"
                ),
                "filename": "main.py",
                "source_revision_id": f"rev_conc_{i}",
            },
        )
        assert sub.status_code == 200
        job_ids.append((i, sub.json()["job_id"]))

    for i, jid in job_ids:
        deadline = time.time() + 15.0
        while time.time() < deadline:
            res = client.get(f"/api/execute/{jid}/result").json()
            if res["status"] in ("COMPLETED", "FAILED", "TIMED_OUT"):
                assert res["status"] == "COMPLETED"
                assert res["stdout"].strip() == f"JOB_{i}"
                break
            time.sleep(0.05)


# ---------------------------------------------------------------------------
# TEST H — FUNNY VISUAL FLOWCHART & REVISION SYNCHRONIZATION
# ---------------------------------------------------------------------------
def test_h_flowchart_runtime_trace_and_stale_invalidation(client: TestClient):
    code_v1 = (
        "def check(n):\n"
        "    if n > 0:\n"
        "        return 'pos'\n"
        "    return 'nonpos'\n"
        "print(check(5))\n"
    )
    exec_v1 = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": code_v1,
            "filename": "main.py",
            "source_revision_id": "rev_fc_v1",
            "enable_trace": True,
        },
    )
    assert exec_v1["status"] == "COMPLETED"
    assert exec_v1["trace_mode"] == "RUNTIME_OBSERVED"
    assert len(exec_v1["executed_lines"]) > 0

    # Matching revision -> RUNTIME_OBSERVED
    fc1 = client.post(
        "/api/flowchart/generate",
        json={
            "language_id": "python",
            "source_code": code_v1,
            "source_file_id": "file_py",
            "source_revision_id": "rev_fc_v1",
            "filename": "main.py",
            "execution_job_id": exec_v1["job_id"],
        },
    ).json()
    assert fc1["representation_mode"] == "RUNTIME_OBSERVED"
    assert fc1["trace_revision_matches"] is True
    assert any(n["state"] == "RUNNING" for n in fc1["nodes"])

    # Fetch persisted flowchart by analysis_id
    fetched = client.get(f"/api/flowchart/{fc1['analysis_id']}")
    assert fetched.status_code == 200
    assert fetched.json()["analysis_id"] == fc1["analysis_id"]

    # Edited code (new revision) with OLD job_id -> stale trace MUST be invalidated!
    fc2 = client.post(
        "/api/flowchart/generate",
        json={
            "language_id": "python",
            "source_code": code_v1 + "print('edited')\n",
            "source_file_id": "file_py",
            "source_revision_id": "rev_fc_v2",
            "filename": "main.py",
            "execution_job_id": exec_v1["job_id"],
        },
    ).json()
    assert fc2["trace_revision_matches"] is False
    assert fc2["representation_mode"] == "STATIC_ANALYSIS"
    assert fc2["stale_trace_warning"] is not None


# ---------------------------------------------------------------------------
# ADDITIONAL SQL & BASH TESTS
# ---------------------------------------------------------------------------
def test_sql_full_crud_join_groupby_and_constraints(client: TestClient):
    sql_script = """
    CREATE TABLE departments (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
    CREATE TABLE employees (
        id INTEGER PRIMARY KEY,
        name TEXT NOT NULL,
        dept_id INTEGER REFERENCES departments(id),
        salary INTEGER CHECK(salary > 0)
    );
    INSERT INTO departments VALUES (1, 'Eng'), (2, 'Ops');
    INSERT INTO employees VALUES (1, 'Alice', 1, 120), (2, 'Bob', 1, 140), (3, 'Eve', 2, 100);
    UPDATE employees SET salary = 150 WHERE name = 'Bob';
    DELETE FROM employees WHERE name = 'Eve';
    SELECT d.name AS dept, COUNT(e.id) AS cnt, SUM(e.salary) AS total
    FROM departments d
    JOIN employees e ON d.id = e.dept_id
    GROUP BY d.name
    ORDER BY total DESC;
    """
    res = _submit_and_wait(
        client,
        {
            "language_id": "sql",
            "source_code": sql_script,
            "filename": "query.sql",
            "source_revision_id": "rev_sql_crud",
        },
    )
    assert res["status"] == "COMPLETED"
    assert res["sql_dialect"] == "SQLite"
    select_res = res["sql_results"][-1]
    assert select_res["columns"] == ["dept", "cnt", "total"]
    assert select_res["rows"] == [["Eng", 2, 270]]

    # Constraint violation test
    bad_sql = _submit_and_wait(
        client,
        {
            "language_id": "sql",
            "source_code": "CREATE TABLE u (id INTEGER PRIMARY KEY);\nINSERT INTO u VALUES (1);\nINSERT INTO u VALUES (1);\n",
            "filename": "query.sql",
            "source_revision_id": "rev_sql_err",
        },
    )
    assert bad_sql["status"] == "FAILED"
    assert "UNIQUE constraint failed" in bad_sql["stderr"]


def test_bash_pipelines_and_restricted_operations(client: TestClient):
    # Pipelines, variables, conditions
    ok_sh = _submit_and_wait(
        client,
        {
            "language_id": "bash",
            "source_code": "#!/usr/bin/env bash\nprintf 'b\\na\\nc\\n' | sort | tr '\\n' ','\n",
            "filename": "main.sh",
            "source_revision_id": "rev_bash_ok",
        },
    )
    assert ok_sh["status"] == "COMPLETED"
    assert ok_sh["stdout"].strip() == "a,b,c,"

    # Restricted dangerous host operation blocked
    blocked_sh = _submit_and_wait(
        client,
        {
            "language_id": "bash",
            "source_code": "cat /etc/passwd\n",
            "filename": "main.sh",
            "source_revision_id": "rev_bash_sec",
        },
    )
    assert blocked_sh["status"] == "FAILED"
    assert blocked_sh["error_category"] == "VALIDATION_ERROR"


def test_effectiveness_upgrades_telemetry_multiline_blocks_and_typo_fix(client: TestClient):
    # 1. Telemetry headers on API responses
    h = client.get("/api/health")
    assert h.status_code == 200
    assert "x-request-id" in h.headers
    assert "x-process-time-ms" in h.headers

    # 2. Multi-line brace block span in JS structural analysis
    js_code = "function add(a, b) {\n  const s = a + b;\n  return s;\n}\nconsole.log(add(2, 3));\n"
    intel = client.post(
        "/api/intelligence/analyze",
        json={
            "language_id": "javascript",
            "source_code": js_code,
            "filename": "main.js",
            "source_revision_id": "rev_js_block",
        },
    ).json()
    fns = intel["structure"]["functions"]
    assert len(fns) == 1
    assert fns[0]["line_start"] == 1
    assert fns[0]["line_end"] == 4

    # 3. Deterministic Python NameError typo auto-correction
    typo_src = "total_score = 42\nprint(total_scors)\n"
    ex = _submit_and_wait(
        client,
        {
            "language_id": "python",
            "source_code": typo_src,
            "filename": "main.py",
            "source_revision_id": "rev_typo_1",
        },
    )
    assert ex["status"] == "FAILED"
    cor = client.post(
        "/api/debug/correct",
        json={
            "language_id": "python",
            "source_code": typo_src,
            "filename": "main.py",
            "source_revision_id": "rev_typo_1",
            "execution_evidence": {
                "job_id": ex["job_id"],
                "status": ex["status"],
                "stderr": ex["stderr"],
                "exit_code": ex["exit_code"],
            },
        },
    ).json()
    assert cor["has_changes"] is True
    assert "print(total_score)" in cor["proposed_source"]

