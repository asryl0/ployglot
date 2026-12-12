# CODEPILOT

**Multi-Language AI Programming IDE, Isolated Execution Engine, Evidence-Grounded Debugging, Verified Auto-Correction, Interactive Debugger, Performance Profiler, and Synchronized Visual Flowchart.**

---

## Product Overview

CODEPILOT combines a browser-based Monaco IDE with a hardened FastAPI execution and debugging backend:

- **12-Language Isolated Execution Engine** — Supports Python, C, C++, Java, JavaScript, TypeScript, Go, Rust, PHP, Ruby, SQL (isolated SQLite), and Bash with real toolchain probing, per-job temp sandboxes, timeouts, output caps, job cancellation, and optional Docker container isolation.
- **Evidence-Grounded AI Debugging & Verified Auto-Correction** — Classifies diagnostics (`CONFIRMED_ERROR`, `STRONGLY_SUSPECTED`, `POTENTIAL_RISK`, `IMPROVEMENT_SUGGESTION`), generates minimal diffs, executes proposed fixes in the real sandbox against explicit test cases, and supports an iterative Autonomous Debugging Loop and cross-file analysis.
- **Interactive Debugger & Performance Profiler** — Step-through debugging with breakpoints/variable inspection plus wall-time/hotspot profiling and before-vs-after revision comparisons.
- **Synchronized Funny Visual Flowchart** — Converts control flow into interactive React Flow graphs overlaid with revision-matched runtime traces.
- **Multi-File Projects, Snapshots & Real-Time Collaboration** — Persistent workspaces, ZIP import/export, point-in-time snapshots with diffs/restore, collaborator roles, read-only share links, and WebSocket live sync.
- **Built-in Interactive Debugging Challenges** — Six runnable challenges across Python, C, C++, JavaScript, TypeScript, and SQL paired with automated verification test cases.
- **Defense-in-Depth Security** — PBKDF2-HMAC-SHA256 password hashing, SHA-256 hashed session tokens, brute-force lockout, pre-flight sandbox escape guard, SQL authorizer/step cap, zip-bomb/path-traversal upload protection, secret scrubbing on persisted reports, and OWASP security headers.

See [docs/API.md](docs/API.md) for the complete REST & WebSocket API reference and [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for deployment details.

---

## Keyboard Shortcuts

| Shortcut | Action |
| --- | --- |
| `Ctrl+Enter` | Run current file in isolated sandbox |
| `Ctrl+S` | Save active file / sync workspace changes |
| `Ctrl+K` | Open Command Palette (quick actions, challenges, tools, navigation) |

---

## Environment Check

Before starting locally on Windows, verify installed compilers, runtimes, Docker, and optional AI keys:

```powershell
.\scripts\check_env.ps1
```

---

## Quick Start

### 1. Start Backend (FastAPI)
```powershell
cd backend
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open interactive OpenAPI docs at `http://127.0.0.1:8000/docs`.

### 2. Start Frontend (React + Vite + Monaco + React Flow)
```powershell
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173`.

### 3. Optional: Configure External LLM Provider
Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY` or `OPENAI_API_KEY`. CODEPILOT's IDE, execution engine, and grounded deterministic analyzer operate fully without external AI keys.

---

## Running Tests

Run the full backend test suite:

```powershell
cd backend
.\.venv\Scripts\pytest -v tests/
```

Run the acceptance suite only:

```powershell
cd backend
.\.venv\Scripts\pytest -v tests/test_acceptance_suite.py
```

---

## Docker Production Deployment

### Build the Hardened 12-Toolchain Sandbox Image
```powershell
docker build -f sandbox/Dockerfile.sandbox -t codepilot-sandbox:latest .
```

Set `CODEPILOT_SANDBOX_MODE=docker` in `backend/.env` when Docker Desktop is running.

### Deploy Full Stack (`backend` + `frontend` + `sandbox-image`)
```powershell
docker compose -f sandbox/docker-compose.prod.yml up --build -d
```

- Frontend: `http://localhost:80`
- Backend API: `http://localhost:8000`
- Health & Readiness Probes: `GET /health/live`, `GET /health/ready`, `GET /api/health`, `GET /api/security/posture`
