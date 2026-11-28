"""HTTP layer: paths, status codes and error responses. No SQL here."""
import sqlite3
from typing import Iterator, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from app import repository
from app.database import get_connection
from app.schemas import ApplicationCreate, ApplicationOut, ApplicationUpdate, Status

router = APIRouter(prefix="/api/applications", tags=["applications"])


def get_db() -> Iterator[sqlite3.Connection]:
    """Dependency: one connection per request, always closed afterwards."""
    conn = get_connection()
    try:
        yield conn
    finally:
        conn.close()


def _not_found(app_id: int) -> HTTPException:
    return HTTPException(status_code=404, detail=f"Application {app_id} not found")


@router.post("", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED)
def create_application(payload: ApplicationCreate, conn: sqlite3.Connection = Depends(get_db)):
    # mode="json" turns dates, enums and URLs into plain strings for SQLite.
    return repository.create_application(conn, payload.model_dump(mode="json"))


@router.get("", response_model=list[ApplicationOut])
def list_applications(
    status: Status | None = Query(None, description="Only this status"),
    search: str | None = Query(None, max_length=100, description="Text in company or role"),
    due_within_days: int | None = Query(None, ge=0, le=3650, description="Deadline in the next N days"),
    sort: Literal["created", "deadline"] = Query("created", description="Sort order"),
    conn: sqlite3.Connection = Depends(get_db),
):
    return repository.list_applications(
        conn,
        status=status.value if status else None,
        search=search,
        due_within_days=due_within_days,
        sort=sort,
    )


@router.get("/{app_id}", response_model=ApplicationOut)
def get_application(app_id: int, conn: sqlite3.Connection = Depends(get_db)):
    application = repository.get_application(conn, app_id)
    if application is None:
        raise _not_found(app_id)
    return application


@router.patch("/{app_id}", response_model=ApplicationOut)
def update_application(
    app_id: int, payload: ApplicationUpdate, conn: sqlite3.Connection = Depends(get_db)
):
    # exclude_unset=True: only fields the client actually sent are changed.
    changes = payload.model_dump(mode="json", exclude_unset=True)
    application = repository.update_application(conn, app_id, changes)
    if application is None:
        raise _not_found(app_id)
    return application


@router.delete("/{app_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_application(app_id: int, conn: sqlite3.Connection = Depends(get_db)):
    if not repository.delete_application(conn, app_id):
        raise _not_found(app_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
