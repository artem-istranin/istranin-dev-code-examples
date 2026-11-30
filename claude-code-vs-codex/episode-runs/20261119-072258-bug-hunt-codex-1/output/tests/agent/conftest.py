"""Small, local execution oracle for optimizer regression tests."""

import duckdb
import pytest

from sqlglot import parse_one
from sqlglot.optimizer.qualify import qualify


SCHEMA = {"t": {"a": "INT", "b": "INT"}, "u": {"a": "INT", "b": "INT"}}


@pytest.fixture
def db():
    connection = duckdb.connect(":memory:")
    connection.execute("CREATE TABLE t(a INTEGER, b INTEGER)")
    connection.execute("INSERT INTO t VALUES (1, 10), (1, 20), (2, 30)")
    connection.execute("CREATE TABLE u(a INTEGER, b INTEGER)")
    connection.execute("INSERT INTO u VALUES (1, 100), (3, 300)")
    try:
        yield connection
    finally:
        connection.close()


@pytest.fixture
def qualified():
    def build(sql):
        return qualify(
            parse_one(sql, read="duckdb"),
            schema=SCHEMA,
            dialect="duckdb",
            identify=False,
        )

    return build


@pytest.fixture
def equivalent(db):
    def compare(original, rewritten, *, ordered=False, names=False):
        original_result = db.execute(original)
        expected_names = [column[0] for column in original_result.description]
        expected = original_result.fetchall()
        actual_result = db.execute(rewritten)
        actual_names = [column[0] for column in actual_result.description]
        actual = actual_result.fetchall()
        if names:
            assert actual_names == expected_names, rewritten
        # Sorting, rather than converting to a set, preserves duplicate multiplicities.
        # repr also handles NULL and DuckDB's unhashable STRUCT results.
        if not ordered:
            expected = sorted(expected, key=repr)
            actual = sorted(actual, key=repr)
        assert actual == expected, f"Original: {original}\nRewritten: {rewritten}"

    return compare
