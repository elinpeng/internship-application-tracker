"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.database import init_db
from app.routers import applications, job_info


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once at startup, before the app accepts requests.
    init_db()
    yield


STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="Internship Application Tracker", lifespan=lifespan)

app.include_router(applications.router)
app.include_router(job_info.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness/readiness check used later by Docker and Kubernetes."""
    return {"status": "ok"}


# Static assets (CSS, JS) are served under /static; the page itself at "/".
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", include_in_schema=False)
def index() -> FileResponse:
    return FileResponse(STATIC_DIR / "index.html")
