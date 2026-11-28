"""SQLite connection and table creation, using the standard sqlite3 module."""
import sqlite3
from pathlib import Path

from app.config import get_database_path

# The CHECK constraint is a second guard behind API validation: even if
# something bypasses the API, the database refuses an unknown status.
CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS applications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    company    TEXT NOT NULL,
    role       TEXT NOT NULL,
    status     TEXT NOT NULL DEFAULT 'wishlist'
               CHECK (status IN ('wishlist', 'applied', 'interview',
                                 'offer', 'rejected', 'withdrawn')),
    deadline   TEXT,
    location   TEXT,
    job_url    TEXT,
    notes      TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""


def get_connection() -> sqlite3.Connection:
    """Open a new connection. Callers are responsible for closing it."""
    path = Path(get_database_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI may open the connection (dependency) and
    # use it (endpoint) in different worker threads. That is safe here because
    # each request gets its own connection and uses it sequentially.
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["company"]
    return conn


def init_db() -> None:
    """Create the applications table if it does not exist yet."""
    conn = get_connection()
    try:
        conn.execute(CREATE_TABLE_SQL)
        conn.commit()
    finally:
        conn.close()
