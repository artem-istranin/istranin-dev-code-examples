import sqlite3
from datetime import UTC, datetime


def _now() -> str:
    return datetime.now(UTC).isoformat()


def list_published(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM entries WHERE published_at IS NOT NULL"
        " ORDER BY published_at DESC, id DESC"
    ).fetchall()


def get(
    conn: sqlite3.Connection, entry_id: int
) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM entries WHERE id = ?", (entry_id,)
    ).fetchone()


def insert(
    conn: sqlite3.Connection, version: str, title: str, body: str
) -> int:
    cur = conn.execute(
        "INSERT INTO entries (version, title, body, created_at)"
        " VALUES (?, ?, ?, ?)",
        (version, title, body, _now()),
    )
    return cur.lastrowid


def update(
    conn: sqlite3.Connection, entry_id: int, fields: dict
) -> None:
    if not fields:
        return
    assignments = ", ".join(f"{name} = ?" for name in fields)
    conn.execute(
        f"UPDATE entries SET {assignments} WHERE id = ?",
        (*fields.values(), entry_id),
    )


def mark_published(conn: sqlite3.Connection, entry_id: int) -> None:
    conn.execute(
        "UPDATE entries SET published_at = ? WHERE id = ?",
        (_now(), entry_id),
    )


def delete(conn: sqlite3.Connection, entry_id: int) -> None:
    conn.execute("DELETE FROM entries WHERE id = ?", (entry_id,))
