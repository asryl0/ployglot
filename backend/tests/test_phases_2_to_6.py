"""Comprehensive verification gate tests for Phases 2, 3, 4, 5, and 6."""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_p26") / "test_phases.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)
    os.environ["CODEPILOT_RATE_LIMIT_PER_MIN"] = "200"

    from app.db.database import init_db
    from app.main import app
    from app.registry.languages import language_registry

    init_db()
    language_registry.verify_all()
    with TestClient(app) as c:
        yield c
    os.environ.pop("CODEPILOT_DB_PATH", None)
    os.environ.pop("CODEPILOT_RATE_LIMIT_PER_MIN", None)


# ---------------------------------------------------------------------------
# PHASE 2 VERIFICATION GATE: 2+ LANGUAGES (Python + JS/C), PASS / FAIL / COMPILE FAIL,
# HARD MATH INVARIANT, SECRET SCRUBBING, PERSISTENCE & MARKDOWN EXPORT
# ---------------------------------------------------------------------------
def test_phase2_evidence_reports_python_and_js_and_c_compile_fail(client: TestClient):
    reg = client.post(
        "/api/auth/register",
        json={"username": "p2_owner", "email": "p2_owner@example.com", "password": "StrongPass99!"},
    ).json()
    hdrs = {"Authorization": f"Bearer {reg['token']}"}

    # 1. Passing Python test suite
    r_pass = client.post(
        "/api/debug/reports/generate",
        headers=hdrs,
        json={
            "language_id": "python",
            "source_code": "val = input().strip()\nprint(f'OUT={int(val) * 2}')\n",
            "filename": "main.py",
            "source_revision_id": "p2_py_pass",
            "test_cases": [
                {"name": "double_5", "stdin": "5\n", "expected_stdout_contains": "OUT=10", "expected_exit_code": 0},
                {"name": "double_21", "stdin": "21\n", "expected_stdout_contains": "OUT=42", "expected_exit_code": 0},
            ],
        },
    ).json()
    ts = r_pass["test_summary"]
    assert ts["total_executed"] == ts["passed"] + ts["failed"] + ts["skipped"] == 2
    assert ts["passed"] == 2 and ts["failed"] == 0 and ts["not_executed"] == 0
    assert ts["overall_status"] == "PASSED"

    # Persisted retrieval & Markdown export
    fetched = client.get(f"/api/debug/reports/{r_pass['session_id']}", headers=hdrs)
    assert fetched.status_code == 200
    md = client.get(f"/api/debug/reports/{r_pass['session_id']}/markdown", headers=hdrs)
    assert md.status_code == 200 and "Evidence-Based Debugging Report" in md.text

    # 2. Failing JavaScript code test + secret scrubbing check
    r_fail = client.post(
        "/api/debug/reports/generate",
        headers=hdrs,
        json={
            "language_id": "javascript",
            "source_code": "const api_key = 'sk-1234567890abcdefghijklmno';\nconsole.log('WRONG');\n",
            "filename": "main.js",
            "source_revision_id": "p2_js_fail",
            "test_cases": [
                {"name": "expect_right", "stdin": "", "expected_stdout_contains": "RIGHT", "expected_exit_code": 0},
            ],
        },
    ).json()
    ts_f = r_fail["test_summary"]
    assert ts_f["total_executed"] == ts_f["passed"] + ts_f["failed"] + ts_f["skipped"] == 1
    assert ts_f["failed"] == 1 and ts_f["overall_status"] == "FAILED"
    assert r_fail["bug_report"]["breakdown"]["logical"] >= 1
    assert "sk-1234567890abcdefghijklmno" not in r_fail["evidence"]["original_snapshot"]
    assert "[REDACTED" in r_fail["evidence"]["original_snapshot"]

    # 3. C compilation failure -> EXECUTION_FAILED, 0 executed, N not_executed
    r_comp = client.post(
        "/api/debug/reports/generate",
        headers=hdrs,
        json={
            "language_id": "c",
            "source_code": "int main(void) { int x = 1 return x; }\n",
            "filename": "main.c",
            "source_revision_id": "p2_c_compfail",
            "test_cases": [
                {"name": "t1", "stdin": "", "expected_stdout_contains": "1", "expected_exit_code": 0},
                {"name": "t2", "stdin": "", "expected_stdout_contains": "2", "expected_exit_code": 0},
            ],
        },
    ).json()
    ts_c = r_comp["test_summary"]
    assert ts_c["overall_status"] == "EXECUTION_FAILED"
    assert ts_c["total_executed"] == 0 and ts_c["not_executed"] == 2
    assert r_comp["bug_report"]["breakdown"]["syntax"] >= 1


