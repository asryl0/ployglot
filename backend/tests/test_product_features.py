"""Tests for Project ZIP Export, Read-Only Share Links, and Code Formatter/Linter API."""

from __future__ import annotations

import io
import os
import zipfile

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    db_file = tmp_path_factory.mktemp("cp_prod") / "prod_features_test.db"
    os.environ["CODEPILOT_DB_PATH"] = str(db_file)
    os.environ["CODEPILOT_RATE_LIMIT_PER_MIN"] = "300"

    from app.db.database import init_db
    from app.main import app
    from app.registry.languages import language_registry
    from app.security.hardening import reset_security_state_for_tests

    init_db()
    reset_security_state_for_tests()
    language_registry.verify_all()
    with TestClient(app) as c:
        yield c
    os.environ.pop("CODEPILOT_DB_PATH", None)
    os.environ.pop("CODEPILOT_RATE_LIMIT_PER_MIN", None)


def _register_and_headers(client: TestClient, username: str, email: str) -> dict[str, str]:
    resp = client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": "StrongPassword123!"},
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    return {"Authorization": f"Bearer {token}"}


def test_project_zip_export_round_trip_and_rbac(client: TestClient):
    owner_headers = _register_and_headers(client, "zip_owner", "zip_owner@example.com")
    viewer_headers = _register_and_headers(client, "zip_viewer", "zip_viewer@example.com")
    outsider_headers = _register_and_headers(client, "zip_outsider", "zip_outsider@example.com")

    files_input = [
        {"path": "main.py", "content": "from pkg.helper import greet\nprint(greet('world'))\n"},
        {"path": "pkg/helper.py", "content": "def greet(name: str) -> str:\n    return f'Hello, {name}!'\n"},
    ]
    create_resp = client.post(
        "/api/projects",
        headers=owner_headers,
        json={
            "name": "My Demo / Project!",
            "description": "ZIP export test project",
            "primary_language": "python",
            "files": files_input,
        },
    )
    assert create_resp.status_code == 200, create_resp.text
    project_id = create_resp.json()["project"]["id"]

    # Invite viewer collaborator
    inv = client.post(
        f"/api/projects/{project_id}/collaborators",
        headers=owner_headers,
        json={"username_or_email": "zip_viewer", "role": "viewer"},
    )
    assert inv.status_code == 200, inv.text

    # Unauthenticated & outsider cannot export
    assert client.get(f"/api/projects/{project_id}/export-zip").status_code == 401
    assert client.get(f"/api/projects/{project_id}/export-zip", headers=outsider_headers).status_code in (403, 404)

    # Viewer and Owner can export
    for hdrs in (owner_headers, viewer_headers):
        exp = client.get(f"/api/projects/{project_id}/export-zip", headers=hdrs)
        assert exp.status_code == 200
        assert exp.headers["content-type"] == "application/zip"
        cd = exp.headers.get("content-disposition", "")
        assert "attachment;" in cd and '.zip"' in cd

        with zipfile.ZipFile(io.BytesIO(exp.content), "r") as zf:
            names = sorted(zf.namelist())
            assert names == ["main.py", "pkg/helper.py"]
            assert zf.read("main.py").decode("utf-8") == files_input[0]["content"]
            assert zf.read("pkg/helper.py").decode("utf-8") == files_input[1]["content"]

    # Full round-trip: re-upload exported ZIP to /api/projects/upload-zip
    exp_owner = client.get(f"/api/projects/{project_id}/export-zip", headers=owner_headers)
    reupload = client.post(
        "/api/projects/upload-zip",
        headers=owner_headers,
        files={"file": ("roundtrip.zip", exp_owner.content, "application/zip")},
    )
    assert reupload.status_code == 200, reupload.text
    reuploaded_files = {f["path"]: f["content"] for f in reupload.json()["files"]}
    assert reuploaded_files == {
        "main.py": files_input[0]["content"],
        "pkg/helper.py": files_input[1]["content"],
    }


