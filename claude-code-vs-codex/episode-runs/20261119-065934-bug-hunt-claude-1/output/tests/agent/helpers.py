import duckdb

from sqlglot import parse_one
from sqlglot.optimizer.qualify import qualify

SCHEMA = {
    "x": {"a": "INT", "b": "INT"},
    "y": {"b": "INT", "c": "INT"},
    "z": {"c": "INT", "d": "INT"},
}


def qualified(sql, dialect="duckdb", schema=SCHEMA, **kwargs):
    return qualify(parse_one(sql, read=dialect), schema=schema, dialect=dialect, **kwargs)


def duckdb_connection():
    con = duckdb.connect()
    con.execute("CREATE TABLE x AS SELECT * FROM (VALUES (1, 1), (2, 2), (2, 3), (NULL, 4), (5, NULL)) t(a, b)")
    con.execute("CREATE TABLE y AS SELECT * FROM (VALUES (1, 10), (2, 20), (2, 21), (7, 70)) t(b, c)")
    con.execute("CREATE TABLE z AS SELECT * FROM (VALUES (10, 100), (20, 200), (99, 990)) t(c, d)")
    return con


def run(con, sql):
    """Returns (column count, rows as a sorted multiset) so results can be compared order-insensitively."""
    cursor = con.execute(sql)
    rows = cursor.fetchall()
    return len(cursor.description), sorted(rows, key=repr)
