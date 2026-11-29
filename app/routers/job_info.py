"""POST /api/job-info: read details from a job posting URL. Saves nothing."""
from fastapi import APIRouter
from pydantic import BaseModel, Field

from app import job_fetcher

router = APIRouter(prefix="/api/job-info", tags=["job-info"])


class JobInfoRequest(BaseModel):
    # A plain string, not HttpUrl: job_fetcher does the strict checks itself, and
    # an unsafe URL should give a friendly message instead of a 422.
    url: str = Field(min_length=1, max_length=job_fetcher.MAX_URL_LENGTH)


class JobInfoOut(BaseModel):
    company: str | None
    role: str | None
    location: str | None
    deadline: str | None  # YYYY-MM-DD
    message: str | None


# A plain `def` endpoint runs in FastAPI's thread pool, so the blocking network
# call does not freeze the server for other users.
@router.post("", response_model=JobInfoOut)
def fetch_job_info(payload: JobInfoRequest):
    return job_fetcher.fetch_job_info(payload.url)
