"""FastAPI application entry point."""
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.database import init_db
from app.routers import applications


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Runs once at startup, before the app accepts requests.
    init_db()
    yield


app = FastAPI(title="Internship Application Tracker", lifespan=lifespan)

app.include_router(applications.router)


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness/readiness check used later by Docker and Kubernetes."""
    return {"status": "ok"}
