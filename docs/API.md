# CODEPILOT Backend API Documentation

Base URL: `http://127.0.0.1:8000`  
Interactive OpenAPI Docs: `http://127.0.0.1:8000/docs`

---

## 1. Health Check
`GET /api/health`

Returns sandbox mode, Docker daemon status, active job count, AI provider status, and available/unavailable languages.

## 2. Language Registry
`GET /api/languages`

Returns all 12 registered languages (`c`, `cpp`, `python`, `java`, `javascript`, `typescript`, `go`, `rust`, `php`, `ruby`, `sql`, `bash`), each with real-probe availability status, version, compilation/execution strategies, and limits.

## 3. File Validation
`POST /api/files/validate`
```json
{
  "filename": "main.py",
  "content": "print('hello')",
  "selected_language_id": "python"
}
```

## 4. Execution Engine
### Submit Job
`POST /api/execute/submit`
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
### Poll Status
`GET /api/execute/{job_id}/status`

### Fetch Result
`GET /api/execute/{job_id}/result`

## 5. Code Intelligence
- `POST /api/intelligence/detect` — Advisory multi-signal language detection.
- `POST /api/intelligence/analyze` — AST/structural analysis + "How I Read Your Code" report.

## 6. AI Debugging & Verified Auto-Correction
- `POST /api/debug/analyze` — Evidence-grounded diagnostics (`CONFIRMED_ERROR`, `STRONGLY_SUSPECTED`, `POTENTIAL_RISK`, `IMPROVEMENT_SUGGESTION`).
- `POST /api/debug/correct` — Patch-based correction preserving original source and returning unified + line-by-line diffs.
- `POST /api/debug/verify` — Executes proposed source in the real sandbox and runs explicit verification test cases (`PROPOSED` → `VALIDATED` → `EXECUTED` → `VERIFIED` / `FAILED`).

## 7. Funny Visual Flowchart
- `POST /api/flowchart/generate` — Generates nodes, edges, funny contextual captions, and merges matching-revision runtime traces (invalidating stale traces).
- `GET /api/flowchart/{analysis_id}` — Retrieves a previously generated flowchart analysis.
