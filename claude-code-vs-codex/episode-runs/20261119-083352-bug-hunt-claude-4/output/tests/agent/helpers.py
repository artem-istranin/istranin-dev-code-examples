import duckdb

from sqlglot import parse_one

SCHEMA = {
    "x": {"a": "INT", "b": "INT"},
    "y": {"b": "INT", "c": "INT"},
}


def duckdb_connection():
    con = duckdb.connect()
    con.execute("CREATE TABLE x AS SELECT * FROM (VALUES (1, 10), (2, 20), (3, 30), (NULL, 40)) t(a, b)")
    con.execute("CREATE TABLE y AS SELECT * FROM (VALUES (10, 100), (20, 200), (50, NULL)) t(b, c)")
    return con


def rows(con, sql):
    return sorted(map(repr, con.execute(sql).fetchall()))


def parse(sql, dialect=None):
    return parse_one(sql, read=dialect)
