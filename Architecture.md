# Architecture & Technical Specification: Mini Online Judge

## 1. High-Level System Architecture
```text
Client (curl / httpx / Postman)
   │
   ├── POST /submit ──────────────► FastAPI Server (app/api)
   │                                    │  validates payload (Pydantic)
   │                                    │  enqueues task (.delay)
   │                                    ▼
   │                              Redis (Broker + Result Backend, 24h TTL)
   │                                    │
   │                                    ▼
   │                              Celery Worker (app/worker)
   │                                    │  task_track_started=True (shows RUNNING)
   │                                    │  loads hidden test cases (seed.json)
   │                                    │  invokes runner per test case
   │                                    ▼
   │                              Docker Runner (app/runner)
   │                                    │  spawns isolated python:3.12-alpine
   │                                    │  NO docker socket, NO hidden outputs
   │                                    │  inspects State.OOMKilled, runs docker rm -f
   │                                    ▼
   └── GET /submissions/{id} ◄─── Redis Result Backend
```

## 2. Tech Stack
| Layer | Technology | Purpose |
|---|---|---|
| **API** | FastAPI + Uvicorn | HTTP routing, Pydantic validation, auto OpenAPI docs |
| **Config** | `pydantic-settings` | Typed `.env` loading with `extra="ignore"` |
| **Queue** | Celery + Redis (`redis:7-alpine`) | Decouples API from execution; stores states/results |
| **Sandbox** | Docker Engine + `python:3.12-alpine` | Ephemeral, hardened container execution |
| **Tests** | `httpx` (or `requests`) | 5-case adversarial/sanity verification script |

## 3. Directory Structure
```text
mini-online-judge/
├── app/
│   ├── api/
│   │   ├── main.py          # FastAPI app & routes
│   │   └── schemas.py       # Pydantic request/response models
│   ├── core/
│   │   └── config.py        # Settings loaded from .env (extra="ignore")
│   ├── runner/
│   │   └── run_python.py    # Hardened Docker execution helper
│   └── worker/
│       ├── celery_app.py    # Celery broker, backend, TTL, task_track_started
│       └── tasks.py         # execute_submission task & verdict engine
├── problems/
│   └── seed.json            # 3 small problems and test cases
├── scripts/
│   └── adversarial_test.py  # 5 core security/sanity tests
├── .env.example
├── .gitignore
├── docker-compose.yml       # Redis only
└── requirements.txt
```

## 4. API Contract
- **`GET /health`** → `200 OK`: `{"status": "ok"}`
- **`GET /problems`** → `200 OK`: List of `{ problem_id, title, description }` (no expected outputs).
- **`POST /submit`** → Request `{ "problem_id": "sum-two", "language": "python", "code": "..." }`
  - `202 Accepted`: `{ "submission_id": "<uuid>", "status": "QUEUED" }`
  - `404 Not Found`: Unknown `problem_id`
  - `422 Unprocessable Entity`: Missing fields or unsupported `language`
- **`GET /submissions/{submission_id}`** → `200 OK`:
  - While pending/running: `{ "submission_id": "...", "status": "QUEUED" | "RUNNING" }`
  - When completed: `{ "submission_id": "...", "status": "COMPLETED", "verdict": "AC", "passed_count": 3, "total_count": 3, "execution_time_ms": 412, "stderr": "" }`

## 5. Hardened Docker Runner Specification
Before starting the container:
- Create temp directory with `tempfile.mkdtemp()`.
- Write `solution.py` inside it.
- **`chmod` both the temp directory (`0o755`) and `solution.py` (`0o644`)** so the non-root sandbox user (`65534:65534`) can read and execute the file.

Invocation command:
```text
docker run
  -i
  --name judge-<uuid>
  --user 65534:65534
  --cap-drop=ALL
  --security-opt=no-new-privileges
  --network none
  --read-only
  --memory 128m
  --memory-swap 128m
  --cpus 0.5
  --pids-limit 50
  -v <tmp_dir>:/code:ro
  python:3.12-alpine
  python3 -u /code/solution.py
```

### Mandatory Runner Rules
1. **`-i` is required** so `stdin` stays open for `input()`.
2. **`--memory-swap 128m` matches `--memory 128m`** so the container cannot silently use extra swap space.
3. **No `--rm`:** Omit `--rm` so the worker can inspect `docker inspect -f "{{.State.OOMKilled}}" judge-<uuid>` after exit. Always run `docker rm -f judge-<uuid>` in a `finally` block.
4. **Output Cap (`64 KB`):** Cap `stdout` and `stderr` at `65536` bytes.
5. **Verdict Priority:**
   1. `TLE` — Timeout fired (checked *before* exit code `137`).
   2. `MLE` — `State.OOMKilled == true` (note: Python may raise `MemoryError` first and exit as `RE`).
   3. `OLE` — Output exceeded `64 KB`.
   4. `RE` — Any other non-zero exit code.
   5. `WA` — Exit code `0`, `stdout.strip() != expected_output.strip()`.
   6. `AC` — All test cases passed.

## 6. Celery & Config Rules
- **`app/core/config.py`:** Set `model_config = SettingsConfigDict(env_file=".env", extra="ignore")` so unused env vars never crash startup.
- **`app/worker/celery_app.py`:**
  - `broker_url = REDIS_URL`, `result_backend = REDIS_URL`
  - `result_expires = 86400` (24-hour TTL)
  - `task_track_started = True` (so API can report `RUNNING`)
  - `task_serializer = "json"`, `result_serializer = "json"`, `accept_content = ["json"]`
  - `task_acks_late = True`, `task_reject_on_worker_lost = True`
  - `task_soft_time_limit = 25`, `task_time_limit = 30`