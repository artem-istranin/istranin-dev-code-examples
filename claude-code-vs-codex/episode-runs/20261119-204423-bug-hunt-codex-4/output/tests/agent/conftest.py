from collections import Counter

import duckdb
import pytest

from sqlglot import parse_one
from sqlglot.optimizer.qualify import qualify


SCHEMA = {
    "t": {"a": "INT", "b": "INT"},
    "u": {"a": "INT", "c": "INT"},
}


@pytest.fixture
def db():
    connection = duckdb.connect()
    connection.execute("CREATE TABLE t(a INTEGER, b INTEGER)")
    connection.execute("INSERT INTO t VALUES (1, 10), (1, 20), (2, 30)")
    connection.execute("CREATE TABLE u(a INTEGER, c INTEGER)")
    connection.execute("INSERT INTO u VALUES (2, 200), (3, 300), (NULL, 400)")
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def qualified():
    def build(sql, dialect="duckdb"):
        return qualify(parse_one(sql, read=dialect), schema=SCHEMA, dialect=dialect)

    return build


@pytest.fixture
def assert_equivalent(db):
    def compare(sql, expression, *, ordered=False):
        original = db.execute(sql)
        names = [column[0] for column in original.description]
        expected = original.fetchall()
        generated = expression.sql("duckdb")
        result = db.execute(generated)
        actual_names = [column[0] for column in result.description]
        actual = result.fetchall()
        assert actual_names == names, generated
        if ordered:
            assert actual == expected, generated
        else:
            # SQL has bag semantics: duplicate counts and NULL values both matter.
            assert Counter(actual) == Counter(expected), generated

    return compare
