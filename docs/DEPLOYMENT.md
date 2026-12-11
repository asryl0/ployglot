# CODEPILOT — Production Deployment & Operations Guide

## 1. Environment Separation
Configure via environment variables or `backend/.env` (never commit secrets):
- `CODEPILOT_ENV`: `development` | `testing` | `staging` | `production`
- `CODEPILOT_SANDBOX_MODE`: `docker` (REQUIRED for public multi-tenant production) | `restricted_process` (local single-user dev only)
- `CODEPILOT_DB_PATH`: Path to persistent SQLite DB (default `backend/data/codepilot.db`) or migrate to PostgreSQL for multi-instance horizontal scaling.
- `CODEPILOT_MAX_CONCURRENT_JOBS`: Bounded execution semaphore (default `4`).
- `GEMINI_API_KEY` / `OPENAI_API_KEY`: Optional server-side AI credentials.

## 2. Sandbox Execution Infrastructure (Mandatory for Production)
Build the hardened non-root sandbox image containing all 12 language runtimes:
```bash
docker build -f sandbox/Dockerfile.sandbox -t codepilot-sandbox:latest .
```
Every container job runs with:
`--rm --network=none --read-only --memory=256m --cpus=1.0 --pids-limit=64 --security-opt=no-new-privileges --user=1000:1000`

## 3. Production Startup Commands
### Backend (FastAPI + Uvicorn)
```bash
cd backend
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2
```
### Frontend (Static Production Bundle)
```bash
cd frontend
npm run build
# Serve frontend/dist via Nginx/Caddy with reverse proxy /api -> http://127.0.0.1:8000
```

## 4. Database, Backup & Recovery
- SQLite runs in `WAL` journal mode with `PRAGMA foreign_keys = ON`.
- Safe hot backup without downtime:
```bash
sqlite3 backend/data/codepilot.db ".backup '/backups/codepilot_$(date +%Y%m%d_%H%M).db'"
```
- Restore by stopping the backend service, replacing `codepilot.db`, and verifying `GET /api/health`.

## 5. Health Checks & Monitoring
- `GET /api/health` returns service status, active sandbox mode, Docker availability, active job count, AI provider status, and language availability matrix.
- Every API response includes `X-Request-ID` and `X-Process-Time-Ms` headers, paired with structured JSON audit logs on stdout.

## 6. Known Production Limitations
1. **Docker Daemon Required for Multi-Tenant Isolation**: Host `restricted_process` mode provides temp-dir isolation, sanitized env, timeouts, and output caps, but is NOT sufficient for untrusted public multi-tenant hosting without Docker/gVisor/Firecracker.
2. **Real-Time Collaborative Editing**: Secure project sharing, RBAC (`owner`/`editor`/`viewer`), and optimistic revision locking (`409 REVISION_CONFLICT`) are implemented; live CRDT/WebSocket cursor presence is deferred for a dedicated WebSocket/Yjs service.
3. **Interactive Step-by-Step Debugger**: Full `bdb` step-by-step debugging & visual variable tracking is implemented for Python; GDB/LLDB/Node Inspector adapters for C/C++/JS/TS require installing those protocol adapters inside the sandbox container.
