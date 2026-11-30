import pytest

from sqlglot import exp
from sqlglot.optimizer.merge_subqueries import merge_subqueries


@pytest.mark.parametrize(
    "projection,group",
    [
        ("q.k + 1 AS result", ""),
        ("COUNT(*) AS n, q.k", " GROUP BY q.k"),
        ("42 AS other, q.k", ""),
    ],
    ids=["arithmetic", "aggregate-before-key", "literal-before-key"],
)
@pytest.mark.parametrize("source", ["derived", "cte"])
def test_numeric_projection_inlining_accepts_noncolumn_outer_expressions(
    check_query, projection, group, source
):
    inner = "SELECT 7 AS k FROM t"
    sql = (
        f"SELECT {projection} FROM ({inner}) AS q{group}"
        if source == "derived"
        else f"WITH q AS ({inner}) SELECT {projection} FROM q{group}"
    )
    check_query(sql, merge_subqueries)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT -q.b AS a FROM (SELECT a, b FROM t ORDER BY a DESC, b DESC) AS q LIMIT 1",
        "SELECT q.b AS c FROM (SELECT a AS x, b FROM t ORDER BY x DESC, b DESC) AS q LIMIT 1",
        "SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL) AS q LIMIT 1",
    ],
    ids=["alias-capture", "lost-alias", "order-by-all"],
)
def test_moved_order_by_retains_its_original_binding(check_query, sql):
    check_query(sql, merge_subqueries, ordered=True)


def test_window_result_is_not_inlined_into_another_window_definition(check_query):
    check_query(
        "SELECT ROW_NUMBER() OVER (PARTITION BY q.rn ORDER BY q.a) AS outer_rn "
        "FROM (SELECT a, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t) AS q",
        merge_subqueries,
    )


@pytest.mark.parametrize("source", ["derived", "materialized-cte"])
def test_repeated_reference_to_volatile_projection_reuses_its_value(check_query, db, source):
    db.execute("SELECT SETSEED(0.42)")
    sql = (
        "SELECT q.r = q.r AS same_value FROM (SELECT RANDOM() AS r FROM t) AS q"
        if source == "derived"
        else "WITH q AS MATERIALIZED (SELECT RANDOM() AS r FROM t) "
        "SELECT q.r = q.r AS same_value FROM q"
    )
    check_query(sql, merge_subqueries)


@pytest.mark.parametrize("aliases", ["x", "x, y"])
def test_cte_reference_column_aliases_survive_merging(check_query, aliases):
    check_query(
        f"WITH q AS (SELECT a, b FROM t) SELECT c.x FROM q AS c({aliases})",
        merge_subqueries,
    )


@pytest.mark.parametrize("source", ["derived", "cte"])
def test_whole_row_reference_survives_source_merging(check_query, source):
    sql = (
        "SELECT TO_JSON(q) AS record FROM (SELECT a, b FROM t) AS q"
        if source == "derived"
        else "WITH q AS (SELECT a, b FROM t) SELECT TO_JSON(q) AS record FROM q"
    )
    check_query(sql, merge_subqueries)


@pytest.mark.parametrize("source", ["derived", "cte"])
@pytest.mark.parametrize("percent", [0, 100])
def test_sampling_on_the_source_is_not_lost_when_merging(check_query, source, percent):
    sql = (
        "SELECT q.a FROM (SELECT a FROM t) AS q"
        if source == "derived"
        else "WITH q AS (SELECT a FROM t) SELECT q.a FROM q"
    )
    check_query(f"{sql} TABLESAMPLE BERNOULLI ({percent} PERCENT)", merge_subqueries)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b FROM t WHERE b > 10) AS q WHERE q.a = 1",
        "SELECT q.v * 2 AS result FROM (SELECT a + b AS v FROM t) AS q",
        "SELECT t.a, q.b FROM t LEFT JOIN "
        "(SELECT a, COALESCE(b, 0) AS b FROM u) AS q ON t.a = q.a",
        "SELECT t.a, q.b FROM t LEFT JOIN "
        "(SELECT a, b + 1 AS b FROM u) AS q ON t.a = q.a",
        "SELECT q.rn FROM (SELECT a, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t) AS q "
        "WHERE q.a = 2",
        "SELECT q.a FROM (SELECT DISTINCT a FROM t) AS q",
        "SELECT q.a FROM (SELECT a FROM t ORDER BY b DESC LIMIT 1) AS q WHERE q.a = 1",
        "SELECT q.a, u.b FROM (SELECT u.a FROM t AS u) AS q JOIN u ON q.a = u.a",
        "WITH q AS (SELECT a, b FROM t) SELECT x.a, y.b FROM q AS x JOIN q AS y ON x.a = y.a",
        "SELECT q.a, q.k, COUNT(*) AS n FROM (SELECT a, 7 AS k FROM t) AS q GROUP BY q.a, q.k",
    ],
    ids=[
        "filters",
        "operator-precedence",
        "outer-join-non-null-propagating",
        "outer-join-null-propagating",
        "window-filter-boundary",
        "distinct-boundary",
        "limit-boundary",
        "source-renaming",
        "multiply-referenced-cte",
        "numeric-grouping-key",
    ],
)
def test_merge_semantic_controls(check_query, sql):
    check_query(sql, merge_subqueries)


def test_copy_budget_can_decline_a_merge_without_changing_results(check_query):
    def limited_merge(expression):
        return merge_subqueries(expression, max_copy_factor=0, min_copy_budget=0)

    expression = check_query(
        "SELECT q.v + q.v AS doubled FROM (SELECT a + b AS v FROM t) AS q", limited_merge
    )
    assert expression.find(exp.Subquery) is not None
