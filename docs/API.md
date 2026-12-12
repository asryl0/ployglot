# CODEPILOT Backend API Documentation

Base URL: `http://127.0.0.1:8000`  
Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

All API responses include telemetry and OWASP defensive headers (`X-Request-ID`, `X-Process-Time-Ms`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, and `Content-Security-Policy`). Requests exceeding 12 MB return `413`; rate-limited endpoints (`/api/execute/submit`, `/api/debug/`, `/api/auth/`, `/api/profiler/`) return `429` when `CODEPILOT_RATE_LIMIT_PER_MIN` is exceeded.

---

## 1. Health, Readiness & Security Posture

- `GET /health/live` — Lightweight liveness probe (`{"status": "alive", "service": "CODEPILOT"}`).
- `GET /health/ready` — Readiness probe verifying SQLite database connectivity and at least one available language toolchain (`503` if not ready).
- `GET /api/health` — Detailed health summary: sandbox mode (`docker` or `restricted_process`), Docker daemon status, active job count, active AI provider, and available/unavailable languages.
- `GET /api/security/posture` — Non-sensitive summary of active defensive security controls (PBKDF2-HMAC-SHA256 password hashing, SHA-256 hashed session tokens, brute-force lockout, pre-flight sandbox escape guard, SQL authorizer/progress cap, upload zip-bomb guard, secret scrubbing, and OWASP headers).

---

## 2. Language Registry

- `GET /api/languages` (optional query: `?refresh=true`) — Returns all 12 registered languages (`c`, `cpp`, `python`, `java`, `javascript`, `typescript`, `go`, `rust`, `php`, `ruby`, `sql`, `bash`), each with real-probe availability status, toolchain version, compilation/execution strategy, and limits.

---

## 3. File Validation

- `POST /api/files/validate` — Validates filename, size, content safety, and language alignment before execution or persistence.
```json
{
  "filename": "main.py",
  "content": "print('hello')",
  "selected_language_id": "python"
}
```

---

## 4. Execution Engine

- `POST /api/execute/submit` — Queues an isolated execution job in Docker or restricted subprocess sandbox.
```json
{
  "language_id": "python",
  "source_code": "print(40 + 2)",
  "filename": "main.py",
  "source_revision_id": "file_py_rev_1",
  "stdin": "",
  "enable_trace": true
}
```
- `GET /api/execute/{job_id}/status` — Polls job lifecycle state (`QUEUED`, `COMPILING`, `RUNNING`, `COMPLETED`, `FAILED`, `TIMED_OUT`, `CANCELLED`).
- `GET /api/execute/{job_id}/result` — Fetches full execution output (`stdout`, `stderr`, `compile_stderr`, `exit_code`, timing, error lines, SQL tabular results, and runtime execution trace).
- `POST /api/execute/{job_id}/cancel` — Cancels a queued or running execution job and terminates its sandbox process.

---

## 5. Code Intelligence

- `POST /api/intelligence/detect` — Advisory multi-signal language detection from source content and filename.
- `POST /api/intelligence/analyze` — AST/structural analysis and "How I Read Your Code" summary report.

---

## 6. AI Debugging, Verified Auto-Correction, Reports & Autonomous Loop

- `POST /api/debug/analyze` — Evidence-grounded diagnostics (`CONFIRMED_ERROR`, `STRONGLY_SUSPECTED`, `POTENTIAL_RISK`, `IMPROVEMENT_SUGGESTION`).
- `POST /api/debug/correct` — Patch-based correction preserving original source and returning unified + line-by-line diffs.
- `POST /api/debug/verify` — Executes proposed source in the real sandbox and runs explicit `VerificationTestCase` assertions (`PROPOSED` → `VALIDATED` → `EXECUTED` → `VERIFIED` / `FAILED`).
- `POST /api/debug/cross-file` — Multi-file dependency graph and cross-file diagnostic analysis across a project's files.
- `POST /api/debug/reports/generate` — Runs an evidence-grounded debugging session, scrubs secrets, persists the report, and returns a `DebuggingSessionReport`.
- `GET /api/debug/reports` (optional query: `?limit=30`) — Lists persisted debugging session reports.
- `GET /api/debug/reports/{session_id}` — Retrieves a specific debugging session report (`404` if not found).
- `GET /api/debug/reports/{session_id}/markdown` — Exports a debugging session report as Markdown (`text/plain`).
- `POST /api/debug/autonomous` — Runs an iterative autonomous analyze → patch → sandbox-verify loop up to the configured iteration limit until tests pass or convergence is reached.

---

## 7. Synchronized Funny Visual Flowchart

- `POST /api/flowchart/generate` — Generates flowchart nodes, edges, contextual captions, and merges matching-revision runtime traces (automatically invalidating stale traces).
- `GET /api/flowchart/{analysis_id}` — Retrieves a previously generated flowchart analysis.

