import sqlite3

from fastapi import APIRouter, Depends, Response

from changelog.dependencies import get_db
from changelog.entries import service
from changelog.entries.schemas import Entry, EntryCreate, EntryUpdate

router = APIRouter(prefix="/entries", tags=["entries"])


@router.get("")
def list_entries(
    conn: sqlite3.Connection = Depends(get_db),
) -> list[Entry]:
    return service.list_published(conn)


@router.get("/{entry_id}")
def get_entry(
    entry_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> Entry:
    return service.get_published(conn, entry_id)


@router.post("", status_code=201)
def create_entry(
    data: EntryCreate, conn: sqlite3.Connection = Depends(get_db)
) -> Entry:
    return service.create(conn, data)


@router.patch("/{entry_id}")
def update_entry(
    entry_id: int,
    data: EntryUpdate,
    conn: sqlite3.Connection = Depends(get_db),
) -> Entry:
    return service.update(conn, entry_id, data)


@router.post("/{entry_id}/publish")
def publish_entry(
    entry_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> Entry:
    return service.publish(conn, entry_id)


@router.delete("/{entry_id}", status_code=204)
def delete_entry(
    entry_id: int, conn: sqlite3.Connection = Depends(get_db)
) -> Response:
    service.delete(conn, entry_id)
    return Response(status_code=204)
