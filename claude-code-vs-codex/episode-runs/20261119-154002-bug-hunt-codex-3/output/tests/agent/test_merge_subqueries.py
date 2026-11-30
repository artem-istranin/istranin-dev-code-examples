import pytest

from sqlglot import exp
from sqlglot.optimizer.merge_subqueries import merge_subqueries


@pytest.mark.parametrize(
    "projection, group, expected",
    [
        ("COUNT(*) AS n, q.k AS k", "q.k", [(3, 7)]),
        ("q.a + 1 AS n, q.k AS k", "q.a, q.k", [(2, 7), (3, 7)]),
    ],
    ids=["aggregate_first", "arithmetic_first"],
)
def test_numeric_group_key_can_follow_non_column_projection(
    assert_equivalent, projection, group, expected
):
    assert_equivalent(
        f"SELECT {projection} FROM (SELECT t.a AS a, 7 AS k FROM t) AS q GROUP BY {group}",
        merge_subqueries,
        expected,
    )


def test_numeric_group_key_ordinal_matches_its_own_projection(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a, q.k AS k, GROUPING(q.k) AS g "
        "FROM (SELECT t.a AS a, 7 AS k FROM t) AS q GROUP BY q.a, q.k",
        merge_subqueries,
        [(1, 7, 0), (2, 7, 0)],
    )


def test_merged_order_by_retains_inner_computed_alias_binding(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM "
        "(SELECT t.a AS a, -t.b AS sort_key FROM t ORDER BY sort_key DESC) AS q LIMIT 1",
        merge_subqueries,
        [(1,)],
    )


def test_merged_order_by_is_not_captured_by_outer_alias(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS sort_key FROM (SELECT t.a AS a, -t.b AS sort_key FROM t "
        "ORDER BY sort_key DESC, t.a DESC) AS q LIMIT 1",
        merge_subqueries,
        [(1,)],
    )


def test_window_partition_cannot_inline_another_window(assert_equivalent):
    assert_equivalent(
        "SELECT ROW_NUMBER() OVER (PARTITION BY q.rn ORDER BY q.a) AS n FROM "
        "(SELECT t.a AS a, ROW_NUMBER() OVER (ORDER BY t.a, t.b) AS rn FROM t) AS q",
        merge_subqueries,
        [(1,), (1,), (1,)],
    )


@pytest.mark.parametrize("as_cte", [False, True], ids=["derived_table", "cte"])
def test_inner_alias_does_not_capture_correlated_outer_reference(assert_equivalent, as_cte):
    prefix = "WITH q AS (SELECT o.a AS a FROM t AS o) " if as_cte else ""
    source = "q" if as_cte else "(SELECT o.a AS a FROM t AS o) AS q"
    assert_equivalent(
        f"{prefix}SELECT o.a AS a FROM t AS o WHERE EXISTS "
        f"(SELECT q.a AS a FROM {source} WHERE q.a = o.a AND q.a = 1)",
        merge_subqueries,
        [(1,), (1,)],
    )


def test_inlined_projection_is_not_captured_by_descendant_source(assert_equivalent):
    assert_equivalent(
        "SELECT (SELECT q.a AS a FROM u AS t ORDER BY t.a LIMIT 1) AS a "
        "FROM (SELECT t.a AS a FROM t) AS q",
        merge_subqueries,
        [(1,), (1,), (2,)],
    )


def test_numeric_projection_can_merge_without_group_by(assert_equivalent):
    assert_equivalent(
        "SELECT q.a + 1 AS n, q.k AS k FROM (SELECT t.a AS a, 7 AS k FROM t) AS q",
        merge_subqueries,
        [(2, 7), (2, 7), (3, 7)],
    )


@pytest.mark.parametrize("as_cte", [False, True], ids=["derived_table", "cte"])
def test_safe_merge_preserves_arithmetic_precedence_and_filter(assert_equivalent, as_cte):
    inner = "SELECT t.a + t.b AS v FROM t WHERE t.b = 20"
    sql = (
        f"WITH q AS ({inner}) SELECT 2 * q.v AS doubled FROM q WHERE q.v > 21"
        if as_cte
        else f"SELECT 2 * q.v AS doubled FROM ({inner}) AS q WHERE q.v > 21"
    )
    result = assert_equivalent(sql, merge_subqueries, [(44,)])
    assert not result.find(exp.Subquery, exp.CTE)


@pytest.mark.parametrize(
    "projection, expected_value", [("42", 42), ("COALESCE(u.b, 42)", 99), ("u.b IS NULL", False)]
)
def test_outer_join_does_not_inline_non_null_propagating_expression(
    assert_equivalent, projection, expected_value
):
    assert_equivalent(
        f"SELECT t.a AS a, q.v AS v FROM t LEFT JOIN "
        f"(SELECT u.a AS a, {projection} AS v FROM u) AS q ON t.a = q.a",
        merge_subqueries,
        [(1, expected_value), (1, expected_value), (2, None)],
    )


def test_safe_null_propagating_outer_join_projection_can_merge(assert_equivalent):
    result = assert_equivalent(
        "SELECT t.a AS a, q.v AS v FROM t LEFT JOIN "
        "(SELECT u.a AS a, u.b + 1 AS v FROM u) AS q ON t.a = q.a",
        merge_subqueries,
        [(1, 100), (1, 100), (2, None)],
    )
    assert not result.find(exp.Subquery)


def test_window_input_is_not_filtered_before_numbering(assert_equivalent):
    assert_equivalent(
        "SELECT q.rn AS rn FROM "
        "(SELECT t.a AS a, ROW_NUMBER() OVER (ORDER BY t.a, t.b) AS rn FROM t) AS q "
        "WHERE q.a = 2",
        merge_subqueries,
        [(3,)],
    )


def test_limit_is_not_moved_across_outer_filter(assert_equivalent):
    assert_equivalent(
        "SELECT q.a AS a FROM (SELECT t.a AS a, t.b AS b FROM t "
        "ORDER BY t.a, t.b LIMIT 1) AS q WHERE q.b = 20",
        merge_subqueries,
        [],
    )


def test_conflicting_local_sources_are_renamed_without_changing_join(assert_equivalent):
    assert_equivalent(
        "SELECT t.a AS a, q.b AS b FROM t AS t JOIN "
        "(SELECT t.a AS a, t.b AS b FROM u AS t) AS q ON t.a = q.a",
        merge_subqueries,
        [(1, 99), (1, 99)],
    )


def test_copy_budget_prevents_expansion_without_changing_results(assert_equivalent):
    result = assert_equivalent(
        "SELECT q.v + q.v AS doubled FROM (SELECT t.a + t.b AS v FROM t) AS q",
        lambda e: merge_subqueries(e, max_copy_factor=0, min_copy_budget=0),
        [(22,), (42,), (44,)],
    )
    assert result.find(exp.Subquery) is not None
