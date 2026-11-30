import duckdb
import pytest

from sqlglot import exp, parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify


def qualified(expression, schema):
    return qualify(expression, schema=schema, dialect="duckdb", identify=False)


@pytest.mark.parametrize(
    "kind, expected", [("SEMI", [(1,), (1,)]), ("ANTI", [(2,)])], ids=["semi", "anti"]
)
def test_using_semi_anti_join_keeps_left_key(assert_equivalent, schema, kind, expected):
    assert_equivalent(
        f"SELECT a FROM t {kind} JOIN u USING (a)",
        lambda e: qualified(e, schema),
        expected,
    )


@pytest.mark.parametrize("group", ["t.a", "1"], ids=["column", "ordinal"])
def test_having_prefers_grouped_input_over_colliding_aggregate_alias(
    assert_equivalent, schema, group
):
    assert_equivalent(
        f"SELECT t.a AS original, MAX(t.b) AS a FROM t GROUP BY {group} HAVING a = 1",
        lambda e: qualified(e, schema),
        [(1, 20)],
    )


def test_qualify_prefers_input_column_over_colliding_projection_alias(assert_equivalent, schema):
    assert_equivalent(
        "SELECT t.b AS a, ROW_NUMBER() OVER (ORDER BY t.a, t.b) AS rn "
        "FROM t QUALIFY a = 1",
        lambda e: qualified(e, schema),
        [(10, 1), (20, 2)],
    )


@pytest.mark.parametrize("projection", ["t.*", "u.*"])
def test_qualified_star_keeps_null_extended_using_key(
    assert_equivalent, schema, projection
):
    expected = (
        [(1, 10), (1, 20), (2, 20), (None, None)]
        if projection == "t.*"
        else [(1, 99), (1, 99), (None, None), (3, 88)]
    )
    assert_equivalent(
        f"SELECT {projection} FROM t FULL JOIN u USING (a)",
        lambda e: qualified(e, schema),
        expected,
    )


@pytest.mark.parametrize(
    "projection, expected",
    [
        ("*, *", [(1, 10, 99, 1, 10, 99), (1, 20, 99, 1, 20, 99)]),
        ("*, t.*", [(1, 10, 99, 1, 10), (1, 20, 99, 1, 20)]),
    ],
    ids=["repeated_unqualified", "unqualified_then_qualified"],
)
def test_using_key_deduplication_is_local_to_each_star(
    assert_equivalent, schema, projection, expected
):
    assert_equivalent(
        f"SELECT {projection} FROM t JOIN u USING (a)",
        lambda e: qualified(e, schema),
        expected,
    )


@pytest.mark.parametrize(
    "modifier, expected",
    [
        ("EXCLUDE (b)", [(1, 1, 10), (1, 1, 20), (2, 2, 20)]),
        ("REPLACE (42 AS b)", [(1, 42, 1, 10), (1, 42, 1, 20), (2, 42, 2, 20)]),
        ("RENAME (b AS c)", [(1, 10, 1, 10), (1, 20, 1, 20), (2, 20, 2, 20)]),
    ],
    ids=["exclude", "replace", "rename"],
)
def test_star_modifiers_do_not_leak_into_later_stars(
    assert_equivalent, schema, modifier, expected
):
    assert_equivalent(
        f"SELECT t.* {modifier}, t.* FROM t",
        lambda e: qualified(e, schema),
        expected,
    )


@pytest.mark.parametrize("clause", ["ORDER BY", "GROUP BY"])
def test_zero_is_not_a_valid_projection_ordinal(connection, schema, clause):
    sql = f"SELECT t.a AS a FROM t {clause} 0"
    with pytest.raises(duckdb.BinderException):
        connection.execute(sql)
    with pytest.raises(OptimizeError):
        qualified(parse_one(sql, read="duckdb"), schema)


def test_full_join_using_unqualified_star_still_coalesces_key(assert_equivalent, schema):
    assert_equivalent(
        "SELECT * FROM t FULL JOIN u USING (a)",
        lambda e: qualified(e, schema),
        [(1, 10, 99), (1, 20, 99), (2, 20, None), (3, None, 88)],
    )


def test_having_uses_aggregate_alias_when_input_is_not_grouped(assert_equivalent, schema):
    assert_equivalent(
        "SELECT MAX(t.b) AS a FROM t HAVING a = 20",
        lambda e: qualified(e, schema),
        [(20,)],
    )


def test_correlated_column_is_qualified_in_its_owning_scope(assert_equivalent, schema):
    result = assert_equivalent(
        "SELECT t.a AS a FROM t WHERE EXISTS "
        "(SELECT 1 FROM u WHERE u.a = t.a AND b = 99)",
        lambda e: qualified(e, schema),
        [(1,), (1,)],
    )
    inner = list(result.find_all(exp.Select))[1]
    assert any(c.table == "u" and c.name == "b" for c in inner.find_all(exp.Column))


def test_ambiguous_unqualified_column_is_rejected(schema):
    with pytest.raises(OptimizeError):
        qualified(parse_one("SELECT a FROM t JOIN u ON t.a = u.a"), schema)


def test_repeated_qualification_preserves_results_and_tree(assert_equivalent, schema):
    result = assert_equivalent(
        "SELECT t.a AS a, SUM(t.b) AS total FROM t GROUP BY t.a ORDER BY total DESC, a",
        lambda e: qualified(e, schema),
        [(1, 30), (2, 20)],
        ordered=True,
    )
    assert qualified(result.copy(), schema) == result


def test_bigquery_pivot_output_is_a_qualified_column_not_a_table_record(connection, schema):
    sql = "SELECT one FROM t PIVOT (SUM(b) FOR a IN (1 AS one, 2 AS two)) AS p"
    assert connection.execute(sql).fetchall() == [(30,)]
    result = qualify(
        parse_one(sql, read="bigquery"), schema=schema, dialect="bigquery", identify=False
    )
    assert connection.execute(result.sql("duckdb")).fetchall() == [(30,)]
    projection = result.expressions[0].unalias()
    assert isinstance(projection, exp.Column)
    assert projection.table == "p"
    assert projection.name == "one"
