# Mini Online Judge

A lean personal backend API that accepts untrusted Python 3.12 code, executes it asynchronously via Celery and Redis against hidden test cases in hardened Docker containers, and returns verdicts (`AC`, `WA`, `RE`, `OLE`, `MLE`, `TLE`). It uses no database or frontend—results are stored in Redis with a 24-hour TTL.

## How to Run

Prerequisites: **Python 3.11+**, **Docker Desktop** running, and `.env` created from `.env.example` (`Copy-Item .env.example .env` on PowerShell or `cp .env.example .env` on Linux/macOS). On Windows Docker Desktop, setting `EXEC_STARTUP_BUFFER_MS=2500` in `.env` avoids cold-start false `TLE`s.

1. **Install dependencies (first time only):**
   ```bash
   python -m venv .venv
   # Windows PowerShell: .\.venv\Scripts\Activate.ps1
   # Linux/macOS:        source .venv/bin/activate
   pip install -r requirements.txt
   docker pull python:3.12-alpine
   ```

2. **Start Redis:**
   ```bash
   docker compose up -d redis
   ```

3. **Start the Celery worker** (in a separate terminal with `.venv` active):
   ```bash
   # Windows (required):
   celery -A app.worker.celery_app worker --pool=solo --loglevel=info

   # Linux/macOS:
   celery -A app.worker.celery_app worker --loglevel=info
   ```

4. **Start the FastAPI server** (in another terminal with `.venv` active):
   ```bash
   uvicorn app.api.main:app --reload
   ```

Optional sanity check against the running stack:
```bash
python scripts/adversarial_test.py
```

## Example Request & Response

Submit a solution:
```bash
curl -X POST http://localhost:8000/submit \
  -H "Content-Type: application/json" \
  -d '{"problem_id":"sum-two","language":"python","code":"a, b = map(int, input().split())\nprint(a + b)"}'
```

Response (`202 Accepted`):
```json
{
  "submission_id": "85637c2e-c963-49aa-97c5-5945c7d9a9b7",
  "status": "QUEUED"
}
```

Poll the result:
```bash
curl http://localhost:8000/submissions/85637c2e-c963-49aa-97c5-5945c7d9a9b7
```

Response (`200 OK`):
```json
{
  "submission_id": "85637c2e-c963-49aa-97c5-5945c7d9a9b7",
  "status": "COMPLETED",
  "verdict": "AC",
  "passed_count": 3,
  "total_count": 3,
  "execution_time_ms": 2153,
  "stderr": ""
}
```

## Security & Known Limitations

- **Shared kernel:** Hardened Docker flags (`65534:65534`, `--cap-drop=ALL`, `--security-opt=no-new-privileges`, `--network none`, `--read-only`, `--memory`/`--memory-swap 128m`, `--cpus 0.5`, `--pids-limit 50`) provide practical risk reduction, not full multi-tenant isolation. Do **not** expose this directly to the public internet without a stronger sandbox runtime such as **gVisor** or **Firecracker**.
- **Unknown `submission_id` values** report `"status": "QUEUED"` due to default Celery `PENDING` behavior.
- **Timing includes startup overhead:** `execution_time_ms` is the sum across all test cases and includes Docker container startup time (~150–400 ms on Linux; ~0.6–2.5 s on Windows Docker Desktop).
- **No relational database:** Results expire from Redis after 24 hours; rare mid-job crashes rely on `task_acks_late` / `task_reject_on_worker_lost`.
- **Stderr leakage:** Certain runtime errors could expose hidden test inputs via truncated `stderr`, which is accepted for local personal use.
