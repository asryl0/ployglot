"""Automated tests for Real-Time WebSocket Collaboration Hub and TypeScript Real Profiler."""

from __future__ import annotations

import os
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


@pytest.fixture(scope="module")
def collab_env(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_collab") / "collab_test.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)
    os.environ["CODEPILOT_RATE_LIMIT_PER_MIN"] = "300"

    from app.db.database import init_db
    from app.main import app
    from app.registry.languages import language_registry
    from app.security.hardening import reset_security_state_for_tests

    init_db()
    reset_security_state_for_tests()
    language_registry.verify_all()

    with TestClient(app) as client:
        def register(username: str, email: str, password: str = "StrongPass99!") -> dict:
            resp = client.post(
                "/api/auth/register",
                json={"username": username, "email": email, "password": password},
            )
            assert resp.status_code == 200, resp.text
            return resp.json()

        owner = register("ws_owner", "ws_owner@example.com")
        editor = register("ws_editor", "ws_editor@example.com")
        viewer = register("ws_viewer", "ws_viewer@example.com")
        outsider = register("ws_outsider", "ws_outsider@example.com")

        # Owner creates a project
        proj_resp = client.post(
            "/api/projects",
            headers={"Authorization": f"Bearer {owner['token']}"},
            json={
                "name": "Realtime Collab Repo",
                "primary_language": "python",
                "files": [{"path": "main.py", "content": "print('hello')\n"}],
            },
        )
        assert proj_resp.status_code == 200, proj_resp.text
        project_id = proj_resp.json()["project"]["id"]

        # Invite editor & viewer
        inv_ed = client.post(
            f"/api/projects/{project_id}/collaborators",
            headers={"Authorization": f"Bearer {owner['token']}"},
            json={"username_or_email": "ws_editor", "role": "editor"},
        )
        assert inv_ed.status_code == 200, inv_ed.text

        inv_vw = client.post(
            f"/api/projects/{project_id}/collaborators",
            headers={"Authorization": f"Bearer {owner['token']}"},
            json={"username_or_email": "ws_viewer", "role": "viewer"},
        )
        assert inv_vw.status_code == 200, inv_vw.text

        yield {
            "client": client,
            "project_id": project_id,
            "owner": owner,
            "editor": editor,
            "viewer": viewer,
            "outsider": outsider,
        }

    os.environ.pop("CODEPILOT_DB_PATH", None)
    os.environ.pop("CODEPILOT_RATE_LIMIT_PER_MIN", None)


def test_ws_rejects_unauthenticated_and_unauthorized(collab_env):
    client: TestClient = collab_env["client"]
    project_id = collab_env["project_id"]
    outsider_token = collab_env["outsider"]["token"]

    # Missing token (non-auth frame after accept) -> 4401
    with client.websocket_connect(f"/api/projects/{project_id}/ws") as ws:
        ws.send_json({"type": "ping"})
        with pytest.raises(WebSocketDisconnect) as exc_missing:
            ws.receive_json()
        assert exc_missing.value.code == 4401

    # Invalid token in Authorization header -> 4401
    with pytest.raises(WebSocketDisconnect) as exc_invalid:
        with client.websocket_connect(
            f"/api/projects/{project_id}/ws",
            headers={"Authorization": "Bearer invalid_token_123"},
        ):
            pass
    assert exc_invalid.value.code == 4401

    # Valid token, but outsider is not a member of the project -> 4403
    with pytest.raises(WebSocketDisconnect) as exc_unauth:
        with client.websocket_connect(
            f"/api/projects/{project_id}/ws",
            headers={"Authorization": f"Bearer {outsider_token}"},
        ):
            pass
    assert exc_unauth.value.code == 4403


