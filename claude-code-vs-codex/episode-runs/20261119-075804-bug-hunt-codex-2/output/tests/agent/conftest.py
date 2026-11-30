from collections import Counter

import duckdb
import pytest

from sqlglot import parse_one
from sqlglot.optimizer.qualify import qualify


@pytest.fixture
def db():
    with duckdb.connect(":memory:") as connection:
        connection.execute("CREATE TABLE t (a INTEGER, b INTEGER)")
        connection.execute("INSERT INTO t VALUES (1, 10), (1, 20), (2, 30)")
        connection.execute("CREATE TABLE u (a INTEGER, b INTEGER)")
        connection.execute("INSERT INTO u VALUES (1, 100), (3, 300)")
        connection.execute("CREATE TABLE empty_t (a INTEGER, b INTEGER)")
        yield connection


@pytest.fixture
def qualify_sql():
    schema = {name: {"a": "INTEGER", "b": "INTEGER"} for name in ("t", "u", "empty_t")}

    def qualify_query(sql):
        return qualify(
            parse_one(sql, read="duckdb"),
            schema=schema,
            dialect="duckdb",
            identify=False,
        )

    return qualify_query


@pytest.fixture
def check_query(db, qualify_sql):
    """Check qualification separately before applying an optional optimizer rule.

    Compare bags, including duplicate counts and NULLs. Compare order only when
    requested, and output names for tests of star expansion and column renaming.
    """

    def check(sql, rule=None, *, columns=False, ordered=False):
        cursor = db.execute(sql)
        expected_columns = [column[0] for column in cursor.description]
        expected = cursor.fetchall()
        expression = qualify_sql(sql)

        def assert_result(stage):
            generated = expression.sql("duckdb")
            try:
                cursor = db.execute(generated)
                actual_columns = [column[0] for column in cursor.description]
                actual = cursor.fetchall()
            except duckdb.Error as error:
                pytest.fail(f"{stage} produced invalid SQL:\n{generated}\n{error}")
            message = f"{stage}\nOriginal: {sql}\nRewritten: {generated}"
            if columns:
                assert actual_columns == expected_columns, message
            if ordered:
                assert actual == expected, message
            else:
                assert Counter(actual) == Counter(expected), message

        assert_result("qualify_columns")
        if rule is not None:
            expression = rule(expression)
            assert_result(rule.__name__)
        return expression

    return check