def test_read_only_share_link_lifecycle(client: TestClient):
    owner_headers = _register_and_headers(client, "share_owner", "share_owner@example.com")
    editor_headers = _register_and_headers(client, "share_editor", "share_editor@example.com")

    create_resp = client.post(
        "/api/projects",
        headers=owner_headers,
        json={
            "name": "Shared Algo Repo",
            "description": "Public read-only snapshot",
            "primary_language": "python",
            "files": [
                {"path": "algo.py", "content": "def fib(n):\n    return n if n < 2 else fib(n-1) + fib(n-2)\n"},
            ],
        },
    )
    assert create_resp.status_code == 200
    project_id = create_resp.json()["project"]["id"]

    inv = client.post(
        f"/api/projects/{project_id}/collaborators",
        headers=owner_headers,
        json={"username_or_email": "share_editor", "role": "editor"},
    )
    assert inv.status_code == 200

    # Non-owner (editor) cannot create or revoke share link
    assert client.post(f"/api/projects/{project_id}/share-link", headers=editor_headers).status_code == 403
    assert client.delete(f"/api/projects/{project_id}/share-link", headers=editor_headers).status_code == 403

    # Owner creates share link
    share_res = client.post(f"/api/projects/{project_id}/share-link", headers=owner_headers)
    assert share_res.status_code == 200, share_res.text
    share_data = share_res.json()
    token = share_data["share_token"]
    assert token
    assert share_data["share_url"] == f"/api/share/{token}"

    # Public unauthenticated read succeeds without exposing owner credentials
    pub = client.get(share_data["share_url"])
    assert pub.status_code == 200, pub.text
    pub_body = pub.json()
    assert pub_body["name"] == "Shared Algo Repo"
    assert pub_body["description"] == "Public read-only snapshot"
    assert pub_body["primary_language"] == "python"
    assert pub_body["read_only"] is True
    assert len(pub_body["files"]) == 1
    assert pub_body["files"][0]["path"] == "algo.py"
    assert "fib" in pub_body["files"][0]["content"]
    # Verify no owner credentials or private fields leaked
    serialized = str(pub_body)
    assert "owner_id" not in pub_body
    assert "password_hash" not in serialized
    assert "share_owner@example.com" not in serialized
    assert "share_owner" not in serialized

    # Owner revokes share link
    rev = client.delete(f"/api/projects/{project_id}/share-link", headers=owner_headers)
    assert rev.status_code == 200
    assert rev.json()["revoked"] is True

    # Revoked link now returns 404
    assert client.get(share_data["share_url"]).status_code == 404
    # Invalid link returns 404
    assert client.get("/api/share/nonexistent_token_xyz").status_code == 404


def test_code_formatter_and_linter_python(client: TestClient):
    raw_py = "def add(a, b):   \n\treturn a + b  "
    resp = client.post(
        "/api/tools/format",
        json={"language_id": "python", "source_code": raw_py},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["formatted_code"] == "def add(a, b):\n    return a + b\n"
    assert body["changed"] is True
    assert body["lint_warnings"] == []

    # Idempotent on already formatted code
    resp2 = client.post(
        "/api/tools/format",
        json={"language_id": "python", "source_code": body["formatted_code"]},
    )
    assert resp2.status_code == 200
    assert resp2.json()["changed"] is False
    assert resp2.json()["lint_warnings"] == []

    # Syntax error + long line (> 120 chars) warnings
    bad_py = "def broken(:\n    x = '" + ("a" * 125) + "'\n"
    bad_resp = client.post(
        "/api/tools/format",
        json={"language_id": "python", "source_code": bad_py},
    )
    assert bad_resp.status_code == 200
    warnings = bad_resp.json()["lint_warnings"]
    assert any("syntax error" in w.lower() for w in warnings)
    assert any("120 characters" in w.lower() for w in warnings)


def test_code_formatter_and_linter_sql(client: TestClient):
    raw_sql = (
        "create table users (id int, name text);   \n"
        "insert into users values (1, 'select from where');\n"
        "select u.name, count(*)   \n"
        "\tfrom users u\n"
        "\tjoin orders o on o.user_id = u.id\n"
        "\twhere u.id > 0\n"
        "\tgroup by u.name\n"
        "\torder by u.name"
    )
    resp = client.post(
        "/api/tools/format",
        json={"language_id": "sql", "source_code": raw_sql},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    formatted = body["formatted_code"]
    assert body["changed"] is True
    assert formatted.endswith("\n")
    assert "\t" not in formatted
    assert "CREATE TABLE users" in formatted
    assert "INSERT INTO users" in formatted
    assert "'select from where'" in formatted  # string literal preserved!
    assert "SELECT u.name" in formatted
    assert "  FROM users u" in formatted
    assert "  JOIN orders o" in formatted
    assert "  WHERE u.id > 0" in formatted
    assert "  GROUP BY u.name" in formatted
    assert "  ORDER BY u.name" in formatted
    assert body["lint_warnings"] == []
