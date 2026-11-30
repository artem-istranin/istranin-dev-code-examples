"""Removing values must not remove row-producing or row-distinguishing work."""

import pytest

from sqlglot import exp, parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.journal import revert
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)


@pytest.mark.parametrize(
    "inner",
    [
        "SELECT DISTINCT a, b FROM t",
        "SELECT a, b FROM t UNION SELECT a, b FROM t",
        "SELECT a, b FROM t UNION BY NAME SELECT b, a FROM t",
    ],
    ids=["select_distinct", "union_distinct", "union_distinct_by_name"],
)
def test_duplicate_elimination_keeps_all_distinguishing_values(inner, qualified, equivalent):
    sql = f"SELECT q.a FROM ({inner}) AS q"
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


def test_distinct_on_alias_remains_available(qualified, equivalent):
    sql = (
        "SELECT q.b FROM "
        "(SELECT DISTINCT ON (k) a + 1 AS k, b FROM t ORDER BY b) AS q"
    )
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


@pytest.mark.parametrize("group", ["", " GROUP BY ALL"], ids=["global", "group_all"])
@pytest.mark.parametrize("empty", [False, True], ids=["nonempty", "empty"])
def test_unused_last_aggregate_still_controls_cardinality(group, empty, db, qualified, equivalent):
    if empty:
        db.execute("DELETE FROM t")
    sql = f"SELECT q.k FROM (SELECT 7 AS k, COUNT(*) AS n FROM t{group}) AS q"
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


def test_aggregate_in_unused_named_window_still_controls_cardinality(qualified, equivalent):
    sql = (
        "SELECT q.k FROM (SELECT 7 AS k, ROW_NUMBER() OVER w AS rn FROM t "
        "WINDOW w AS (ORDER BY SUM(b))) q"
    )
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


@pytest.mark.parametrize("array", ["[1, 2]", "[]"], ids=["multiply", "eliminate"])
def test_unused_unnest_still_controls_cardinality(array, qualified, equivalent):
    sql = f"SELECT q.a FROM (SELECT a, UNNEST({array}) AS element FROM t) AS q"
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


def test_pruning_one_dead_cte_does_not_remove_live_sibling(qualified, equivalent):
    sql = (
        "WITH live AS (SELECT a FROM t), dead AS (SELECT b FROM t) "
        "SELECT live.a FROM live"
    )
    expression = qualified(sql)
    reachability = projection_reachability(expression, whole_query=True)
    prune_projections(reachability, root=0, remove_ctes=True)
    assert [cte.alias for cte in expression.ctes] == ["live"], expression.sql()
    equivalent(sql, expression.sql("duckdb"))


def test_public_pushdown_removes_unreachable_cte(qualified, equivalent):
    sql = "WITH dead AS (SELECT a, b FROM t) SELECT u.a FROM u"
    expression = pushdown_projections(qualified(sql))
    equivalent(sql, expression.sql("duckdb"))
    assert not expression.ctes, "pushdown_projections documents removal of unused CTEs"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b FROM t) q WHERE q.b > 15",
        "SELECT q.a FROM (SELECT a, b FROM t) q JOIN u ON q.b = u.b",
        "SELECT q.a FROM (SELECT a, b FROM t UNION ALL SELECT a, b FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t INTERSECT ALL SELECT a, b FROM u) q",
        "SELECT q.a FROM (SELECT a, b FROM t EXCEPT ALL SELECT a, b FROM u) q",
        "SELECT q.a FROM (SELECT a, b, SUM(b) AS total FROM t GROUP BY ALL) q",
        "SELECT q.a FROM (SELECT a, b FROM t ORDER BY b DESC LIMIT 1) q",
        "SELECT q.a FROM (SELECT a, b FROM t) q WHERE EXISTS (SELECT 1 FROM u WHERE u.b > q.b)",
        "WITH q AS (SELECT a, b FROM t) SELECT l.a, r.b FROM q l JOIN q r ON l.a = r.a",
        "SELECT q.a FROM (SELECT 1 AS a UNION ALL BY NAME SELECT 2 AS b) q",
        "SELECT 7 AS k FROM (SELECT COUNT(*) AS n FROM t) q",
        "WITH RECURSIVE q(n, total) AS (SELECT 1, 10 UNION ALL "
        "SELECT n + 1, total + 10 FROM q WHERE n < 3) SELECT n FROM q",
    ],
    ids=[
        "where",
        "join",
        "union_all",
        "intersect",
        "except",
        "group_all_keys",
        "top_n",
        "correlation",
        "shared_cte",
        "by_name_padding",
        "aggregate_placeholder",
        "recursive_cte",
    ],
)
def test_row_and_column_dependencies_survive(sql, qualified, equivalent):
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, pushdown_projections(expression).sql("duckdb"))


def test_unused_projection_is_actually_removed_and_journal_restores_it(qualified, equivalent):
    sql = "SELECT q.a FROM (SELECT a, b FROM t) q"
    expression = qualified(sql)
    original = expression.copy()
    journal = []
    pushdown_projections(expression, journal=journal)
    inner = expression.find(exp.Subquery).this
    assert inner.named_selects == ["a"]
    equivalent(sql, expression.sql("duckdb"))
    revert(journal)
    assert expression == original
    assert not journal
    for select in expression.find_all(exp.Select):
        for index, projection in enumerate(select.selects):
            assert projection.parent is select
            assert projection.index == index


def test_star_precondition_fails_before_mutation():
    expression = parse_one("SELECT q.a FROM (SELECT * FROM t) q")
    original = expression.copy()
    with pytest.raises(OptimizeError, match="star-free"):
        pushdown_projections(expression)
    assert expression == original


def test_grouping_ordinal_is_renumbered_and_restored(qualified, equivalent):
    sql = (
        "SELECT q.k, q.total FROM "
        "(SELECT a, 7 AS k, SUM(b) AS total FROM t GROUP BY a, 2) q"
    )
    expression = qualified(sql)
    original = expression.copy()
    journal = []
    pushdown_projections(expression, journal=journal)
    assert expression.find(exp.Subquery).this.named_selects == ["k", "total"]
    equivalent(sql, expression.sql("duckdb"))
    revert(journal)
    assert expression == original


def test_per_output_reachability_keeps_filter_dependencies(qualified, equivalent):
    expression = qualified(
        "WITH q AS (SELECT a, b FROM t) SELECT q.a AS x, q.b AS y FROM q WHERE q.b > 15"
    )
    original = expression.copy()
    reachability = projection_reachability(expression)
    assert expression == original, "reachability analysis must not rewrite the query"
    journal = []
    prune_projections(reachability, root=0, journal=journal)
    equivalent("SELECT a AS x FROM t WHERE b > 15", expression.sql("duckdb"))
    revert(journal)
    assert expression == original
    prune_projections(reachability, root=1)
    equivalent("SELECT b AS y FROM t WHERE b > 15", expression.sql("duckdb"))
