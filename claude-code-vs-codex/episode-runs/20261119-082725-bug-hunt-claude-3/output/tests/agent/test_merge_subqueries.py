import pytest

from sqlglot.optimizer.merge_subqueries import merge_subqueries
from tests.agent.helpers import qualified, run


def merge(sql, dialect=None, **kwargs):
    return merge_subqueries(qualified(sql, dialect=dialect), **kwargs).sql(dialect)


def assert_same_result(con, sql):
    original = qualified(sql, dialect="duckdb").sql("duckdb")
    optimized = merge_subqueries(qualified(sql, dialect="duckdb")).sql("duckdb")
    assert run(con, optimized) == run(con, original), optimized
    return optimized


# ---------------------------------------------------------------------------
# Basic behaviour (regression coverage)
# ---------------------------------------------------------------------------


def test_merges_simple_derived_table():
    assert merge("SELECT q.a FROM (SELECT x.a AS a FROM x) AS q") == "SELECT x.a AS a FROM x AS x"


def test_merges_single_use_cte():
    assert (
        merge("WITH q AS (SELECT a FROM x WHERE b > 1) SELECT q.a FROM q")
        == "SELECT x.a AS a FROM x AS x WHERE x.b > 1"
    )


def test_does_not_merge_cte_used_twice():
    merged = merge("WITH q AS (SELECT a FROM x) SELECT q1.a FROM q AS q1 JOIN q AS q2 ON q1.a = q2.a")
    assert merged.startswith("WITH q AS")


def test_leave_tables_isolated():
    sql = "SELECT q.a FROM (SELECT x.a AS a FROM x) AS q CROSS JOIN y"
    assert "(SELECT" in merge(sql, leave_tables_isolated=True)
    assert "(SELECT" not in merge(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT x.a AS a FROM x LIMIT 1) AS q",
        "SELECT q.a FROM (SELECT DISTINCT x.a AS a FROM x) AS q",
        "SELECT q.a FROM (SELECT x.a AS a FROM x GROUP BY x.a) AS q",
        "SELECT q.s FROM (SELECT SUM(x.a) AS s FROM x) AS q",
        "SELECT q.r FROM (SELECT ROW_NUMBER() OVER (ORDER BY x.a) AS r FROM x) AS q WHERE q.r > 1",
    ],
)
def test_unmergeable_subqueries_are_kept(sql):
    assert "(SELECT" in merge(sql)


def test_wraps_merged_expression_to_preserve_precedence():
    assert (
        merge("SELECT q.s * 2 AS r FROM (SELECT x.a + x.b AS s FROM x) AS q")
        == "SELECT (x.a + x.b) * 2 AS r FROM x AS x"
    )


def test_constant_under_left_join_is_not_merged():
    # Merging would turn the NULL-extended q.one into a constant 1.
    sql = "SELECT x.a, q.one FROM x LEFT JOIN (SELECT y.b AS b, 1 AS one FROM y) AS q ON x.b = q.b"
    assert "(SELECT" in merge(sql)


def test_inner_where_with_outer_right_join_is_not_merged():
    sql = "SELECT q.b FROM (SELECT y.b AS b FROM y WHERE y.c > 100) AS q FULL JOIN x ON x.b = q.b"
    assert "(SELECT" in merge(sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT x.a AS a FROM x WHERE x.b > 10) AS q",
        "SELECT q.a, COUNT(*) AS n FROM (SELECT x.a AS a FROM x WHERE x.b >= 10) AS q GROUP BY q.a",
        "SELECT x.a, q.c FROM x JOIN (SELECT y.b AS b, y.c AS c FROM y WHERE y.c > 100) AS q ON x.b = q.b",
        "SELECT x.a, q.c FROM x LEFT JOIN (SELECT y.b AS b, y.c + 1 AS c FROM y) AS q ON x.b = q.b",
        "SELECT x.a, q.one FROM x LEFT JOIN (SELECT y.b AS b, 1 AS one FROM y) AS q ON x.b = q.b",
        "SELECT q.c, COUNT(*) AS n FROM (SELECT 1 AS c, x.a AS a FROM x) AS q GROUP BY q.c",
    ],
)
def test_merge_preserves_results(con, sql):
    assert_same_result(con, sql)


# ---------------------------------------------------------------------------
# Bugs: these describe the correct behaviour
# ---------------------------------------------------------------------------


def test_literal_group_key_becomes_ordinal_of_its_own_projection():
    # q.c is the 2nd projection, so the merged GROUP BY must reference ordinal 2, not 1 (y.b).
    assert merge(
        "SELECT y.b AS b, q.c AS c, COUNT(*) AS n "
        "FROM y CROSS JOIN (SELECT 1 AS c, x.a AS a FROM x) AS q GROUP BY y.b, q.c"
    ) == (
        "SELECT y.b AS b, 1 AS c, COUNT(*) AS n FROM y AS y CROSS JOIN x AS x GROUP BY y.b, 2"
    )


def test_literal_group_key_after_non_column_projection_does_not_crash(con):
    # The first outer projection isn't a column; merging must not raise AttributeError.
    sql = "SELECT COUNT(*) AS n, q.c AS c FROM (SELECT 1 AS c, x.a AS a FROM x) AS q GROUP BY q.c"
    optimized = assert_same_result(con, sql)
    assert optimized == 'SELECT COUNT(*) AS n, 1 AS c FROM x AS x GROUP BY 2'
