import unittest

from sqlglot.optimizer import optimize
from sqlglot.optimizer.merge_subqueries import merge_subqueries

from tests.agent.helpers import SCHEMA, duckdb_connection, parse, rows


def merge(sql, **kwargs):
    return merge_subqueries(parse(sql), **kwargs).sql()


class TestMergeSubqueries(unittest.TestCase):
    def test_merges_simple_derived_table(self):
        self.assertEqual(
            merge("SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x) AS q"),
            "SELECT x.a AS a FROM x AS x",
        )

    def test_merges_cte_selected_once(self):
        self.assertEqual(
            merge("WITH q AS (SELECT x.a AS a FROM x AS x WHERE x.b > 1) SELECT q.a AS a FROM q AS q"),
            "SELECT x.a AS a FROM x AS x WHERE x.b > 1",
        )

    def test_does_not_merge_cte_selected_twice(self):
        sql = (
            "WITH q AS (SELECT x.a AS a FROM x AS x) "
            "SELECT q.a AS a FROM q AS q CROSS JOIN q AS q2"
        )
        self.assertIn("WITH q AS", merge(sql))

    def test_leave_tables_isolated(self):
        sql = "SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x) AS q CROSS JOIN y AS y"
        self.assertEqual(merge(sql, leave_tables_isolated=True), sql)

    def test_does_not_merge_aggregate_subquery(self):
        sql = "SELECT q.s AS s FROM (SELECT SUM(x.a) AS s FROM x AS x) AS q"
        self.assertEqual(merge(sql), sql)

    def test_wraps_merged_expression_to_keep_precedence(self):
        self.assertEqual(
            merge("SELECT q.p * 2 AS r FROM (SELECT x.a + 1 AS p FROM x AS x) AS q"),
            "SELECT (x.a + 1) * 2 AS r FROM x AS x",
        )

    def test_constant_on_null_extended_side_is_not_merged(self):
        # Merging would turn the NULL-extended `k` into a constant 1 for unmatched rows
        sql = "SELECT x.a AS a, q.k AS k FROM x AS x LEFT JOIN (SELECT y.b AS b, 1 AS k FROM y AS y) AS q ON x.b = q.b"
        self.assertEqual(merge(sql), sql)

    def test_renames_conflicting_inner_source(self):
        sql = (
            "SELECT q.a AS a, y.b AS b FROM (SELECT y.a AS a FROM "
            "(SELECT x.a AS a FROM x AS x GROUP BY x.a) AS y) AS q CROSS JOIN y AS y"
        )
        self.assertEqual(
            merge(sql),
            "SELECT y_2.a AS a, y.b AS b FROM (SELECT x.a AS a FROM x AS x GROUP BY x.a) AS y_2 "
            "CROSS JOIN y AS y",
        )

    def test_numeric_literal_in_group_by_becomes_its_own_ordinal(self):
        # q.c is the *second* outer projection, so the merged GROUP BY ordinal must be 2.
        # Ordinal 1 would point at x.b instead of the constant.
        sql = (
            "SELECT q.b AS b, q.c AS c FROM (SELECT x.b AS b, 1 AS c FROM x AS x) AS q "
            "GROUP BY q.b, q.c"
        )
        self.assertEqual(merge(sql), "SELECT x.b AS b, 1 AS c FROM x AS x GROUP BY x.b, 2")

    def test_numeric_literal_group_by_ordinal_with_leading_unrelated_column(self):
        sql = (
            "SELECT y.c AS yc, q.one AS one, COUNT(*) AS n "
            "FROM (SELECT x.b AS b, 1 AS one FROM x AS x) AS q JOIN y AS y ON q.b = y.b "
            "GROUP BY y.c, q.one"
        )
        result = merge(sql)
        self.assertTrue(result.endswith("GROUP BY y.c, 2"), result)

    def test_optimize_preserves_results(self):
        con = duckdb_connection()
        for sql in (
            "SELECT q.b, q.c FROM (SELECT x.b AS b, 1 AS c FROM x) AS q GROUP BY q.b, q.c",
            "SELECT x.a, q.k FROM x LEFT JOIN (SELECT y.b, 1 AS k FROM y) AS q ON x.b = q.b",
            "SELECT NOT q.p FROM (SELECT x.a > 1 OR x.a IS NULL AS p FROM x) AS q",
            "SELECT q.r FROM (SELECT ROW_NUMBER() OVER (ORDER BY x.a) AS r FROM x) AS q WHERE q.r > 1",
            "SELECT q.one FROM (SELECT 1 AS one, x.a FROM x) AS q ORDER BY q.one",
        ):
            with self.subTest(sql=sql):
                optimized = optimize(parse(sql, "duckdb"), schema=SCHEMA, dialect="duckdb")
                self.assertEqual(rows(con, sql), rows(con, optimized.sql("duckdb")))
