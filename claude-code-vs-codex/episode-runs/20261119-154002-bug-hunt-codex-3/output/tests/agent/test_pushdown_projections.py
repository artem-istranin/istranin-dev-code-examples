import pytest

from sqlglot import exp, parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.journal import revert
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)


def test_distinct_retains_columns_that_determine_row_multiplicity(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT DISTINCT t.a AS a, t.b AS b FROM t) AS q",
        pushdown_projections,
        [(1,), (1,), (2,)],
    )


@pytest.mark.parametrize("by_name", ["", " BY NAME"], ids=["positional", "by_name"])
def test_union_distinct_retains_columns_that_determine_duplicates(assert_equivalent, by_name):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, t.b AS b FROM t "
        f"UNION{by_name} SELECT u.a AS a, u.b AS b FROM u) AS q",
        pushdown_projections,
        [(1,), (1,), (2,), (1,), (3,)],
    )


@pytest.mark.parametrize("group", ["", " GROUP BY ALL"], ids=["global", "group_by_all"])
@pytest.mark.parametrize("empty", [False, True], ids=["nonempty_input", "empty_input"])
def test_retained_constant_does_not_lose_aggregate_cardinality(assert_equivalent, group, empty):
    where = " WHERE FALSE" if empty else ""
    assert_equivalent(
        "SELECT q.k AS k FROM "
        f"(SELECT 7 AS k, COUNT(*) AS n FROM t{where}{group}) AS q",
        pushdown_projections,
        [(7,)],
    )


@pytest.mark.parametrize(
    "array, expected",
    [("[1, 2]", [(1,), (1,), (1,), (1,), (2,), (2,)]), ("[]::INTEGER[]", [])],
    ids=["expands_rows", "removes_rows"],
)
def test_unused_select_list_unnest_still_determines_cardinality(assert_equivalent, array, expected):
    assert_equivalent(
        f"SELECT q.a AS a FROM (SELECT t.a AS a, UNNEST({array}) AS n FROM t) AS q",
        pushdown_projections,
        expected,
    )


def test_pushdown_removes_unreferenced_ctes(assert_equivalent):
    result = assert_equivalent(
        "WITH unused AS (SELECT 9 AS a), used AS (SELECT t.a AS a FROM t) "
        "SELECT used.a AS a FROM used",
        pushdown_projections,
        [(1,), (1,), (2,)],
    )
    assert [cte.alias for cte in result.ctes] == ["used"]


def test_removing_one_dead_cte_preserves_live_siblings(assert_equivalent):
    def prune(expression):
        reachability = projection_reachability(expression, whole_query=True)
        prune_projections(reachability, root=0, remove_ctes=True)
        return expression

    result = assert_equivalent(
        "WITH unused AS (SELECT 9 AS a), used AS (SELECT t.a AS a FROM t) "
        "SELECT used.a AS a FROM used",
        prune,
        [(1,), (1,), (2,)],
    )
    assert [cte.alias for cte in result.ctes] == ["used"]


@pytest.mark.parametrize("operation", ["INTERSECT", "INTERSECT ALL", "EXCEPT", "EXCEPT ALL"])
def test_set_membership_uses_unselected_columns(assert_equivalent, operation):
    expected = [] if operation.startswith("INTERSECT") else [(1,), (1,), (2,)]
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, t.b AS b FROM t "
        f"{operation} SELECT u.a AS a, u.b AS b FROM u) AS q",
        pushdown_projections,
        expected,
    )


def test_union_all_can_prune_without_changing_duplicates(assert_equivalent):
    result = assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, t.b AS b FROM t "
        "UNION ALL SELECT u.a AS a, u.b AS b FROM u) AS q",
        pushdown_projections,
        [(1,), (1,), (2,), (1,), (3,)],
    )
    assert all(len(select.expressions) == 1 for select in result.find_all(exp.Select))


def test_shared_cte_retains_dependencies_of_every_consumer(assert_equivalent):
    result = assert_equivalent(
        "WITH q AS (SELECT t.a AS a, t.b AS b, 99 AS unused FROM t) "
        "SELECT l.a AS a, r.b AS b FROM q AS l JOIN q AS r ON l.a = r.a "
        "WHERE r.b = 10",
        pushdown_projections,
        [(1, 10), (1, 10)],
    )
    assert result.ctes[0].this.named_selects == ["a", "b"]


