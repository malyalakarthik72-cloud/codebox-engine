from typing import Literal, Optional

from pydantic import BaseModel


class ProblemOut(BaseModel):
    problem_id: str
    title: str
    description: str


class SubmitRequest(BaseModel):
    problem_id: str
    language: Literal["python"]
    code: str


class SubmitResponse(BaseModel):
    submission_id: str
    status: Literal["QUEUED"]


class SubmissionStatusResponse(BaseModel):
    submission_id: str
    status: Literal["QUEUED", "RUNNING", "COMPLETED", "FAILED"]
    verdict: Optional[str] = None
    passed_count: Optional[int] = None
    total_count: Optional[int] = None
    execution_time_ms: Optional[int] = None
    stderr: Optional[str] = None
