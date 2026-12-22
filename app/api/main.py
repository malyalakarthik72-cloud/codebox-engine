import json
from pathlib import Path

from celery.result import AsyncResult
from fastapi import FastAPI, HTTPException, status

from app.api.schemas import (
    ProblemOut,
    SubmissionStatusResponse,
    SubmitRequest,
    SubmitResponse,
)
from app.worker.celery_app import celery_app
from app.worker.tasks import execute_submission

SEED_FILE = Path(__file__).resolve().parents[2] / "problems" / "seed.json"

STATE_MAP = {
    "PENDING": "QUEUED",
    "STARTED": "RUNNING",
    "SUCCESS": "COMPLETED",
    "FAILURE": "FAILED",
}

app = FastAPI(title="Mini Online Judge")


def _load_public_problems() -> list[ProblemOut]:
    with SEED_FILE.open("r", encoding="utf-8") as f:
        problems = json.load(f)

    return [
        ProblemOut(
            problem_id=p["problem_id"],
            title=p["title"],
            description=p["description"],
        )
        for p in problems
    ]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/problems", response_model=list[ProblemOut])
def list_problems() -> list[ProblemOut]:
    return _load_public_problems()


@app.post(
    "/submit",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=SubmitResponse,
)
def submit_code(payload: SubmitRequest) -> SubmitResponse:
    problem_ids = {p.problem_id for p in _load_public_problems()}
    if payload.problem_id not in problem_ids:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown problem_id: {payload.problem_id}",
        )

    task = execute_submission.delay(
        payload.problem_id,
        payload.language,
        payload.code,
    )
    return SubmitResponse(submission_id=task.id, status="QUEUED")


@app.get(
    "/submissions/{submission_id}",
    response_model=SubmissionStatusResponse,
    response_model_exclude_none=True,
)
def get_submission(submission_id: str) -> SubmissionStatusResponse:
    result = AsyncResult(submission_id, app=celery_app)
    mapped_status = STATE_MAP.get(result.state, "QUEUED")

    if mapped_status == "COMPLETED" and isinstance(result.result, dict):
        data = result.result
        return SubmissionStatusResponse(
            submission_id=submission_id,
            status="COMPLETED",
            verdict=data.get("verdict"),
            passed_count=data.get("passed_count"),
            total_count=data.get("total_count"),
            execution_time_ms=data.get("execution_time_ms"),
            stderr=data.get("stderr", ""),
        )

    if mapped_status == "FAILED":
        return SubmissionStatusResponse(
            submission_id=submission_id,
            status="FAILED",
            stderr=str(result.result)[:4096] if result.result is not None else "",
        )

    return SubmissionStatusResponse(
        submission_id=submission_id,
        status=mapped_status,
    )
