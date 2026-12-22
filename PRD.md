# Product Requirements Document (PRD): Mini Online Judge

## 1. Overview & Goals
- **Product Name:** Mini Online Judge (Sandboxed Code Execution Engine)
- **Project Type:** Lean personal backend project (Phase 1 only).
- **Primary Goal:** Build a clean, reliable, asynchronous Python backend API that accepts untrusted Python code, executes it against hidden test cases inside hardened Docker containers, and returns accurate verdicts.

## 2. Scope

### In Scope (Complete Project)
- **Single language:** Python 3.12 (`python:3.12-alpine`).
- **Curated problems:** 3 tiny problems with 2–3 test cases each in `problems/seed.json`.
- **REST API:** `GET /health`, `GET /problems`, `POST /submit`, and `GET /submissions/{submission_id}`.
- **Hardened Docker sandbox:** Non-root (`65534:65534`), `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--network none`, `--read-only`, `--pids-limit 50`, `--memory 128m`, `--memory-swap 128m`, `--cpus 0.5`, `-i` for stdin, output cap (`64 KB`), and hard per-test-case timeout.
- **Storage:** Redis via Celery result backend with a `24h` TTL (`result_expires=86400`).
- **Core sanity/adversarial tests:** 5 targeted tests (normal solution, infinite loop, memory hog, network call, and filesystem write).
- **Minimal README:** What it does, how to run it, one example request, and main security/known limitations.

### Out of Scope (Intentionally Cut)
- Phase 2 features: PostgreSQL, C++/Java compilation, SSE streaming.
- Production extras: rate limiting (`slowapi`), full concurrency/throughput stress-test benchmarks, frontend UI, auth, leaderboards, forums.

## 3. Functional Requirements
| ID | Requirement | Acceptance Criteria |
|---|---|---|
| **FR-1** | **Health Check** | `GET /health` returns HTTP `200` with `{"status": "ok"}`. |
| **FR-2** | **List Problems** | `GET /problems` returns problem IDs, titles, and descriptions without exposing hidden expected outputs. |
| **FR-3** | **Submit Code** | `POST /submit` validates `{ problem_id, language, code }`, enqueues the job in Celery, and returns HTTP `202` with `{ submission_id, status: "QUEUED" }`. |
| **FR-4** | **Poll Submission** | `GET /submissions/{submission_id}` returns status (`QUEUED`, `RUNNING`, `COMPLETED`, `FAILED`) and, when finished, `verdict`, `passed_count`, `total_count`, `execution_time_ms`, and truncated `stderr`. |
| **FR-5** | **Verdict Engine** | Evaluate all test cases in strict priority order: `TLE` → `MLE` → `OLE` → `RE` → `WA` → `AC`. |

## 4. Known Limitations (Accepted for Personal Use)
- Unknown `submission_id` values may appear as `QUEUED` (default Celery `PENDING` behavior).
- Rare mid-job worker crashes are mitigated with `task_acks_late` / `task_reject_on_worker_lost`, though not backed by a relational DB.
- Measured execution time includes Docker container startup overhead (~150–400 ms).
- Hidden test inputs could theoretically leak via `stderr` in some runtime errors; acceptable for a local personal project.
- **Shared kernel:** Docker provides practical **risk reduction**, not complete multi-tenant security. Do not expose this directly to the public internet without a stronger runtime (e.g., gVisor or Firecracker).