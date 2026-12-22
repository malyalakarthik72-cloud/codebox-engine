import json
from pathlib import Path
from typing import Any

from app.core.config import settings
from app.runner.run_python import run_python
from app.worker.celery_app import celery_app

SEED_FILE = Path(__file__).resolve().parents[2] / "problems" / "seed.json"
MAX_RETURN_STDERR_CHARS = 4096

VERDICT_PRIORITY = {
    "TLE": 5,
    "MLE": 4,
    "OLE": 3,
    "RE": 2,
    "WA": 1,
    "AC": 0,
}


def _load_problem_test_cases(problem_id: str) -> list[dict[str, str]]:
    with SEED_FILE.open("r", encoding="utf-8") as f:
        problems = json.load(f)

    for problem in problems:
        if problem["problem_id"] == problem_id:
            return problem["test_cases"]

    raise ValueError(f"Unknown problem_id: {problem_id}")


def _classify_result(result: dict[str, Any], expected_output: str) -> str:
    if result["timed_out"]:
        return "TLE"
    if result["oom_killed"]:
        return "MLE"
    if result["output_limit_exceeded"]:
        return "OLE"
    if result["exit_code"] != 0:
        return "RE"
    if result["stdout"].strip() != expected_output.strip():
        return "WA"
    return "AC"


@celery_app.task(name="execute_submission")
def execute_submission(problem_id: str, language: str, code: str) -> dict[str, Any]:
    if language != "python":
        raise ValueError(f"Unsupported language: {language}")

    test_cases = _load_problem_test_cases(problem_id)
    total_count = len(test_cases)
    passed_count = 0
    total_time_ms = 0
    overall_verdict = "AC"
    captured_stderr = ""

    for tc in test_cases:
        res = run_python(
            code=code,
            stdin=tc["input"],
            timeout_ms=settings.exec_timeout_ms,
        )
        total_time_ms += int(res["execution_time_ms"])
        tc_verdict = _classify_result(res, tc["expected_output"])

        if tc_verdict == "AC":
            passed_count += 1
        else:
            if VERDICT_PRIORITY[tc_verdict] > VERDICT_PRIORITY[overall_verdict]:
                overall_verdict = tc_verdict
                if res["stderr"]:
                    captured_stderr = res["stderr"][:MAX_RETURN_STDERR_CHARS]
            elif not captured_stderr and res["stderr"]:
                captured_stderr = res["stderr"][:MAX_RETURN_STDERR_CHARS]

    return {
        "verdict": overall_verdict,
        "passed_count": passed_count,
        "total_count": total_count,
        "execution_time_ms": total_time_ms,
        "stderr": captured_stderr,
    }
