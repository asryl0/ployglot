# CODEPILOT

Multi-Language AI Programming IDE, Isolated Execution Engine, Grounded Debugging Engine, Verified Auto-Correction, and Synchronized Funny Visual Flowchart.

## Quick Start

### 1. Start Backend (FastAPI)
```powershell
cd backend
.\.venv\Scripts\uvicorn app.main:app --host 127.0.0.1 --port 8000
```

### 2. Start Frontend (React + Vite + Monaco + React Flow)
```powershell
cd frontend
npm run dev
```

Open `http://127.0.0.1:5173`.

### 3. Run Automated Backend Acceptance Suite
```powershell
cd backend
.\.venv\Scripts\pytest -v tests/test_acceptance_suite.py
```

### 4. Optional: Build Hardened Docker Sandbox (all 12 toolchains)
```powershell
docker build -f sandbox/Dockerfile.sandbox -t codepilot-sandbox:latest .
```
Set `CODEPILOT_SANDBOX_MODE=docker` in `backend/.env` when Docker Desktop is running.

### 5. Optional: Configure External LLM Provider
Copy `backend/.env.example` to `backend/.env` and set `GEMINI_API_KEY` or `OPENAI_API_KEY`. The IDE and execution engine operate independently without external AI keys using the grounded deterministic analyzer.
