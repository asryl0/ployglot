"""Concurrency-safe Entitlements, Quota Governance, Guest Anti-Bypass & Refund Tests."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_ent") / "entitlements.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)
    os.environ["CODEPILOT_RATE_LIMIT_PER_MIN"] = "500"
    os.environ["CODEPILOT_ENTITLEMENT_BURST"] = "1"

    from app.db.database import init_db
    from app.entitlements.service import _BURST_BUCKETS
    from app.main import app
    from app.registry.languages import language_registry

    init_db()
    _BURST_BUCKETS.clear()
    language_registry.verify_all()
    with TestClient(app) as c:
        yield c
    _BURST_BUCKETS.clear()
    os.environ.pop("CODEPILOT_DB_PATH", None)
    os.environ.pop("CODEPILOT_RATE_LIMIT_PER_MIN", None)
    os.environ.pop("CODEPILOT_ENTITLEMENT_BURST", None)


def _register(client: TestClient, username: str, email: str) -> dict[str, str]:
    r = client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": "StrongPassword123!"},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_guest_cookie_entitlements_batch_preflight_and_slot_recovery(client: TestClient):
    # Initial GET /api/entitlements mints signed HttpOnly guest cookie
    g0 = client.get("/api/entitlements")
    assert g0.status_code == 200
    assert "cp_guest_session=" in (g0.headers.get("set-cookie") or "")
    assert "httponly" in (g0.headers.get("set-cookie") or "").lower()

    body = g0.json()
    assert body["plan"] == "free"
    assert body["quotas"]["active_files"] == {"used": 0, "limit": 5, "remaining": 5, "status": "healthy"}

    # Upload 3 files -> 3/5 (60% -> healthy)
    up3 = client.post(
        "/api/files/upload",
        json={
            "files": [
                {"filename": "a.py", "content": "print('a')\n"},
                {"filename": "b.py", "content": "print('b')\n"},
                {"filename": "c.py", "content": "print('c')\n"},
            ]
        },
    )
    assert up3.status_code == 200, up3.text
    assert up3.json()["entitlements"]["quotas"]["active_files"] == {
        "used": 3,
        "limit": 5,
        "remaining": 2,
        "status": "healthy",
    }

    # Batch preflight: uploading 4 files while at 3/5 must reject ALL 4 before writing any
    up_batch_fail = client.post(
        "/api/files/upload",
        json={
            "files": [
                {"filename": "d.py", "content": "print('d')\n"},
                {"filename": "e.py", "content": "print('e')\n"},
                {"filename": "f.py", "content": "print('f')\n"},
                {"filename": "g.py", "content": "print('g')\n"},
            ]
        },
    )
    assert up_batch_fail.status_code == 402
    detail = up_batch_fail.json()["detail"]
    assert detail["error"] == "QUOTA_EXCEEDED"
    assert detail["remaining_slots"] == 2
    assert detail["requested"] == 4

    # Confirm 0 files from failed batch were written (still 3/5)
    ws_list = client.get("/api/files/workspace").json()
    assert len(ws_list["files"]) == 3

    # Upload 4th file -> warning (80%)
    up4 = client.post("/api/files/upload", json={"filename": "d.py", "content": "print('d')\n"})
    assert up4.status_code == 200
    assert up4.json()["entitlements"]["quotas"]["active_files"]["status"] == "warning"

    # Upload 5th file -> exhausted (100%)
    up5 = client.post("/api/files/upload", json={"filename": "e.py", "content": "print('e')\n"})
    assert up5.status_code == 200
    assert up5.json()["entitlements"]["quotas"]["active_files"] == {
        "used": 5,
        "limit": 5,
        "remaining": 0,
        "status": "exhausted",
    }

    # 6th file blocked
    up6 = client.post("/api/files/upload", json={"filename": "f.py", "content": "print('f')\n"})
    assert up6.status_code == 402

    # Delete 1 file -> slot recovered to 4/5 and ledger records slot_release
    del_id = up5.json()["uploaded"][0]["id"]
    d_res = client.delete(f"/api/files/{del_id}")
    assert d_res.status_code == 200
    assert d_res.json()["entitlements"]["quotas"]["active_files"]["used"] == 4

    from app.db.database import get_conn

    with get_conn() as conn:
        rel_rows = conn.execute("SELECT delta, event_type FROM usage_ledger WHERE reference_id = ?", (del_id,)).fetchall()
    assert any(r["event_type"] == "slot_release" and r["delta"] == -1 for r in rel_rows)


def test_parallel_race_condition_protection_on_file_cap(client: TestClient):
    from app.entitlements.service import _BURST_BUCKETS

    _BURST_BUCKETS.clear()
    hdrs = _register(client, "race_user", "race_user@example.com")

    # Fill 3/5 slots
    proj = client.post(
        "/api/projects",
        headers=hdrs,
        json={
            "name": "RaceProj",
            "files": [
                {"path": "f1.py", "content": "x=1\n"},
                {"path": "f2.py", "content": "x=2\n"},
                {"path": "f3.py", "content": "x=3\n"},
            ],
        },
    )
    assert proj.status_code == 200, proj.text
    pid = proj.json()["project"]["id"]

    # Fire 8 concurrent requests to add 1 file each while at 3/5
    os.environ["CODEPILOT_ENTITLEMENT_BURST"] = "0"
    try:
        def _send(idx: int) -> int:
            r = client.post(
                f"/api/projects/{pid}/files",
                headers=hdrs,
                json={"path": f"race_{idx}.py", "content": f"print({idx})\n"},
            )
            return r.status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            statuses = list(pool.map(_send, range(8)))
    finally:
        os.environ["CODEPILOT_ENTITLEMENT_BURST"] = "1"

    assert statuses.count(200) == 2
    assert statuses.count(402) == 6
    ent = client.get("/api/entitlements", headers=hdrs).json()
    assert ent["quotas"]["active_files"]["used"] == 5
    assert ent["quotas"]["active_files"]["status"] == "exhausted"


def test_file_size_limit_failed_job_refund_and_daily_caps(client: TestClient):
    from app.config import settings
    from app.entitlements.service import _BURST_BUCKETS

    _BURST_BUCKETS.clear()
    hdrs = _register(client, "quota_user", "quota_user@example.com")

    # 1. Pre-upload size cap (> 256 KB on Free)
    oversized = "x" * (256 * 1024 + 10)
    big_res = client.post(
        "/api/files/upload",
        headers=hdrs,
        json={"filename": "huge.py", "content": oversized},
    )
    assert big_res.status_code == 413
    assert big_res.json()["detail"]["error"] == "FILE_SIZE_LIMIT_EXCEEDED"

    # 2. Failed-job refund rule: AI_SERVICE_ERROR does not consume daily AI credit
    async def fake_llm_fail(sys_p, usr_p):
        return None, "deterministic-evidence-analyzer", "External AI provider failed; fell back."

    with (
        patch.object(settings, "codepilot_ai_provider", "gemini"),
        patch.object(settings, "gemini_api_key", "dummy_key_for_refund_test"),
        patch("app.ai.debugger.call_llm_json", new=fake_llm_fail),
    ):
        dbg = client.post(
            "/api/ai/debug",
            headers=hdrs,
            json={"language_id": "python", "source_code": "print(1)\n", "source_revision_id": "r_ref1"},
        )
        assert dbg.status_code == 200
    ent_after_ai_fail = client.get("/api/entitlements", headers=hdrs).json()
    assert ent_after_ai_fail["quotas"]["ai_debug_daily"]["used"] == 0

    # 3. Failed-job refund rule: INFRASTRUCTURE_ERROR on execution does not consume daily credit
    sub_go = client.post(
        "/api/execute",
        headers=hdrs,
        json={"language_id": "go", "source_code": "package main\nfunc main(){}\n", "filename": "main.go", "source_revision_id": "r_go_infra"},
    )
    if sub_go.status_code == 200:
        jid = sub_go.json()["job_id"]
        res_go = client.get(f"/api/execute/{jid}/result", headers=hdrs).json()
        if res_go.get("error_category") == "INFRASTRUCTURE_ERROR":
            ent_after_infra = client.get("/api/entitlements", headers=hdrs).json()
            assert ent_after_infra["quotas"]["executions_daily"]["used"] == 0

    # 4. Burst limit (10 req/min on Free) -> 11th returns 429
    _BURST_BUCKETS.clear()
    statuses = []
    for i in range(11):
        r = client.post(
            "/api/flowchart/generate",
            headers=hdrs,
            json={"language_id": "python", "source_code": "x=1\n", "source_file_id": "f1", "source_revision_id": f"fc_{i}"},
        )
        statuses.append(r.status_code)
    assert statuses[:10] == [200] * 10
    assert statuses[10] == 429

    # 5. Pro upgrade raises limits & clears flowchart cap
    pro = client.post("/api/entitlements/upgrade", headers=hdrs, json={"plan": "pro"})
    assert pro.status_code == 200
    pro_body = pro.json()
    assert pro_body["plan"] == "pro"
    assert pro_body["limits"]["max_active_files"] == 500
    assert pro_body["quotas"]["flowcharts_daily"]["limit"] is None
    assert pro_body["quotas"]["flowcharts_daily"]["status"] == "healthy"
