import duckdb
import sqlglot
from sqlglot.optimizer.qualify import qualify

SCHEMA = {
    "x": {"a": "INT", "b": "INT"},
    "y": {"b": "INT", "c": "INT"},
    "z": {"c": "INT", "d": "INT"},
}

DATA = {
    "x": [(1, 10), (1, 10), (1, 11), (2, 20), (3, None)],
    "y": [(10, 100), (20, 200), (20, 201), (None, 300)],
    "z": [(100, 1000), (201, 2010), (999, 9990)],
}


def qualified(sql, dialect=None, schema=SCHEMA, **kwargs):
    return qualify(
        sqlglot.parse_one(sql, read=dialect),
        schema=schema,
        dialect=dialect,
        quote_identifiers=False,
        **kwargs,
    )


def duckdb_connection():
    con = duckdb.connect()
    for table, columns in SCHEMA.items():
        con.execute(f"CREATE TABLE {table} ({', '.join(f'{c} {t}' for c, t in columns.items())})")
        for row in DATA[table]:
            con.execute(
                f"INSERT INTO {table} VALUES ({', '.join('?' for _ in row)})", list(row)
            )
    return con


def run(con, sql):
    """Return (column names, sorted rows) of a query."""
    cursor = con.execute(sql)
    names = [d[0] for d in cursor.description]
    rows = sorted(cursor.fetchall(), key=repr)
    return names, rows
