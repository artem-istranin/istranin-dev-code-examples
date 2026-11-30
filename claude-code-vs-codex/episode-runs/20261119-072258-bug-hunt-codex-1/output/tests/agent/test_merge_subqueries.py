"""Subquery merging must respect grouping, binding, and evaluation boundaries."""

import pytest

from sqlglot import exp
from sqlglot.optimizer.merge_subqueries import merge_subqueries


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(q.a) AS total, q.k FROM (SELECT a, 7 AS k FROM t) q GROUP BY q.k",
        "SELECT 3 AS other, q.k FROM (SELECT 7 AS k FROM t) q",
        "SELECT q.k, q.j, COUNT(*) AS n FROM (SELECT 7 AS k, 8 AS j FROM t) q GROUP BY q.k, q.j",
    ],
    ids=["aggregate_first", "constant_first", "two_constants"],
)
def test_numeric_projection_merge_handles_noncolumn_outer_outputs(sql, qualified, equivalent):
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, merge_subqueries(expression).sql("duckdb"))


def test_numeric_group_key_uses_its_own_projection_ordinal(qualified, equivalent):
    sql = (
        "SELECT q.a, q.k, COUNT(*) AS n FROM (SELECT a, 7 AS k FROM t) q "
        "GROUP BY ROLLUP(q.a), q.k"
    )
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, merge_subqueries(expression).sql("duckdb"))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT a, b + 1 AS k FROM t ORDER BY k DESC) q LIMIT 1",
        "SELECT -q.a AS k FROM (SELECT a, b AS k FROM t ORDER BY k DESC) q LIMIT 1",
    ],
    ids=["missing_inner_alias", "captured_by_outer_alias"],
)
def test_promoted_order_by_keeps_its_original_binding(sql, qualified, equivalent):
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"), ordered=True)
    equivalent(sql, merge_subqueries(expression).sql("duckdb"), ordered=True)


def test_whole_row_reference_survives_merging(qualified, equivalent):
    sql = "SELECT q FROM (SELECT a FROM t) q"
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, merge_subqueries(expression).sql("duckdb"))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.r AS r1, q.r AS r2 FROM (SELECT RANDOM() AS r FROM t) q",
        "WITH q AS MATERIALIZED (SELECT RANDOM() AS r FROM t) SELECT q.r AS r1, q.r AS r2 FROM q",
    ],
    ids=["derived_table", "materialized_cte"],
)
def test_repeated_volatile_value_is_not_reevaluated(sql, qualified):
    expression = qualified(sql)
    expression = merge_subqueries(expression)
    # Both outputs must share one random draw. Inspecting the AST avoids a probabilistic test.
    assert len(list(expression.find_all(exp.Rand))) == 1, expression.sql("duckdb")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a * 2 AS doubled FROM (SELECT a + b AS a FROM t WHERE b > 10) q",
        "WITH q AS (SELECT a + b AS k FROM t) SELECT q.k * 2 AS doubled FROM q",
        "SELECT q.a, t.b FROM (SELECT t.a FROM t) q JOIN u AS t ON q.a = t.a",
        "SELECT t.a, q.k FROM t LEFT JOIN (SELECT a, COALESCE(b, 0) AS k FROM u) q ON t.a = q.a",
        "SELECT q.k, u.a FROM (SELECT a, 7 AS k FROM t) q RIGHT JOIN u ON q.a = u.a",
        "SELECT q.a FROM (SELECT a FROM t ORDER BY b DESC LIMIT 1) q WHERE q.a = 1",
        "SELECT q.a, q.rn FROM "
        "(SELECT a, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t) q WHERE q.a = 2",
        "SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS k FROM t) q",
        "SELECT q.k, COUNT(*) AS n FROM (SELECT 7 AS k FROM t) q GROUP BY q.k",
        "SELECT q.a FROM (SELECT DISTINCT a FROM t) q",
        "SELECT q.a, q.total FROM (SELECT a, SUM(b) AS total FROM t GROUP BY a) q",
    ],
    ids=[
        "precedence_and_filter",
        "single_use_cte",
        "source_name_collision",
        "left_join_null_padding",
        "right_join_null_padding",
        "limit_barrier",
        "window_barrier",
        "unnest_barrier",
        "numeric_group",
        "distinct_barrier",
        "aggregate_barrier",
    ],
)
def test_safe_merges_and_required_boundaries_preserve_results(sql, qualified, equivalent):
    expression = qualified(sql)
    equivalent(sql, expression.sql("duckdb"))
    equivalent(sql, merge_subqueries(expression).sql("duckdb"))


def test_simple_derived_table_is_actually_merged(qualified, equivalent):
    sql = "SELECT q.a FROM (SELECT a FROM t) q"
    expression = merge_subqueries(qualified(sql))
    assert expression.find(exp.Subquery) is None
    equivalent(sql, expression.sql("duckdb"))


def test_leave_tables_isolated_preserves_boundary(qualified, equivalent):
    sql = "SELECT q.a, u.b FROM (SELECT a FROM t) q JOIN u ON q.a = u.a"
    expression = merge_subqueries(qualified(sql), leave_tables_isolated=True)
    assert expression.find(exp.Subquery) is not None
    equivalent(sql, expression.sql("duckdb"))


def test_zero_copy_budget_preserves_repeated_expression(qualified, equivalent):
    sql = "SELECT q.k + q.k AS doubled FROM (SELECT a + b AS k FROM t) q"
    expression = merge_subqueries(qualified(sql), max_copy_factor=0, min_copy_budget=0)
    assert expression.find(exp.Subquery) is not None
    equivalent(sql, expression.sql("duckdb"))
