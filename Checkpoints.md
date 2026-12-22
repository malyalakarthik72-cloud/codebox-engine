# Implementation Plan & Task Breakdown (Lean Personal Project)

## Rules for the AI Coding Agent
- Build this project using **Python (FastAPI)**, **Celery + Redis**, and **Docker Engine**.
- **Complete ONE checkpoint at a time** in exact numerical order.
- Do **not** begin the next checkpoint until the current checkpoint's **Verification Gate** passes.
- After each checkpoint, report: (1) files created/modified, (2) exact verification command run, (3) observed output, and (4) wait for confirmation before proceeding.
- Do **not** add rate limiting, PostgreSQL, C++/Java, SSE, frontend UI, or authentication.

---

## Checkpoint 0: Project Skeleton, Config & Redis
- **Tasks:**
  1. Create `.venv` and `requirements.txt` (`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`, `celery`, `redis`, `httpx`). Install dependencies.
  2. Create folder structure: `app/api`, `app/core`, `app/worker`, `app/runner`, `problems`, `scripts`.
  3. Create `docker-compose.yml` running `redis:7-alpine` on port `6379`.
  4. Copy `.env.example` to `.env` and implement `app/core/config.py` with `pydantic-settings` and **`extra="ignore"`**.
  5. Create `app/api/main.py` with `GET /health` returning `{"status": "ok"}`.
- **Verification Gate:** Run `docker compose up -d redis`, start `uvicorn app.api.main:app --reload`, and confirm `curl http://localhost:8000/health` returns `200 OK` with `{"status":"ok"}`.

---

## Checkpoint 1: Hardened Docker Runner (Standalone)
- **Tasks:**
  1. Create `app/runner/run_python.py` implementing `run_python(code: str, stdin: str, timeout_ms: int) -> dict`.
  2. Write `code` to a unique temp directory (`tempfile.mkdtemp`), **`os.chmod(tmp_dir, 0o755)`** and **`os.chmod(solution_path, 0o644)`** so user `65534:65534` can read it, and always delete `tmp_dir` in `finally`.
  3. Run `python:3.12-alpine` with all mandatory flags:
     `-i`, `--name judge-<uuid>`, `--user 65534:65534`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--network none`, `--read-only`, `--memory 128m`, `--memory-swap 128m`, `--cpus 0.5`, `--pids-limit 50`, `-v <tmp_dir>:/code:ro`.
  4. **Do NOT use `--rm`.** Inspect `{{.State.OOMKilled}}` after exit/kill, then always run `docker rm -f judge-<uuid>` in `finally`.
  5. Enforce per-test-case timeout (`EXEC_TIMEOUT_MS + EXEC_STARTUP_BUFFER_MS`) and `64 KB` cap on `stdout`/`stderr`.
  6. Return `{"stdout", "stderr", "exit_code", "timed_out", "oom_killed", "output_limit_exceeded", "execution_time_ms"}`.
- **Verification Gate:** Standalone test script passes:
  - Normal script (`print(int(input()) * 2)` with stdin `5`) → `stdout == "10"`, `exit_code == 0`
  - Runtime error → non-zero `exit_code`, populated `stderr`
  - Infinite loop → `timed_out == True`
  - Write attempt (`open("/test.txt", "w")`) → fails due to `--read-only`
  - `docker ps -a` shows zero leftover `judge-*` containers.

---

## Checkpoint 2: Celery Queue & Worker
- **Tasks:**
  1. Create `app/worker/celery_app.py` with Redis broker/backend, JSON-only serialization, `result_expires=86400`, **`task_track_started=True`**, `task_acks_late=True`, `task_reject_on_worker_lost=True`, `task_soft_time_limit=25`, `task_time_limit=30`.
  2. Create `app/worker/tasks.py` with `execute_submission(problem_id: str, language: str, code: str)`:
     - Load hidden test cases strictly in the worker from `problems/seed.json`.
     - Run each test case via `run_python(...)`.
     - Apply exact verdict priority: `TLE` → `MLE` → `OLE` → `RE` → `WA` → `AC`.
     - Return `{"verdict", "passed_count", "total_count", "execution_time_ms", "stderr"}`.
  3. On Windows, run Celery with `--pool=solo`.
- **Verification Gate:** Start the Celery worker, enqueue a valid task with `.delay(...)`, and confirm it completes with verdict `AC`.

---

## Checkpoint 3: FastAPI REST Endpoints & Validation
- **Tasks:**
  1. Create Pydantic schemas in `app/api/schemas.py` (restrict `language` to `"python"`).
  2. Implement `GET /problems` (hide expected outputs).
  3. Implement `POST /submit` (validate `problem_id`, enqueue Celery task, return `202 Accepted` with `submission_id` and `status: "QUEUED"`).
  4. Implement `GET /submissions/{submission_id}` (read `AsyncResult`, map `STARTED` → `"RUNNING"`, `PENDING` → `"QUEUED"`, `SUCCESS` → `"COMPLETED"`, `FAILURE` → `"FAILED"`, and return verdict details when completed).
- **Verification Gate:** Verify via `curl`:
  - Invalid payload → `422`
  - Unknown `problem_id` → `404`
  - Valid `AC`, wrong `WA`, and infinite loop `TLE` submissions resolve cleanly.

---

## Checkpoint 4 (Trimmed): 5 Core Adversarial Tests & Cleanup Check
- **Tasks:**
  1. Create `scripts/adversarial_test.py` testing these 5 payloads against the running API:
     - **Normal solution** → `AC`
     - **Infinite loop** (`while True: pass`) → `TLE`
     - **Memory hog** (`bytearray(256 * 1024 * 1024)`) → `MLE` or `RE` (`MemoryError`)
     - **Network call** (`urllib.request.urlopen("https://example.com")`) → `RE`
     - **Filesystem write** (`open("/test.txt", "w").write("x")`) → `RE`
- **Verification Gate:** Run `python scripts/adversarial_test.py`. Confirm all 5 return their expected verdict and `docker ps -a` shows zero leftover `judge-*` containers.

---

## Checkpoint 5 (Trimmed): Short README
- **Tasks:**
  1. Write a concise `README.md` covering only:
     - What the project does (2–3 sentences).
     - How to run it (Redis, FastAPI, Celery including Windows `--pool=solo` note).
     - One example `curl` request & response.
     - Security & known limitations (shared kernel, don't expose publicly without gVisor/Firecracker, unknown IDs show `QUEUED`, timing includes startup overhead).
- **Verification Gate:** Follow `README.md` from a fresh shell to confirm everything runs cleanly.