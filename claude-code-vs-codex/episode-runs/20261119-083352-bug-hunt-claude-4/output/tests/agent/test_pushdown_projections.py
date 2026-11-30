import unittest

from sqlglot import exp
from sqlglot.optimizer import optimize
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)

from tests.agent.helpers import SCHEMA, duckdb_connection, parse, rows


def pushdown(sql, dialect=None):
    return pushdown_projections(parse(sql, dialect)).sql(dialect)


class TestPushdownProjections(unittest.TestCase):
    def test_removes_unused_projection(self):
        self.assertEqual(
            pushdown("SELECT y.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x AS x) AS y"),
            "SELECT y.a AS a FROM (SELECT x.a AS a FROM x AS x) AS y",
        )

    def test_keeps_all_projections_under_distinct(self):
        sql = "SELECT q.a AS a FROM (SELECT DISTINCT x.a AS a, x.b AS b FROM x AS x) AS q"
        self.assertEqual(pushdown(sql), sql)

    def test_distinct_rows_preserved(self):
        sql = (
            "SELECT q.k AS k FROM (SELECT DISTINCT x.a % 2 AS k, x.a AS a "
            "FROM (VALUES (1), (2), (3)) AS x(a)) AS q"
        )
        con = duckdb_connection()
        self.assertEqual(rows(con, pushdown(sql, "duckdb")), rows(con, sql))

    def test_keeps_all_projections_under_union_distinct(self):
        sql = (
            "SELECT q.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x AS x "
            "UNION SELECT y.b AS b, y.c AS c FROM y AS y) AS q"
        )
        self.assertEqual(pushdown(sql), sql)

    def test_union_distinct_rows_preserved(self):
        sql = (
            "SELECT q.k AS k FROM (SELECT x.k AS k, x.a AS a FROM (VALUES (1, 1), (1, 2)) AS x(k, a) "
            "UNION SELECT 1 AS k, 3 AS a) AS q"
        )
        con = duckdb_connection()
        self.assertEqual(rows(con, pushdown(sql, "duckdb")), rows(con, sql))

    def test_positional_union_prunes_both_branches(self):
        self.assertEqual(
            pushdown(
                "SELECT q.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x AS x "
                "UNION ALL SELECT y.b AS b, y.c AS c FROM y AS y) AS q"
            ),
            "SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x UNION ALL SELECT y.b AS b FROM y AS y) AS q",
        )

    def test_keeps_order_by_ordinal_prefix(self):
        sql = "SELECT q.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x AS x ORDER BY 2) AS q"
        self.assertEqual(pushdown(sql), sql)

    def test_renumbers_group_by_ordinals(self):
        self.assertEqual(
            pushdown(
                "SELECT q.b AS b FROM (SELECT SUM(x.a) AS s, x.b AS b FROM x AS x GROUP BY 2) AS q"
            ),
            "SELECT q.b AS b FROM (SELECT x.b AS b FROM x AS x GROUP BY 1) AS q",
        )

    def test_constant_next_to_aggregate_keeps_single_row(self):
        # Dropping SUM would turn a one-row aggregate query into one row per input row
        sql = "SELECT q.c AS c FROM (SELECT 1 AS c, SUM(x.a) AS s FROM x AS x) AS q"
        result = pushdown(sql)
        con = duckdb_connection()
        self.assertEqual(rows(con, result), rows(con, sql))
        inner = parse(result).find(exp.Subquery).this
        self.assertTrue(inner.find(exp.AggFunc), result)

    def test_set_returning_function_is_kept(self):
        # UNNEST multiplies rows, so it must not be pruned even when unused
        sql = "SELECT q.a AS a FROM (SELECT x.a AS a, UNNEST([1, 2]) AS u FROM x AS x) AS q"
        result = pushdown(sql, "duckdb")
        con = duckdb_connection()
        self.assertEqual(rows(con, result), rows(con, sql))
        self.assertIn("UNNEST", result)

    def test_explode_is_kept(self):
        sql = "SELECT q.a AS a FROM (SELECT x.a AS a, EXPLODE(x.b) AS e FROM x AS x) AS q"
        self.assertIn("EXPLODE", pushdown(sql, "spark"))

    def test_corresponding_by_column_list_is_not_pruned(self):
        # The ON (a, b) list names b, so b must remain in both operands
        sql = (
            "SELECT t.a AS a FROM (SELECT 1 AS a, 2 AS b "
            "UNION ALL CORRESPONDING BY (a, b) SELECT 3 AS b, 4 AS a) AS t"
        )
        union = pushdown_projections(parse(sql, "bigquery")).find(exp.Union)
        self.assertIn("b", union.left.named_selects)
        self.assertIn("b", union.right.named_selects)

    def test_prune_with_remove_ctes_only_removes_unused_cte(self):
        expression = parse(
            "WITH a AS (SELECT 1 AS x), b AS (SELECT 2 AS y) SELECT b.y AS y FROM b AS b"
        )
        prune_projections(projection_reachability(expression), root=0, remove_ctes=True)
        self.assertEqual(
            expression.sql(), "WITH b AS (SELECT 2 AS y) SELECT b.y AS y FROM b AS b"
        )

    def test_prune_with_remove_ctes_removes_with_when_empty(self):
        expression = parse("WITH a AS (SELECT 1 AS x) SELECT 2 AS y")
        prune_projections(projection_reachability(expression), root=0, remove_ctes=True)
        self.assertEqual(expression.sql(), "SELECT 2 AS y")

    def test_optimize_preserves_results(self):
        con = duckdb_connection()
        for sql in (
            "SELECT q.c FROM (SELECT 1 AS c, SUM(x.a) AS s FROM x) AS q",
            "SELECT q.y FROM (SELECT COUNT(*) AS x, 2 AS y FROM x) AS q",
            "SELECT q.a FROM (SELECT x.a, UNNEST([1, 2]) AS u FROM x) AS q",
            "SELECT a FROM (SELECT x.a FROM x UNION ALL SELECT y.b FROM y) AS q",
            "SELECT q.a FROM (SELECT DISTINCT x.a, x.b FROM x) AS q",
        ):
            with self.subTest(sql=sql):
                optimized = optimize(parse(sql, "duckdb"), schema=SCHEMA, dialect="duckdb")
                self.assertEqual(rows(con, sql), rows(con, optimized.sql("duckdb")))
