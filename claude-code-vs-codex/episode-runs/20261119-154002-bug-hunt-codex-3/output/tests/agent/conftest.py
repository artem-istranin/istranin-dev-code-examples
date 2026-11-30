from collections import Counter

import duckdb
import pytest

from sqlglot import parse_one


@pytest.fixture
def connection():
    with duckdb.connect() as connection:
        connection.execute("CREATE TABLE t(a INTEGER, b INTEGER)")
        connection.execute("INSERT INTO t VALUES (1, 10), (1, 20), (2, 20)")
        connection.execute("CREATE TABLE u(a INTEGER, b INTEGER)")
        connection.execute("INSERT INTO u VALUES (1, 99), (3, 88)")
        yield connection


@pytest.fixture
def schema():
    return {"t": {"a": "INT", "b": "INT"}, "u": {"a": "INT", "b": "INT"}}


@pytest.fixture
def assert_equivalent(connection):
    def check(sql, transform, expected, *, ordered=False):
        original = connection.execute(sql)
        names = [column[0] for column in original.description]
        before = original.fetchall()
        compare = list if ordered else Counter
        assert compare(before) == compare(expected), "Invalid test oracle for the original query"

        expression = parse_one(sql, read="duckdb")
        transformed = transform(expression)
        generated = transformed.sql("duckdb")
        try:
            result = connection.execute(generated)
        except duckdb.Error as error:
            pytest.fail(f"Optimizer produced invalid SQL:\n{generated}\n{error}")
        assert [column[0] for column in result.description] == names, generated
        assert compare(result.fetchall()) == compare(expected), generated
        return transformed

    return check
