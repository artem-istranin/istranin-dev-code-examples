from collections import Counter

import pytest

from sqlglot import exp, parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.journal import revert
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)


@pytest.mark.parametrize("outer", ["q.a", "COUNT(*) AS n"])
def test_distinct_retains_columns_that_determine_row_multiplicity(check_query, outer):
    check_query(f"SELECT {outer} FROM (SELECT DISTINCT a, b FROM t) AS q", pushdown_projections)


@pytest.mark.parametrize("operator", ["UNION", "UNION BY NAME"])
def test_union_distinct_retains_the_entire_deduplication_key(check_query, operator):
    check_query(
        f"SELECT q.a FROM (SELECT a, b FROM t {operator} SELECT a, b FROM u) AS q",
        pushdown_projections,
    )


@pytest.mark.parametrize("table", ["t", "empty_t"])
@pytest.mark.parametrize("group", ["", " GROUP BY ALL"])
def test_dropping_last_aggregate_does_not_change_constant_projection_cardinality(
    check_query, table, group
):
    check_query(
        f"SELECT q.k FROM (SELECT 7 AS k, SUM(a) AS s FROM {table}{group}) AS q",
        pushdown_projections,
    )


@pytest.mark.parametrize("items", ["[1, 2]", "[]::INTEGER[]"])
def test_unused_set_returning_projection_still_controls_row_count(check_query, items):
    check_query(
        f"SELECT q.a FROM (SELECT a, UNNEST({items}) AS item FROM t) AS q",
        pushdown_projections,
    )


@pytest.mark.parametrize("key", ["k", "a"])
def test_distinct_on_keeps_its_computed_alias_dependency(check_query, key):
    check_query(
        f"SELECT q.b FROM (SELECT DISTINCT ON ({key}) a * 0 AS {key}, b "
        "FROM t ORDER BY b) AS q",
        pushdown_projections,
    )


def test_order_by_all_keeps_every_sort_key_before_limit(check_query):
    check_query(
        "SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL LIMIT 1) AS q",
        pushdown_projections,
    )


def test_removing_dead_cte_preserves_live_siblings(check_query):
    def prune_dead(expression):
        reachability = projection_reachability(expression, whole_query=True)
        prune_projections(reachability, root=0, remove_ctes=True)
        return expression

    expression = check_query(
        "WITH dead AS (SELECT 1 AS a), live AS (SELECT 2 AS a) SELECT live.a FROM live",
        prune_dead,
    )
    assert [cte.alias for cte in expression.find_all(exp.CTE)] == ["live"]


def test_pushdown_removes_unreferenced_ctes_as_documented(qualify_sql):
    expression = qualify_sql(
        "WITH dead AS (SELECT a FROM t), live AS (SELECT b FROM u) SELECT live.b FROM live"
    )
    pushdown_projections(expression)
    assert [cte.alias for cte in expression.find_all(exp.CTE)] == ["live"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b FROM t UNION ALL SELECT a, b FROM u) AS q",
        "SELECT q.a FROM (SELECT a, b FROM t INTERSECT ALL SELECT a, b FROM u) AS q",
        "SELECT q.a FROM (SELECT a, b FROM t EXCEPT ALL SELECT a, b FROM u) AS q",
        "SELECT q.a FROM (SELECT a, b, SUM(b) AS s FROM t GROUP BY ALL) AS q",
        "SELECT q.b FROM (SELECT a, b FROM t ORDER BY a, b DESC LIMIT 1) AS q",
        "WITH q AS (SELECT a, b FROM t) "
        "SELECT x.a, y.b FROM q AS x JOIN q AS y ON x.a = y.a",
        "WITH q AS (SELECT a, b FROM t) "
        "SELECT q.a FROM q WHERE EXISTS (SELECT 1 FROM u WHERE u.b > q.b)",
        "SELECT COUNT(*) AS n FROM (SELECT SUM(a) AS total FROM empty_t) AS q",
        "SELECT q.b FROM (SELECT a, b FROM t) AS q WHERE q.a = 1",
        "SELECT q.s FROM (SELECT a, SUM(b) AS s FROM t GROUP BY a) AS q",
        "SELECT TO_JSON(q) AS record FROM (SELECT a, b FROM t) AS q",
    ],
    ids=[
        "union-all",
        "intersect-all",
        "except-all",
        "group-by-all-keys",
        "order-limit",
        "shared-cte",
        "correlated-filter",
        "empty-global-aggregate",
        "filter-dependency",
        "grouping-dependency",
        "whole-row-dependency",
    ],
)
def test_projection_dependency_controls(check_query, sql):
    check_query(sql, pushdown_projections)


def test_unresolved_star_is_rejected_without_mutation():
    expression = parse_one("SELECT q.a FROM (SELECT * FROM t) AS q")
    original = expression.copy()
    with pytest.raises(OptimizeError, match="star-free"):
        pushdown_projections(expression)
    assert expression == original


def test_projection_pruning_journal_restores_the_original_tree(qualify_sql):
    expression = qualify_sql(
        "WITH q AS (SELECT a, b, 0 AS k, SUM(b) AS s FROM t GROUP BY a, b, 3) "
        "SELECT q.k, q.s FROM q"
    )
    original = expression.copy()
    journal = []
    pushdown_projections(expression, journal=journal)
    assert expression != original
    revert(journal)
    assert expression == original
    assert not journal
    for node in expression.walk():
        for child in node.iter_expressions():
            assert child.parent is node


def test_per_output_reachability_keeps_filter_dependencies(db, qualify_sql):
    expression = qualify_sql(
        "WITH q AS (SELECT a, b FROM t) SELECT q.a, q.b FROM q WHERE q.b > 10"
    )
    reachability = projection_reachability(expression)
    for root, name in enumerate(("a", "b")):
        journal = []
        prune_projections(reachability, root=root, journal=journal)
        assert Counter(db.execute(expression.sql("duckdb")).fetchall()) == Counter(
            db.execute(f"SELECT {name} FROM t WHERE b > 10").fetchall()
        )
        revert(journal)
