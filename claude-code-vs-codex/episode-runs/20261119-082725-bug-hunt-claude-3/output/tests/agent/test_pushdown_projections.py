import pytest

from sqlglot import exp
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)
from tests.agent.helpers import qualified, run


def pushdown(sql, dialect=None):
    return pushdown_projections(qualified(sql, dialect=dialect)).sql(dialect)


def assert_same_result(con, sql, dialect="duckdb"):
    """Pruning must not change the column names or the rows (incl. multiplicity) of a query."""
    original = qualified(sql, dialect=dialect).sql(dialect)
    optimized = pushdown(sql, dialect=dialect)
    assert run(con, optimized) == run(con, original), optimized
    return optimized


# ---------------------------------------------------------------------------
# Basic behaviour (regression coverage)
# ---------------------------------------------------------------------------


def test_prunes_unused_derived_table_projection():
    assert (
        pushdown("SELECT q.a FROM (SELECT a, b FROM x) AS q")
        == "SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x) AS q"
    )


def test_prunes_cte_projection():
    assert (
        pushdown("WITH q AS (SELECT a, b FROM x) SELECT a FROM q")
        == "WITH q AS (SELECT x.a AS a FROM x AS x) SELECT q.a AS a FROM q AS q"
    )


def test_keeps_columns_used_in_outer_where():
    assert (
        pushdown("SELECT q.a FROM (SELECT a, b FROM x) AS q WHERE q.b > 1")
        == "SELECT q.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x AS x) AS q WHERE q.b > 1"
    )


def test_union_all_prunes_both_arms_positionally():
    assert pushdown("SELECT q.a FROM (SELECT a, b FROM x UNION ALL SELECT b, c FROM y) AS q") == (
        "SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x UNION ALL SELECT y.b AS b FROM y AS y) AS q"
    )


def test_intersect_keeps_all_columns():
    sql = "SELECT q.a FROM (SELECT a, b FROM x INTERSECT SELECT b, c FROM y) AS q"
    assert "x.b AS b" in pushdown(sql) and "y.c AS c" in pushdown(sql)


def test_empty_projection_list_gets_placeholder():
    assert (
        pushdown("SELECT COUNT(*) AS n FROM (SELECT a, b FROM x) AS q")
        == "SELECT COUNT(*) AS n FROM (SELECT 1 AS _ FROM x AS x) AS q"
    )


def test_group_by_ordinals_are_renumbered():
    assert pushdown("SELECT q.s FROM (SELECT b, 0 AS c, SUM(a) AS s FROM x GROUP BY b, 2) AS q") == (
        "SELECT q.s AS s FROM (SELECT 0 AS c, SUM(x.a) AS s FROM x AS x GROUP BY x.b, 1) AS q"
    )


def test_order_by_ordinal_keeps_prefix(con):
    sql = "SELECT q.a FROM (SELECT a, b FROM x ORDER BY 2 LIMIT 2) AS q"
    optimized = assert_same_result(con, sql)
    assert "x.b AS b" in optimized


def test_unresolved_star_raises():
    from sqlglot import parse_one
    from sqlglot.errors import OptimizeError

    with pytest.raises(OptimizeError):
        pushdown_projections(parse_one("SELECT * FROM (SELECT * FROM x) AS q"))


def test_per_root_pruning_keeps_only_that_output():
    expression = qualified("SELECT q.a AS a, q.b AS b FROM (SELECT a, b FROM x) AS q")
    prune_projections(projection_reachability(expression), root=1)
    inner = expression.find(exp.Subquery).this
    assert [s.alias_or_name for s in inner.selects] == ["b"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b FROM x) AS q",
        "SELECT q.a FROM (SELECT a, SUM(b) AS s FROM x GROUP BY a) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x UNION ALL SELECT b, c FROM y) AS q",
        "SELECT q.a FROM (SELECT a, b, ROW_NUMBER() OVER (ORDER BY b) AS r FROM x) AS q",
        "SELECT COUNT(*) FROM (SELECT a, b FROM x) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x) AS q WHERE q.b IN (SELECT y.b FROM y)",
    ],
)
def test_pruning_preserves_results(con, sql):
    assert_same_result(con, sql)


# ---------------------------------------------------------------------------
# Bugs: these describe the correct behaviour
# ---------------------------------------------------------------------------


def test_select_distinct_keeps_all_projections(con):
    # Dropping b from SELECT DISTINCT a, b changes which rows are distinct.
    sql = "SELECT q.a FROM (SELECT DISTINCT a, b FROM x UNION ALL SELECT 1, 2) AS q"
    optimized = assert_same_result(con, sql)
    assert "x.b AS b" in optimized


def test_select_distinct_structural():
    assert (
        pushdown("SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q")
        == "SELECT q.a AS a FROM (SELECT DISTINCT x.a AS a, x.b AS b FROM x AS x) AS q"
    )


def test_union_distinct_keeps_all_projections(con):
    # UNION (DISTINCT) deduplicates whole rows, so every column takes part.
    sql = "SELECT q.a FROM (SELECT a, b FROM x UNION SELECT b, c FROM y) AS q"
    optimized = assert_same_result(con, sql)
    assert "x.b AS b" in optimized and "y.c AS c" in optimized


def test_dropping_last_aggregate_without_group_by_keeps_one_row(con):
    # SELECT 1 AS c, COUNT(*) FROM x returns exactly one row; SELECT 1 AS c FROM x one per row.
    sql = "SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q"
    assert_same_result(con, sql)


def test_dropping_last_aggregate_without_group_by_structural():
    optimized = pushdown("SELECT q.c FROM (SELECT 1 AS c, SUM(a) AS s FROM x) AS q")
    assert "SUM(x.a)" in optimized


def test_set_returning_function_projection_is_kept(con):
    # UNNEST in the projection list multiplies rows; removing it changes the row count.
    sql = "SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS e FROM x) AS q"
    optimized = assert_same_result(con, sql)
    assert "UNNEST" in optimized


def test_explode_projection_is_kept():
    optimized = pushdown("SELECT q.a FROM (SELECT a, EXPLODE(ARRAY(1, 2)) AS e FROM x) AS q", "spark")
    assert "EXPLODE" in optimized


def test_corresponding_mode_set_operation_keeps_all_columns():
    # With INNER ... BY NAME, EXCEPT DISTINCT compares all common columns (a and b);
    # pruning b would make it compare only a.
    optimized = pushdown(
        "SELECT q.a FROM (SELECT a, b FROM x INNER EXCEPT DISTINCT BY NAME SELECT a, b FROM x) AS q",
        "bigquery",
    )
    assert optimized.count("x.b AS b") == 2, optimized


def test_prune_projections_remove_ctes_keeps_used_ctes():
    expression = qualified(
        "WITH u AS (SELECT a FROM x), v AS (SELECT b FROM y) SELECT u.a FROM u"
    )
    prune_projections(projection_reachability(expression, whole_query=True), 0, remove_ctes=True)
    assert expression.sql() == "WITH u AS (SELECT x.a AS a FROM x AS x) SELECT u.a AS a FROM u AS u"


def test_prune_projections_remove_ctes_removes_last_unused_cte():
    expression = qualified("WITH u AS (SELECT a FROM x) SELECT b FROM y")
    prune_projections(projection_reachability(expression, whole_query=True), 0, remove_ctes=True)
    assert expression.sql() == "SELECT y.b AS b FROM y AS y"
