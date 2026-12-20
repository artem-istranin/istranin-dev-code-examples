import sqlite3
from collections.abc import Iterator

from fastapi import Request

from changelog.db import connection


def get_db(request: Request) -> Iterator[sqlite3.Connection]:
    yield from connection(request.app.state.settings.db_path)
