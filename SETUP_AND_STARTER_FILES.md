# Setup & Starter Files (Before Handing to the AI)

## 1. Software Prerequisites
- **Python 3.11+**
- **Docker Desktop** running in the background
- **Git** initialized in your empty folder (`git init`)

Pre-pull the two images once so checkpoints don't stall on downloads:
```bash
docker pull python:3.12-alpine
docker pull redis:7-alpine
```

## 2. Create These 3 Starter Files in Your Project Root

### `.env.example`
```env
PORT=8000
REDIS_URL=redis://localhost:6379/0
EXEC_TIMEOUT_MS=2000
EXEC_STARTUP_BUFFER_MS=500
EXEC_MEMORY_LIMIT=128m
EXEC_CPU_LIMIT=0.5
EXEC_PIDS_LIMIT=50
EXEC_MAX_OUTPUT_BYTES=65536
```

### `.gitignore`
```gitignore
.venv/
__pycache__/
*.pyc
.env
tmp/
```

### `problems/seed.json`
```json
[
  {
    "problem_id": "sum-two",
    "title": "Sum of Two Numbers",
    "description": "Read two space-separated integers and print their sum.",
    "test_cases": [
      { "input": "2 3\n", "expected_output": "5" },
      { "input": "-4 10\n", "expected_output": "6" },
      { "input": "100 250\n", "expected_output": "350" }
    ]
  },
  {
    "problem_id": "reverse-string",
    "title": "Reverse a String",
    "description": "Read a single line of text and print it reversed.",
    "test_cases": [
      { "input": "hello\n", "expected_output": "olleh" },
      { "input": "python\n", "expected_output": "nohtyp" }
    ]
  },
  {
    "problem_id": "is-palindrome",
    "title": "Check Palindrome",
    "description": "Read a word and print YES if it is a palindrome, otherwise NO.",
    "test_cases": [
      { "input": "racecar\n", "expected_output": "YES" },
      { "input": "backend\n", "expected_output": "NO" }
    ]
  }
]
```

## 3. First Prompt to Send to Your AI Coding Tool
> "Read `PRD.md`, `ARCHITECTURE.md`, and `CHECKPOINTS.md`. Follow the rules in `CHECKPOINTS.md` strictly. Start with **Checkpoint 0 only**, run its verification gate, report the result, and stop for my confirmation."

After each passing checkpoint, commit to Git:
```bash
git add . && git commit -m "Complete Checkpoint X"
```