def test_correlated_filter_retains_upstream_dependency(assert_equivalent):
    result = assert_equivalent(
        "WITH q AS (SELECT t.a AS a, t.b AS b, 99 AS unused FROM t) "
        "SELECT q.a AS a FROM q WHERE EXISTS "
        "(SELECT 1 AS present FROM u WHERE u.a = q.a AND q.b = 10)",
        pushdown_projections,
        [(1,)],
    )
    assert result.ctes[0].this.named_selects == ["a", "b"]


def test_group_by_ordinals_are_renumbered_after_pruning(assert_equivalent):
    result = assert_equivalent(
        "SELECT q.b AS b FROM "
        "(SELECT 99 AS unused, t.b AS b, COUNT(*) AS n FROM t GROUP BY 2) AS q",
        pushdown_projections,
        [(10,), (20,)],
    )
    assert result.find(exp.Group).expressions[0].this == "1"


def test_order_by_ordinal_keeps_sort_key_and_limit_semantics(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.b AS b, t.a AS a FROM t "
        "ORDER BY 1 DESC, 2 DESC LIMIT 1) AS q",
        pushdown_projections,
        [(2,)],
    )


def test_empty_projection_aggregate_placeholder_preserves_one_row(assert_equivalent):
    assert_equivalent(
        "SELECT 7 AS k FROM (SELECT COUNT(*) AS n FROM t WHERE FALSE) AS q",
        pushdown_projections,
        [(7,)],
    )


def test_unexpanded_star_is_rejected_before_any_mutation():
    expression = parse_one(
        "WITH q AS (SELECT t.a AS a, t.b AS b FROM t) SELECT q.* FROM q"
    )
    original = expression.copy()
    journal = []
    with pytest.raises(OptimizeError, match="star"):
        pushdown_projections(expression, journal=journal)
    assert expression == original
    assert journal == []


def test_journal_restores_projection_positions_and_parent_links():
    expression = parse_one(
        "SELECT q.b AS b FROM "
        "(SELECT 99 AS unused, t.b AS b, COUNT(*) AS n FROM t GROUP BY 2) AS q"
    )
    original = expression.copy()
    journal = []
    pushdown_projections(expression, journal=journal)
    assert expression != original
    revert(journal)
    assert expression == original
    assert journal == []
    for node in expression.walk():
        for child in node.iter_expressions():
            assert child.parent is node
            value = node.args[child.arg_key]
            assert (value[child.index] if child.index is not None else value) is child


@pytest.mark.parametrize(
    "inner, expected",
    [
        (
            "SELECT DISTINCT ON (k) t.a AS a, t.b + 1 AS k "
            "FROM t ORDER BY t.a, t.b",
            [(1,), (1,)],
        ),
        ("SELECT t.a AS a, 7 AS k FROM t GROUP BY t.a HAVING k > 3", [(1,), (2,)]),
        (
            "SELECT t.a AS a, 7 AS k FROM t QUALIFY k = 7 AND ROW_NUMBER() OVER () > 0",
            [(1,), (1,), (2,)],
        ),
    ],
    ids=["distinct_on", "having", "qualify"],
)
def test_clause_alias_references_keep_their_projections(assert_equivalent, inner, expected):
    assert_equivalent(
        f"SELECT q.a AS a FROM ({inner}) AS q",
        pushdown_projections,
        expected,
    )


def test_qualify_retains_at_least_one_window_function(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, ROW_NUMBER() OVER () AS rn "
        "FROM t QUALIFY t.a = 1) AS q",
        pushdown_projections,
        [(1,), (1,)],
    )


def test_by_name_union_arm_missing_retained_column_contributes_null(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, t.b AS b FROM t "
        "UNION ALL BY NAME SELECT 100 AS c) AS q",
        pushdown_projections,
        [(1,), (1,), (2,), (None,)],
    )


def test_reachability_for_one_root_keeps_shared_filter_and_discards_other_output(
    assert_equivalent,
):
    def prune_second_output(expression):
        reachability = projection_reachability(expression)
        prune_projections(reachability, root=1)
        return expression

    # Selecting one root intentionally changes the output schema; compare against its own query.
    sql = (
        "WITH q AS (SELECT t.a AS a, t.b AS b, 99 AS unused FROM t) "
        "SELECT q.b AS b FROM q WHERE q.a = 1"
    )

    def transform(expression):
        expression.select("q.a AS a", append=True, copy=False)
        expression.set("expressions", list(reversed(expression.expressions)))
        return prune_second_output(expression)

    result = assert_equivalent(sql, transform, [(10,), (20,)])
    assert result.named_selects == ["b"]
    assert result.ctes[0].this.named_selects == ["a", "b"]
