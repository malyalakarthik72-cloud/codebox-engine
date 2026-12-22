import os
import re
import subprocess
import sys
import time

import httpx

BASE_URL = os.getenv("API_BASE_URL", "http://localhost:8000").rstrip("/")
PROBLEM_ID = "sum-two"
POLL_INTERVAL_S = 0.5
POLL_TIMEOUT_S = 45.0

TESTS = [
    {
        "name": "normal",
        "code": "a, b = map(int, input().split())\nprint(a + b)",
        "expected": {"AC"},
    },
    {
        "name": "infinite_loop",
        "code": "while True: pass",
        "expected": {"TLE"},
    },
    {
        "name": "memory_hog",
        "code": "x = bytearray(256 * 1024 * 1024)",
        "expected": {"MLE", "RE"},
    },
    {
        "name": "network_call",
        "code": 'import urllib.request\nurllib.request.urlopen("https://example.com")',
        "expected": {"RE"},
    },
    {
        "name": "filesystem_write",
        "code": 'open("/test.txt", "w").write("x")',
        "expected": {"RE"},
    },
]


def submit_and_wait(client: httpx.Client, code: str) -> dict:
    resp = client.post(
        f"{BASE_URL}/submit",
        json={"problem_id": PROBLEM_ID, "language": "python", "code": code},
        timeout=10.0,
    )
    resp.raise_for_status()
    assert resp.status_code == 202, f"Expected 202, got {resp.status_code}"
    submission_id = resp.json()["submission_id"]

    deadline = time.monotonic() + POLL_TIMEOUT_S
    while time.monotonic() < deadline:
        poll = client.get(f"{BASE_URL}/submissions/{submission_id}", timeout=10.0)
        poll.raise_for_status()
        data = poll.json()
        if data["status"] in ("COMPLETED", "FAILED"):
            return data
        time.sleep(POLL_INTERVAL_S)

    raise TimeoutError(f"Timed out waiting for submission {submission_id}")


def check_leftover_containers() -> list[str]:
    ps = subprocess.run(
        ["docker", "ps", "-a", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
        check=True,
    )
    return [name for name in ps.stdout.splitlines() if re.match(r"^judge-[0-9a-f-]+$", name)]


def main() -> int:
    failures: list[str] = []

    with httpx.Client() as client:
        for test in TESTS:
            name = test["name"]
            result = submit_and_wait(client, test["code"])
            verdict = result.get("verdict")
            stderr = result.get("stderr", "")
            stderr_last = stderr.strip().splitlines()[-1] if stderr.strip() else ""

            passed = result["status"] == "COMPLETED" and verdict in test["expected"]
            if name == "normal" and passed:
                passed = result.get("passed_count") == result.get("total_count")
            if name == "memory_hog" and verdict == "RE":
                passed = "MemoryError" in stderr

            marker = "PASS" if passed else "FAIL"
            print(
                f"[{marker}] {name}: status={result['status']} verdict={verdict} "
                f"passed={result.get('passed_count')}/{result.get('total_count')} "
                f"time_ms={result.get('execution_time_ms')} stderr_last={stderr_last!r}"
            )
            if not passed:
                failures.append(f"{name}: expected {sorted(test['expected'])}, got {result}")

    leftover = check_leftover_containers()
    print(f"leftover_judge_containers={leftover}")
    if leftover:
        failures.append(f"Leftover judge containers: {leftover}")

    if failures:
        print("FAILED:")
        for item in failures:
            print(f"  - {item}")
        return 1

    print("ALL 5 ADVERSARIAL TESTS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
