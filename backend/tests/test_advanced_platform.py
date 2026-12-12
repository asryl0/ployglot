"""Comprehensive acceptance tests for CODEPILOT Advanced Platform (Section 9 A-H)."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_db") / "test_codepilot.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)

    from app.db.database import init_db
    from app.main import app
    from app.registry.languages import language_registry

    init_db()
    language_registry.verify_all()
    with TestClient(app) as c:
        yield c
    os.environ.pop("CODEPILOT_DB_PATH", None)


def _register(client: TestClient, username: str, email: str, password: str = "StrongPass99!") -> dict:
    r = client.post("/api/auth/register", json={"username": username, "email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()


def _headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def _make_zip(entries: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, content in entries.items():
            zf.writestr(name, content)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# A. MULTI-FILE PROJECT ZIP UPLOAD, SECURITY, ANALYSIS & EXECUTION
# ---------------------------------------------------------------------------
def test_a_multifile_zip_upload_security_and_project_execution(client: TestClient):
    alice = _register(client, "alice_proj", "alice_proj@example.com")
    hdrs = _headers(alice["token"])

    # 1. Valid nested multi-file Python project ZIP
    zip_bytes = _make_zip(
        {
            "MyProj/src/calculator.py": "def multiply(a, b):\n    return a * b\n",
            "MyProj/src/main.py": "from calculator import multiply\nprint('PROD=' + str(multiply(6, 7)))\n",
            "MyProj/requirements.txt": "pytest>=8.0\n",
        }
    )
    up = client.post(
        "/api/projects/upload-zip",
        headers=hdrs,
        files={"file": ("MyProj.zip", zip_bytes, "application/zip")},
    )
    assert up.status_code == 200, up.text
    data = up.json()
    paths = {f["path"] for f in data["files"]}
    assert paths == {"src/calculator.py", "src/main.py", "requirements.txt"}
    assert data["analysis"]["recommended_entry_point"] == "src/main.py"
    assert data["analysis"]["declared_dependencies"][0]["status"] == "DECLARED_NOT_VERIFIED_INSTALLED"

    # 2. Execute multi-file project preserving folder hierarchy & relative imports
    proj_id = data["project"]["id"]
    run = client.post(f"/api/projects/{proj_id}/execute", headers=hdrs, json={})
    assert run.status_code == 200, run.text
    run_data = run.json()
    assert run_data["status"] == "COMPLETED"
    assert "PROD=42" in run_data["stdout"]

    # 3. Reject unsafe zip-slip traversal archive
    evil_zip = _make_zip({"../../etc/evil.py": "print('pwn')"})
    bad = client.post(
        "/api/projects/upload-zip",
        headers=hdrs,
        files={"file": ("evil.zip", evil_zip, "application/zip")},
    )
    assert bad.status_code == 400


# ---------------------------------------------------------------------------
# B. CROSS-FILE AI ROOT-CAUSE ANALYSIS & MULTI-FILE PATCH PROPOSAL
# ---------------------------------------------------------------------------
def test_b_cross_file_root_cause_and_patch(client: TestClient):
    files = [
        {"path": "src/calc.py", "language_id": "python", "content": "def multiply(a, b):\n    return a * b\n"},
        {
            "path": "src/main.py",
            "language_id": "python",
            "content": "from calc import multply\nprint(multply(3, 4))\n",
        },
        {
            "path": "src/caller.py",
            "language_id": "python",
            "content": "from calc import multiply\nprint(multiply(1, 2, 3))\n",
        },
    ]
    res = client.post("/api/debug/cross-file", json={"files": files, "entry_point": "src/main.py"})
    assert res.status_code == 200, res.text
    body = res.json()
    cats = {i["category"] for i in body["issues"]}
    assert "CROSS_FILE_IMPORT_ERROR" in cats
    assert "CROSS_FILE_SIGNATURE_MISMATCH" in cats
    assert len(body["proposed_patches"]) >= 1
    assert "multiply" in body["proposed_patches"][0]["proposed_content"]


# ---------------------------------------------------------------------------
# C. REAL STEP-BY-STEP DEBUGGER & VISUAL VARIABLE TRACKING
# ---------------------------------------------------------------------------
def test_c_real_python_step_debugger_and_variable_tracking(client: TestClient):
    dbg_user = _register(client, "dbg_owner", "dbg_owner@example.com")
    hdrs = _headers(dbg_user["token"])
    code = (
        "def add(a, b):\n"
        "    res = a + b\n"
        "    return res\n"
        "x = 10\n"
        "y = 20\n"
        "total = add(x, y)\n"
        "x = 50\n"
        "print(total, x)\n"
    )
    start = client.post(
        "/api/debugger/start",
        headers=hdrs,
        json={
            "language_id": "python",
            "entry_file": "main.py",
            "source_revision_id": "rev_dbg_1",
            "files": [{"path": "main.py", "content": code}],
            "breakpoints": {"main.py": [6, 8]},
            "stop_on_entry": True,
        },
    )
    assert start.status_code == 200, start.text
    s = start.json()
    assert s["supported"] is True
    assert s["status"] == "PAUSED"
    sid = s["session_id"]

    # Continue to breakpoint on line 6 (x=10, y=20 already evaluated)
    c1 = client.post(f"/api/debugger/{sid}/command", headers=hdrs, json={"cmd": "continue"}).json()
    assert c1["current_state"]["line"] == 6
    var_map1 = {v["name"]: v for v in c1["current_state"]["variables"]}
    assert var_map1["x"]["value"] == "10"
    assert var_map1["y"]["value"] == "20"

    # Step into add(x, y)
    si = client.post(f"/api/debugger/{sid}/command", headers=hdrs, json={"cmd": "step_into"}).json()
    assert si["current_state"]["function"] == "add"
    assert len(si["current_state"]["call_stack"]) >= 2

    # Step out back to caller, then continue to line 8 where x changed to 50
    client.post(f"/api/debugger/{sid}/command", headers=hdrs, json={"cmd": "step_out"})
    c2 = client.post(f"/api/debugger/{sid}/command", headers=hdrs, json={"cmd": "continue"}).json()
    assert c2["current_state"]["line"] == 8
    var_map2 = {v["name"]: v for v in c2["current_state"]["variables"]}
    assert var_map2["total"]["value"] == "30"
    assert var_map2["x"]["value"] == "50"
    assert var_map2["x"]["changed"] is True
    assert c2["timeline_length"] >= 4

    # Stop session cleanly
    st = client.delete(f"/api/debugger/{sid}", headers=hdrs)
    assert st.status_code == 200

    # Unsupported language reports honestly (never faked)
    unsup = client.post(
        "/api/debugger/start",
        headers=hdrs,
        json={
            "language_id": "c",
            "entry_file": "main.c",
            "source_revision_id": "rev_c",
            "files": [{"path": "main.c", "content": "int main(){return 0;}"}],
            "breakpoints": {},
            "stop_on_entry": True,
        },
    ).json()
    assert unsup["supported"] is False


# ---------------------------------------------------------------------------
# D, E, G. PERSISTENCE, OWNERSHIP, SNAPSHOTS/RESTORE, COLLABORATION RBAC & CONFLICTS
# ---------------------------------------------------------------------------
def test_d_e_g_persistence_versions_rbac_and_conflict_locking(client: TestClient):
    owner = _register(client, "owner_u", "owner_u@example.com")
    collab = _register(client, "collab_u", "collab_u@example.com")
    o_hdr = _headers(owner["token"])
    c_hdr = _headers(collab["token"])

    # Create persistent project
    proj = client.post(
        "/api/projects",
        headers=o_hdr,
        json={
            "name": "SecureRepo",
            "files": [{"path": "main.py", "content": "print('v1')\n", "language_id": "python"}],
        },
    ).json()
    pid = proj["project"]["id"]
    rev1 = proj["files"][0]["revision_id"]

    # Unauthorized user rejected (403)
    assert client.get(f"/api/projects/{pid}", headers=c_hdr).status_code == 403

    # Create v1 snapshot
    s1 = client.post(f"/api/projects/{pid}/snapshots", headers=o_hdr, json={"label": "v1"}).json()

    # Edit file with valid expected_revision_id -> succeeds
    saved = client.put(
        f"/api/projects/{pid}/files",
        headers=o_hdr,
        json={"path": "main.py", "content": "print('v2')\n", "expected_revision_id": rev1},
    )
    assert saved.status_code == 200
    rev2 = saved.json()["revision_id"]

    # Stale expected_revision_id -> 409 REVISION_CONFLICT (no silent overwrite!)
    conflict = client.put(
        f"/api/projects/{pid}/files",
        headers=o_hdr,
        json={"path": "main.py", "content": "print('stale')\n", "expected_revision_id": rev1},
    )
    assert conflict.status_code == 409

    # Compare snapshot v1 vs CURRENT
    diff = client.get(
        f"/api/projects/{pid}/snapshots/compare",
        headers=o_hdr,
        params={"from_snapshot_id": s1["id"], "to_snapshot_id": "CURRENT"},
    ).json()
    assert diff["changed_file_count"] == 1
    assert "-print('v1')" in diff["diffs"][0]["unified_diff"]
    assert "+print('v2')" in diff["diffs"][0]["unified_diff"]

    # Safe restore creates pre_restore backup and restores v1
    restored = client.post(
        f"/api/projects/{pid}/snapshots/{s1['id']}/restore",
        headers=o_hdr,
        json={"confirm": True},
    ).json()
    assert restored["backup_snapshot"]["snapshot_type"] == "pre_restore"
    reloaded = client.get(f"/api/projects/{pid}", headers=o_hdr).json()
    assert reloaded["files"][0]["content"] == "print('v1')\n"

    # Collaboration RBAC: invite as viewer -> can read, cannot write
    inv = client.post(
        f"/api/projects/{pid}/collaborators",
        headers=o_hdr,
        json={"username_or_email": "collab_u", "role": "viewer"},
    )
    assert inv.status_code == 200
    assert client.get(f"/api/projects/{pid}", headers=c_hdr).status_code == 200
    assert (
        client.put(
            f"/api/projects/{pid}/files",
            headers=c_hdr,
            json={"path": "main.py", "content": "print('viewer_hack')\n"},
        ).status_code
        == 403
    )

    # Upgrade to editor -> can write
    client.post(
        f"/api/projects/{pid}/collaborators",
        headers=o_hdr,
        json={"username_or_email": "collab_u", "role": "editor"},
    )
    assert (
        client.put(
            f"/api/projects/{pid}/files",
            headers=c_hdr,
            json={"path": "main.py", "content": "print('collab_edit')\n"},
        ).status_code
        == 200
    )

    # Revoke access -> 403 again
    client.delete(f"/api/projects/{pid}/collaborators/{collab['user']['id']}", headers=o_hdr)
    assert client.get(f"/api/projects/{pid}", headers=c_hdr).status_code == 403


# ---------------------------------------------------------------------------
# F. REAL PERFORMANCE PROFILING & BEFORE/AFTER COMPARISON
# ---------------------------------------------------------------------------
def test_f_real_performance_profiler_and_comparison(client: TestClient):
    prof_user = _register(client, "prof_owner", "prof_owner@example.com")
    hdrs = _headers(prof_user["token"])
    slow = (
        "def work(n):\n"
        "    s = 0\n"
        "    for i in range(n):\n"
        "        for j in range(50):\n"
        "            s += i + j\n"
        "    return s\n"
        "print(work(200))\n"
    )
    fast = (
        "def work(n):\n"
        "    return sum(i * 50 + 1225 for i in range(n))\n"
        "print(work(200))\n"
    )
    prof = client.post(
        "/api/profiler/run",
        headers=hdrs,
        json={"language_id": "python", "source_code": slow, "filename": "main.py", "source_revision_id": "r1"},
    ).json()
    assert "cProfile" in prof["measurement_mode"]
    assert prof["measured"]["duration_ms"] >= 0
    assert prof["measured"]["peak_memory_kb"] is not None
    assert prof["static_complexity"]["source"] == "STATIC_ESTIMATE"
    assert prof["static_complexity"]["max_loop_nesting"] == 2

    cmp_res = client.post(
        "/api/profiler/compare",
        headers=hdrs,
        json={"language_id": "python", "original_source": slow, "optimized_source": fast, "filename": "main.py"},
    ).json()
    assert cmp_res["comparison"]["source"] == "MEASURED_RUNTIME"
    assert cmp_res["comparison"]["outputs_match"] is True
