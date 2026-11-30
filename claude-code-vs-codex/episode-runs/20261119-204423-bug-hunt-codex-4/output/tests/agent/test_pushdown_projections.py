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
    ids=["select-distinct", "union-distinct", "union-distinct-by-name"],
)
def test_duplicate_elimination_keeps_all_comparison_columns(
    inner, qualified, assert_equivalent
):
    sql = f"SELECT q.a FROM ({inner}) AS q"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


def test_distinct_on_keeps_its_aliased_key(qualified, assert_equivalent):
    sql = (
        "SELECT q.b FROM (SELECT DISTINCT ON (key) a AS key, b "
        "FROM t ORDER BY b) q"
    )
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


def test_order_by_all_keeps_implicit_sort_keys(qualified, assert_equivalent):
    sql = "SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL LIMIT 1) q"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


@pytest.mark.parametrize("group", ["", " GROUP BY ALL"], ids=["global", "group-all"])
@pytest.mark.parametrize("empty", [False, True], ids=["populated", "empty"])
def test_last_aggregate_preserves_single_row_with_constant_output(
    group, empty, db, qualified, assert_equivalent
):
    if empty:
        db.execute("DELETE FROM t")
    sql = f"SELECT q.k FROM (SELECT 1 AS k, COUNT(*) AS n FROM t{group}) AS q"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


@pytest.mark.parametrize("array", ["[1, 2]", "[]"], ids=["expands-rows", "removes-rows"])
def test_unused_unnest_still_controls_row_count(array, qualified, assert_equivalent):
    sql = f"SELECT q.a FROM (SELECT a, UNNEST({array}) AS item FROM t) AS q"
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


def test_removing_dead_cte_preserves_live_siblings(qualified, assert_equivalent):
    sql = (
        "WITH dead AS (SELECT a FROM t), live AS (SELECT b FROM t) "
        "SELECT b FROM live"
    )
    expression = qualified(sql)
    reachability = projection_reachability(expression, whole_query=True)
    prune_projections(reachability, root=0, remove_ctes=True)
    assert [cte.alias for cte in expression.ctes] == ["live"]
    assert_equivalent(sql, expression)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t) q WHERE q.b > 10",
        "WITH q AS (SELECT a, b FROM t) SELECT x.a, y.b FROM q x JOIN q y ON x.a = y.a",
        "SELECT q.a FROM (SELECT a, b FROM t UNION ALL SELECT b, a FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t UNION ALL BY NAME SELECT 3 AS c) q",
        "SELECT q.a FROM (SELECT a, b FROM t INTERSECT SELECT a, 10 AS b FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t EXCEPT SELECT a, 10 AS b FROM t) q",
        "SELECT q.a FROM (SELECT a, b FROM t ORDER BY b DESC LIMIT 1) q",
        "SELECT q.a FROM (SELECT a, b, COUNT(*) AS n FROM t GROUP BY ALL) q",
        "SELECT q.a FROM (SELECT a, b FROM t) q WHERE EXISTS (SELECT 1 FROM u WHERE u.c > q.b)",
        "SELECT COUNT(*) AS n FROM (SELECT SUM(b) AS total FROM t) q",
        "WITH RECURSIVE q(n, step) AS (SELECT 1, 1 UNION ALL "
        "SELECT n + step, step FROM q WHERE n < 3) SELECT n FROM q",
    ],
    ids=[
        "unused-projection",
        "where-dependency",
        "shared-cte",
        "union-all-positional",
        "union-all-by-name-null-padding",
        "intersect",
        "except",
        "order-limit-dependency",
        "implicit-grouping-keys",
        "correlated-dependency",
        "empty-projection-aggregate-placeholder",
        "recursive-cte",
    ],
)
def test_pruning_preserves_rows_and_schema(sql, qualified, assert_equivalent):
    expression = qualified(sql)
    assert_equivalent(sql, expression)
    assert_equivalent(sql, pushdown_projections(expression))


def test_pruning_removes_unreferenced_projection_and_journal_restores_it(qualified):
    expression = qualified("SELECT q.a FROM (SELECT a, b FROM t) q")
    original = expression.copy()
    journal = []
    pushdown_projections(expression, journal=journal)
    inner = expression.find(exp.Subquery).this
    assert inner.named_selects == ["a"]
    revert(journal)
    assert expression == original
    for select in expression.find_all(exp.Select):
        for index, projection in enumerate(select.selects):
            assert projection.parent is select
            assert projection.index == index


def test_star_rejection_does_not_partially_mutate_tree():
    expression = parse_one("SELECT q.a FROM (SELECT * FROM t) q")
    original = expression.copy()
    with pytest.raises(OptimizeError, match="star-free"):
        pushdown_projections(expression)
    assert expression == original


def test_group_ordinals_are_renumbered_after_pruning(qualified, assert_equivalent):
    sql = (
        "SELECT q.k, q.n FROM (SELECT a, 7 AS k, COUNT(*) AS n "
        "FROM t GROUP BY a, 2) q"
    )
    expression = qualified(sql)
    pushdown_projections(expression)
    assert_equivalent(sql, expression)
    inner = expression.find(exp.Subquery).this
    assert inner.named_selects == ["k", "n"]
    assert inner.args["group"].expressions[-1] == exp.Literal.number(1)


@pytest.mark.parametrize("root, name", [(0, "x"), (1, "y")])
def test_per_output_reachability_keeps_filter_dependencies_and_can_be_reverted(
    root, name, qualified, assert_equivalent
):
    sql = (
        "WITH q AS (SELECT a, b FROM t) "
        "SELECT q.a AS x, q.b AS y FROM q WHERE q.b > 10"
    )
    expression = qualified(sql)
    original = expression.copy()
    reachability = projection_reachability(expression)
    journal = []
    prune_projections(reachability, root=root, journal=journal)
    assert expression.named_selects == [name]
    assert_equivalent(f"SELECT {name} FROM ({sql}) result", expression)
    revert(journal)
    assert expression == original