def test_ws_owner_and_editor_presence_and_file_saved_broadcast(collab_env):
    client: TestClient = collab_env["client"]
    project_id = collab_env["project_id"]
    owner_token = collab_env["owner"]["token"]
    editor_token = collab_env["editor"]["token"]

    with client.websocket_connect(
        f"/api/projects/{project_id}/ws",
        headers={"Authorization": f"Bearer {owner_token}"},
    ) as ws_owner:
        # Owner immediately receives presence with 1 user
        p1 = ws_owner.receive_json()
        assert p1["type"] == "presence"
        assert {u["username"] for u in p1["users"]} == {"ws_owner"}

        with client.websocket_connect(f"/api/projects/{project_id}/ws") as ws_editor:
            ws_editor.send_json({"type": "auth", "token": editor_token})
            # Both owner and editor receive live presence with both users
            p_owner = ws_owner.receive_json()
            p_editor = ws_editor.receive_json()
            assert p_owner["type"] == "presence"
            assert p_editor["type"] == "presence"
            assert {u["username"] for u in p_owner["users"]} == {"ws_owner", "ws_editor"}
            assert {u["username"] for u in p_editor["users"]} == {"ws_owner", "ws_editor"}

            # Editor broadcasts file_saved -> Owner receives it
            ws_editor.send_json({"type": "file_saved", "path": "main.py", "revision_id": "rev_abc123"})
            saved_ev = ws_owner.receive_json()
            assert saved_ev["type"] == "file_saved"
            assert saved_ev["path"] == "main.py"
            assert saved_ev["revision_id"] == "rev_abc123"
            assert saved_ev["username"] == "ws_editor"

            # Owner broadcasts cursor -> Editor receives it
            ws_owner.send_json({"type": "cursor", "path": "main.py", "line": 7})
            cursor_ev = ws_editor.receive_json()
            assert cursor_ev["type"] == "cursor"
            assert cursor_ev["path"] == "main.py"
            assert cursor_ev["line"] == 7
            assert cursor_ev["username"] == "ws_owner"

        # After editor disconnects, owner receives updated presence with only owner
        p_leave = ws_owner.receive_json()
        assert p_leave["type"] == "presence"
        assert {u["username"] for u in p_leave["users"]} == {"ws_owner"}


def test_ws_viewer_file_saved_rejected_as_read_only(collab_env):
    client: TestClient = collab_env["client"]
    project_id = collab_env["project_id"]
    viewer_token = collab_env["viewer"]["token"]

    with client.websocket_connect(
        f"/api/projects/{project_id}/ws",
        headers={"Authorization": f"Bearer {viewer_token}"},
    ) as ws_viewer:
        presence = ws_viewer.receive_json()
        assert presence["type"] == "presence"
        assert any(u["username"] == "ws_viewer" and u["role"] == "viewer" for u in presence["users"])

        # Viewer attempts to broadcast file_saved -> must be rejected with read-only error
        ws_viewer.send_json({"type": "file_saved", "path": "main.py", "revision_id": "rev_hack"})
        err_msg = ws_viewer.receive_json()
        assert err_msg == {"type": "error", "detail": "Viewer role is read-only"}


def test_typescript_real_memory_and_hrtime_profiler(collab_env):
    client: TestClient = collab_env["client"]
    owner_token = collab_env["owner"]["token"]

    ts_source = (
        "function sumSquares(n: number): number {\n"
        "  const arr: number[] = [];\n"
        "  for (let i = 1; i <= n; i++) arr.push(i * i);\n"
        "  return arr.reduce((a, b) => a + b, 0);\n"
        "}\n"
        "console.log(sumSquares(100));\n"
    )

    resp = client.post(
        "/api/profiler/run",
        headers={"Authorization": f"Bearer {owner_token}"},
        json={
            "language_id": "typescript",
            "source_code": ts_source,
            "filename": "bench.ts",
            "source_revision_id": "rev_ts_prof",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["language_id"] == "typescript"
    assert "Node.js" in data["measurement_mode"]
    assert data["timed_out"] is False
    assert data["error"] is None
    assert data["measured"]["exit_code"] == 0
    assert data["measured"]["duration_ms"] >= 0
    assert data["measured"]["peak_memory_kb"] is not None
    assert data["measured"]["peak_memory_kb"] > 0
    assert "338350" in data["measured"]["stdout"]
