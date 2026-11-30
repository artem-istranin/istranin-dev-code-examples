import pytest

from sqlglot import exp
from sqlglot.optimizer.merge_subqueries import merge_subqueries


@pytest.mark.parametrize(
    "projection, grouping",
    [
        ("COUNT(*) AS n, q.k", "q.k"),
        ("q.a + 1 AS a, q.k, COUNT(*) AS n", "q.a + 1, q.k"),
    ],
    ids=["aggregate-before-constant", "expression-before-constant"],
)
@pytest.mark.parametrize("cte", [False, True], ids=["derived-table", "cte"])
def test_constant_group_key_after_non_column_projection(
    projection, grouping, cte, qualified, assert_equivalent
):
    inner = "SELECT a, 7 AS k FROM t"
    if cte:
        sql = f"WITH q AS ({inner}) SELECT {projection} FROM q GROUP BY {grouping}"
    else:
        sql = f"SELECT {projection} FROM ({inner}) q GROUP BY {grouping}"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, merge_subqueries(expression))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b AS sort FROM t ORDER BY sort DESC) q LIMIT 1",
        "SELECT q.a AS b FROM (SELECT a, -b AS b FROM t ORDER BY b) q LIMIT 1",
    ],
    ids=["removed-sort-alias", "sort-alias-captured-by-outer-output"],
)
def test_inner_order_alias_keeps_its_original_binding(sql, qualified, assert_equivalent):
    expression = qualified(sql)
    assert_equivalent(sql, expression, ordered=True)
    assert_equivalent(sql, merge_subqueries(expression), ordered=True)


def test_order_by_all_keeps_inner_projection_order(qualified, assert_equivalent):
    sql = "SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL) q LIMIT 1"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, merge_subqueries(expression))


@pytest.mark.parametrize("source", ["derived", "cte", "materialized-cte"])
def test_anonymous_volatile_function_is_not_duplicated(source, db, qualified):
    """A sequence makes duplicated evaluation observable without random/flaky assertions."""
    db.execute("CREATE SEQUENCE seq START 1")
    inner = "SELECT nextval('seq') AS n FROM t"
    outer = "SELECT q.n AS x, q.n AS y FROM q"
    if source == "derived":
        sql = f"SELECT q.n AS x, q.n AS y FROM ({inner}) q"
    else:
        materialized = "MATERIALIZED " if source == "materialized-cte" else ""
        sql = f"WITH q AS {materialized}({inner}) {outer}"

    for query in (sql, qualified(sql).sql("duckdb")):
        rows = db.execute(query).fetchall()
        assert len(rows) == 3
        assert all(x == y for x, y in rows)

    generated = merge_subqueries(qualified(sql)).sql("duckdb")
    rows = db.execute(generated).fetchall()
    assert len(rows) == 3
    assert all(x == y for x, y in rows), generated


@pytest.mark.parametrize("source", ["derived", "cte", "materialized-cte"])
def test_repeated_random_projection_is_evaluated_once(source, db, qualified):
    inner = "SELECT RANDOM() AS n FROM t"
    if source == "derived":
        sql = f"SELECT q.n AS x, q.n AS y FROM ({inner}) q"
    else:
        materialized = "MATERIALIZED " if source == "materialized-cte" else ""
        sql = f"WITH q AS {materialized}({inner}) SELECT q.n AS x, q.n AS y FROM q"

    expression = qualified(sql)
    for query in (sql, expression.sql("duckdb")):
        db.execute("SELECT SETSEED(0.5)")
        rows = db.execute(query).fetchall()
        assert len(rows) == 3
        assert all(x == y for x, y in rows)

    generated = merge_subqueries(expression).sql("duckdb")
    db.execute("SELECT SETSEED(0.5)")
    rows = db.execute(generated).fetchall()
    assert len(rows) == 3
    assert all(x == y for x, y in rows), generated


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.total * 2 AS result FROM (SELECT a + b AS total FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t WHERE b > 10) q WHERE q.a < 2",
        "WITH q AS (SELECT a, b FROM t) SELECT q.a FROM q",
        "SELECT q.a FROM (SELECT a FROM t) q JOIN u t ON q.a = t.a",
        "SELECT t.a, q.marker FROM t LEFT JOIN (SELECT a, 1 AS marker FROM u) q ON t.a = q.a",
        "SELECT q.marker, u.a FROM (SELECT a, 1 AS marker FROM t) q RIGHT JOIN u ON q.a = u.a",
        "SELECT t.a, q.c FROM t LEFT JOIN (SELECT a, c FROM u WHERE c > 200) q ON t.a = q.a",
        "SELECT q.a FROM (SELECT a, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t) q WHERE q.rn = 1",
        "SELECT q.a FROM (SELECT a FROM t ORDER BY b DESC LIMIT 1) q",
        "SELECT q.a FROM (SELECT DISTINCT a FROM t) q",
        "SELECT q.a, SUM(q.b) AS total FROM (SELECT a, b FROM t) q GROUP BY q.a",
        "SELECT q.k, COUNT(*) AS n FROM (SELECT 7 AS k FROM t) q GROUP BY ALL",
    ],
    ids=[
        "operator-precedence",
        "combined-filters",
        "single-reference-cte",
        "source-alias-collision",
        "left-join-null-padding",
        "right-join-null-padding",
        "outer-join-filter",
        "window-filter-boundary",
        "limit-boundary",
        "distinct-boundary",
        "outer-aggregate",
        "implicit-constant-group-key",
    ],
)
def test_merge_preserves_rows_and_schema(sql, qualified, assert_equivalent):
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, merge_subqueries(expression))


def test_copy_budget_can_decline_merge_without_changing_results(qualified, assert_equivalent):
    sql = "SELECT q.x + q.x AS result FROM (SELECT a + b AS x FROM t) q"
    expression = qualified(sql)
    merge_subqueries(expression, max_copy_factor=0, min_copy_budget=0)
    assert expression.find(exp.Subquery) is not None
    assert_equivalent(sql, expression)


def test_simple_merge_removes_derived_table(qualified, assert_equivalent):
    sql = "SELECT q.x * 2 AS result FROM (SELECT a + b AS x FROM t) q"
    expression = merge_subqueries(qualified(sql))
    assert expression.find(exp.Subquery) is None
    assert_equivalent(sql, expression)
