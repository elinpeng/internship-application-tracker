"""All SQL lives here. Routes call these functions and never write SQL.

Every query uses ? placeholders (parameterized queries), so user input is
never pasted into the SQL text. That is what prevents SQL injection.
"""
import sqlite3
from datetime import date, datetime, timedelta, timezone

# Whitelist of columns a client may set. Used when building UPDATE statements,
# so column names in SQL always come from this tuple, never from user input.
EDITABLE_COLUMNS = ("company", "role", "status", "deadline", "location", "job_url", "notes")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _to_dict(row: sqlite3.Row) -> dict:
    """Convert a DB row to a dict and add the computed days_until_deadline.

    It is computed on every read instead of stored, because a stored value
    would be wrong again the next day.
    """
    result = dict(row)
    if result["deadline"]:
        deadline = date.fromisoformat(result["deadline"])
        result["days_until_deadline"] = (deadline - date.today()).days
    else:
        result["days_until_deadline"] = None
    return result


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
    return _to_dict(row) if row else None


def _escape_like(text: str) -> str:
    """Make % and _ in user input match literally inside a LIKE pattern."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def list_applications(
    conn: sqlite3.Connection,
    status: str | None = None,
    search: str | None = None,
    due_within_days: int | None = None,
    sort: str = "created",
) -> list[dict]:
    # The WHERE text is assembled only from fixed strings below. User values
    # go into `params` and are bound by sqlite3 through the ? placeholders.
    conditions: list[str] = []
    params: list = []

    if status:
        conditions.append("status = ?")
        params.append(status)

    if search:
        conditions.append("(company LIKE ? ESCAPE '\\' OR role LIKE ? ESCAPE '\\')")
        pattern = f"%{_escape_like(search.strip())}%"  # LIKE is case-insensitive for ASCII
        params.extend([pattern, pattern])

    if due_within_days is not None:
        today = date.today()
        last_day = today + timedelta(days=due_within_days)
        # ISO date strings compare correctly as text. NULL deadlines never match.
        conditions.append("deadline >= ? AND deadline <= ?")
        params.extend([today.isoformat(), last_day.isoformat()])

    where = f" WHERE {' AND '.join(conditions)}" if conditions else ""

    # Order is chosen from a fixed mapping, never taken from user input.
    if sort == "deadline":
        order = "deadline IS NULL, deadline ASC, id DESC"  # no-deadline rows last
    else:
        order = "created_at DESC, id DESC"

    rows = conn.execute(f"SELECT * FROM applications{where} ORDER BY {order}", params).fetchall()
    return [_to_dict(row) for row in rows]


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
