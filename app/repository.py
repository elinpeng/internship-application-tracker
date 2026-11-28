"""All SQL lives here. Routes call these functions and never write SQL.

Every query uses ? placeholders (parameterized queries), so user input is
never pasted into the SQL text. That is what prevents SQL injection.
"""
import sqlite3
from datetime import datetime, timezone

# Whitelist of columns a client may set. Used when building UPDATE statements,
# so column names in SQL always come from this tuple, never from user input.
EDITABLE_COLUMNS = ("company", "role", "status", "deadline", "location", "job_url", "notes")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def create_application(conn: sqlite3.Connection, data: dict) -> dict:
    now = _now()
    values = {col: data.get(col) for col in EDITABLE_COLUMNS}
    cursor = conn.execute(
        """
        INSERT INTO applications
            (company, role, status, deadline, location, job_url, notes, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (*values.values(), now, now),
    )
    conn.commit()
    return get_application(conn, cursor.lastrowid)


def get_application(conn: sqlite3.Connection, app_id: int) -> dict | None:
    row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
    return dict(row) if row else None


def list_applications(conn: sqlite3.Connection) -> list[dict]:
    rows = conn.execute("SELECT * FROM applications ORDER BY created_at DESC, id DESC").fetchall()
    return [dict(row) for row in rows]


def update_application(conn: sqlite3.Connection, app_id: int, changes: dict) -> dict | None:
    if get_application(conn, app_id) is None:
        return None
    # Only whitelisted columns; values are still passed as parameters.
    fields = [col for col in changes if col in EDITABLE_COLUMNS]
    if fields:
        set_clause = ", ".join(f"{col} = ?" for col in fields)
        params = [changes[col] for col in fields] + [_now(), app_id]
        conn.execute(f"UPDATE applications SET {set_clause}, updated_at = ? WHERE id = ?", params)
        conn.commit()
    return get_application(conn, app_id)


def delete_application(conn: sqlite3.Connection, app_id: int) -> bool:
    cursor = conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
    conn.commit()
    return cursor.rowcount > 0