# ---------------------------------------------------------------------------
# PHASE 3 VERIFICATION GATE: 8-STAGE AUTONOMOUS LOOP
# (1) Fixable bug -> VERIFIED, (2) Regression -> REGRESSION_DETECTED, (3) Timeout/Repeated -> Halts cleanly
# ---------------------------------------------------------------------------
def test_phase3_autonomous_loop_verified_regression_and_safeguards(client: TestClient):
    reg = client.post(
        "/api/auth/register",
        json={"username": "p3_owner", "email": "p3_owner@example.com", "password": "StrongPass99!"},
    ).json()
    hdrs = {"Authorization": f"Bearer {reg['token']}"}

    # 1. Fixable bug with regression test -> VERIFIED
    broken_py = "def double(n)\n    return n * 2\nprint(double(int(input())))\n"
    res_ok = client.post(
        "/api/debug/autonomous",
        headers=hdrs,
        json={
            "language_id": "python",
            "source_code": broken_py,
            "filename": "main.py",
            "source_revision_id": "p3_fix_1",
            "test_cases": [
                {"name": "double_5", "stdin": "5\n", "expected_stdout_contains": "10", "expected_exit_code": 0}
            ],
            "regression_tests": [
                {"name": "double_0", "stdin": "0\n", "expected_stdout_contains": "0", "expected_exit_code": 0}
            ],
            "max_attempts": 3,
        },
    ).json()
    assert res_ok["final_status"] == "VERIFIED"
    assert res_ok["original_source"] == broken_py
    assert "def double(n):" in res_ok["proposed_source"]
    assert res_ok["requires_user_approval"] is True
    for st in ("DETECT", "REPRODUCE", "DIAGNOSE", "PLAN", "CORRECT", "TEST", "VERIFY", "REPORT"):
        assert st in res_ok["stages_completed"]

    # 2. Patch that fixes target test but breaks regression test -> REGRESSION_DETECTED
    orig_logic = "n = int(input())\nprint('ZERO' if n == 0 else str(n + 1))\n"
    bad_patch = "n = int(input())\nprint('TEN')\n"  # fixes n=5->TEN, breaks n=0->ZERO!
    res_reg = client.post(
        "/api/debug/autonomous",
        headers=hdrs,
        json={
            "language_id": "python",
            "source_code": orig_logic,
            "filename": "main.py",
            "source_revision_id": "p3_reg_1",
            "test_cases": [
                {"name": "case_5", "stdin": "5\n", "expected_stdout_contains": "TEN", "expected_exit_code": 0}
            ],
            "regression_tests": [
                {"name": "case_0", "stdin": "0\n", "expected_stdout_contains": "ZERO", "expected_exit_code": 0}
            ],
            "candidate_patches": [bad_patch],
            "max_attempts": 3,
        },
    ).json()
    assert res_reg["final_status"] == "REGRESSION_DETECTED"
    assert res_reg["report"]["correction_report"]["regressions_introduced"] >= 1

    # 3. Timeout case -> halts cleanly at REPRODUCE without hanging or retrying
    res_to = client.post(
        "/api/debug/autonomous",
        headers=hdrs,
        json={
            "language_id": "python",
            "source_code": "while True:\n    pass\n",
            "filename": "main.py",
            "source_revision_id": "p3_to_1",
            "timeout_sec": 1.0,
            "max_attempts": 3,
        },
    ).json()
    assert res_to["final_status"] == "HALTED_NON_CODE_ERROR"
    assert res_to["error_class"] == "TIMEOUT_ERROR"
    assert res_to["attempts_executed"] == 0


# ---------------------------------------------------------------------------
# PHASE 4 & 6 VERIFICATION GATE: ARCHIVE, AI-LINKED VERSION, HEALTH PROBES & SECURITY HEADERS
# ---------------------------------------------------------------------------
def test_phase4_and_phase6_archive_version_linkage_health_and_security_headers(client: TestClient):
    # Health live & ready probes
    live = client.get("/health/live")
    assert live.status_code == 200 and live.json()["status"] == "alive"
    ready = client.get("/health/ready")
    assert ready.status_code == 200 and ready.json()["ready"] is True and ready.json()["db_ok"] is True

    # Security headers present on responses
    assert ready.headers.get("x-content-type-options") == "nosniff"
    assert ready.headers.get("x-frame-options") == "DENY"
    assert ready.headers.get("referrer-policy") == "no-referrer"

    # Project archive + AI-linked snapshot metadata
    reg = client.post(
        "/api/auth/register",
        json={"username": "p4_owner", "email": "p4_owner@example.com", "password": "StrongPass99!"},
    ).json()
    hdrs = {"Authorization": f"Bearer {reg['token']}"}
    proj = client.post(
        "/api/projects",
        headers=hdrs,
        json={"name": "ArchiveProj", "files": [{"path": "main.py", "content": "print(1)\n"}]},
    ).json()
    pid = proj["project"]["id"]

    snap = client.post(
        f"/api/projects/{pid}/snapshots",
        headers=hdrs,
        json={
            "label": "Accepted AI Fix",
            "author_type": "AI_CORRECTION",
            "debugging_session_id": "auto_demo123",
        },
    ).json()
    assert snap["snapshot_type"] == "ai_correction"
    assert snap["metadata"]["author_type"] == "AI_CORRECTION"
    assert snap["metadata"]["debugging_session_id"] == "auto_demo123"

    arch = client.post(f"/api/projects/{pid}/archive", headers=hdrs).json()
    assert arch["archived"] is True