---

## 8. Interactive Debugger

- `GET /api/debugger/capabilities` — Reports supported step-debugging languages and active debugger backends (e.g., Python `bdb`/step tracer).
- `POST /api/debugger/start` — Starts an interactive debugging session with source code, optional breakpoints, and stdin; returns `session_id` and initial stack/locals state.
- `POST /api/debugger/{session_id}/command` — Executes a debugger command (`step`, `next`, `continue`, `set_breakpoint`, `clear_breakpoint`, `inspect`) and returns updated frame state.
- `DELETE /api/debugger/{session_id}` — Terminates and cleans up an active debugger session.

---

## 9. Performance Profiler

- `POST /api/profiler/run` — Profiles source execution (wall time, CPU/function hotspots, and memory statistics) in the isolated sandbox.
- `POST /api/profiler/compare` — Benchmarks and compares two code revisions (baseline vs. candidate) side-by-side with timing deltas.

---

## 10. Authentication

Session tokens are transmitted via `Authorization: Bearer <token>` and stored hashed with SHA-256 at rest. Auth responses include `Cache-Control: no-store`.

- `POST /api/auth/register` — Registers a new user account and returns a session token + user profile.
- `POST /api/auth/login` — Authenticates credentials with constant-time PBKDF2 verification and brute-force lockout protection (5 failed attempts / 10 min → 5 min lockout `429`).
- `POST /api/auth/logout` — Invalidates the current bearer session token.
- `GET /api/auth/me` — Returns the currently authenticated user profile (`401` if unauthenticated).

---

## 11. Projects, Snapshots, Collaboration & WebSockets

- `GET /api/projects` — Lists projects accessible to the authenticated user (owned or collaborated).
- `POST /api/projects` — Creates a new multi-file project workspace.
- `POST /api/projects/upload-zip` — Imports a `.zip` archive as a new project with path-traversal, symlink, binary, 50x zip-bomb ratio, and 10 MB size guards.
- `GET /api/projects/{project_id}` — Fetches project metadata and file tree.
- `GET /api/projects/{project_id}/export-zip` — Exports all files in a project workspace as a downloadable `.zip` archive.
- `POST /api/projects/{project_id}/archive` — Archives or restores a project workspace.
- `DELETE /api/projects/{project_id}` — Permanently deletes a project (owner only).
- `PUT /api/projects/{project_id}/files` — Creates or updates a file within the project.
- `POST /api/projects/{project_id}/files/rename` — Renames a file within the project.
- `DELETE /api/projects/{project_id}/files` — Deletes a file from the project.
- `POST /api/projects/{project_id}/execute` — Executes an entry file inside the full multi-file project directory in the sandbox.
- `GET /api/projects/{project_id}/snapshots` — Lists saved project snapshots.
- `POST /api/projects/{project_id}/snapshots` — Creates a point-in-time snapshot of all project files.
- `GET /api/projects/{project_id}/snapshots/compare` — Computes a file-by-file diff between two snapshots.
- `POST /api/projects/{project_id}/snapshots/{snapshot_id}/restore` — Restores project files to a previous snapshot.
- `GET /api/projects/{project_id}/collaborators` — Lists project collaborators and roles.
- `POST /api/projects/{project_id}/collaborators` — Adds or updates a collaborator role on the project.
- `DELETE /api/projects/{project_id}/collaborators/{target_user_id}` — Removes a collaborator from the project.
- `POST /api/projects/{project_id}/share-link` — Generates a read-only shareable link token for the project.
- `DELETE /api/projects/{project_id}/share-link` — Revokes the active shareable link token for the project.
- `GET /api/share/{share_token}` — Retrieves a shared read-only project snapshot via share token.
- `WS /api/projects/{project_id}/ws` — Real-time collaboration WebSocket for live presence, cursor broadcasts, and synchronized file edits.

---

## 12. Tools (Code Formatting)

- `POST /api/tools/format` — Formats source code for supported languages and returns formatted output with change metadata.
```json
{
  "language_id": "python",
  "source_code": "def add(a,b):return a+b\n"
}
```

---

## 13. Interactive Debugging Challenges

- `GET /api/challenges` (optional queries: `?language_id=python`, `?difficulty=easy|medium|hard`) — Returns the built-in catalog of 6 runnable debugging challenges across Python, C, C++, JavaScript, TypeScript, and SQL. Each challenge includes `id`, `title`, `language_id`, `difficulty`, `filename`, `description`, `buggy_code`, `hint`, and `test_cases` (compatible with `POST /api/debug/verify`).
- `GET /api/challenges/{challenge_id}` — Returns a single debugging challenge by ID (`404` if not found).
