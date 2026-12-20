import sqlite3

from changelog.entries import repository
from changelog.entries.schemas import Entry, EntryCreate, EntryUpdate
from changelog.errors import Conflict, NotFound


def _require(conn: sqlite3.Connection, entry_id: int) -> sqlite3.Row:
    row = repository.get(conn, entry_id)
    if row is None:
        raise NotFound(f"Entry {entry_id} not found")
    return row


def list_published(conn: sqlite3.Connection) -> list[Entry]:
    return [
        Entry(**dict(row)) for row in repository.list_published(conn)
    ]


def get_published(conn: sqlite3.Connection, entry_id: int) -> Entry:
    row = _require(conn, entry_id)
    if row["published_at"] is None:
        raise NotFound(f"Entry {entry_id} not found")
    return Entry(**dict(row))


def create(conn: sqlite3.Connection, data: EntryCreate) -> Entry:
    entry_id = repository.insert(
        conn, data.version, data.title, data.body
    )
    return Entry(**dict(_require(conn, entry_id)))


def update(
    conn: sqlite3.Connection, entry_id: int, data: EntryUpdate
) -> Entry:
    _require(conn, entry_id)
    repository.update(
        conn, entry_id, data.model_dump(exclude_unset=True)
    )
    return Entry(**dict(_require(conn, entry_id)))


def publish(conn: sqlite3.Connection, entry_id: int) -> Entry:
    row = _require(conn, entry_id)
    if row["published_at"] is not None:
        raise Conflict(f"Entry {entry_id} is already published")
    repository.mark_published(conn, entry_id)
    return Entry(**dict(_require(conn, entry_id)))


def delete(conn: sqlite3.Connection, entry_id: int) -> None:
    _require(conn, entry_id)
    repository.delete(conn, entry_id)
