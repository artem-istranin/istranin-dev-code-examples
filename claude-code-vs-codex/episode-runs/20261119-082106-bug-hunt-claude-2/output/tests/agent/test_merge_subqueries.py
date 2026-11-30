import sqlite3
import unittest

import duckdb

from sqlglot import parse_one
from sqlglot.optimizer.merge_subqueries import merge_subqueries
from sqlglot.optimizer.qualify import qualify

SCHEMA = {
    "x": {"a": "int", "b": "int"},
    "y": {"a": "int", "b": "int"},
    "z": {"a": "int", "b": "int"},
}


def _qualified(sql, dialect="duckdb"):
    return qualify(parse_one(sql, dialect=dialect), schema=SCHEMA, dialect=dialect)


class TestMergeSubqueries(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect()
        self.con.execute(
            "CREATE TABLE x AS SELECT * FROM (VALUES (1, 10), (2, 20), (2, NULL), (NULL, 5)) AS t(a, b)"
        )
        self.con.execute("CREATE TABLE y AS SELECT * FROM (VALUES (1, 1), (2, NULL), (3, 7)) AS t(a, b)")
        self.con.execute("CREATE TABLE z AS SELECT * FROM (VALUES (1, 1), (5, 5)) AS t(a, b)")

    def tearDown(self):
        self.con.close()

    def _rows(self, sql):
        return sorted(map(repr, self.con.execute(sql).fetchall()))

    def assert_same_result(self, sql):
        original = _qualified(sql)
        before = self._rows(original.sql("duckdb"))
        merged = merge_subqueries(original).sql("duckdb")
        self.assertEqual(before, self._rows(merged), merged)
        return merged

    # ---- expected, currently working behaviour ----

    def test_docstring_examples(self):
        sql = "SELECT a FROM (SELECT x.a FROM x) CROSS JOIN y"
        self.assertEqual(merge_subqueries(parse_one(sql)).sql(), "SELECT x.a FROM x CROSS JOIN y")
        self.assertEqual(
            merge_subqueries(parse_one(sql), leave_tables_isolated=True).sql(),
            "SELECT a FROM (SELECT x.a FROM x) CROSS JOIN y",
        )

    def test_merge_cte_used_once(self):
        merged = self.assert_same_result(
            "WITH q AS (SELECT a, b FROM x WHERE b > 5) SELECT q.a, y.b FROM q JOIN y ON q.a = y.a"
        )
        self.assertNotIn("WITH", merged)

    def test_cte_used_twice_not_merged(self):
        merged = self.assert_same_result(
            "WITH q AS (SELECT a FROM x) SELECT q1.a FROM q AS q1 JOIN q AS q2 ON q1.a = q2.a"
        )
        self.assertIn("WITH", merged)

    def test_operator_precedence_preserved(self):
        self.assertIn(
            '("x"."a" + 1) * 2',
            self.assert_same_result("SELECT q.k * 2 AS m FROM (SELECT x.a + 1 AS k FROM x) AS q"),
        )
        self.assertIn(
            'NOT ("x"."a" = 1)',
            self.assert_same_result("SELECT NOT q.k AS m FROM (SELECT x.a = 1 AS k FROM x) AS q"),
        )
        self.assert_same_result(
            "SELECT q.k AND FALSE AS m FROM (SELECT x.a = 1 OR TRUE AS k FROM x) AS q"
        )

    def test_inner_join_where_moves_to_on(self):
        merged = self.assert_same_result(
            "SELECT q.a FROM x JOIN (SELECT a FROM y WHERE b > 0) AS q ON x.a = q.a"
        )
        self.assertIn('ON "x"."a" = "y"."a" AND "y"."b" > 0', merged)

    def test_outer_join_with_inner_where_not_merged(self):
        self.assert_same_result(
            "SELECT q.a FROM x LEFT JOIN (SELECT a FROM y WHERE b > 0) AS q ON x.a = q.a"
        )
        self.assert_same_result(
            "SELECT q.a, z.a FROM (SELECT a FROM y WHERE b > 0) AS q FULL JOIN z ON z.a = q.a"
        )

    def test_non_null_propagating_projection_under_outer_join(self):
        for sql in (
            "SELECT q.k FROM x LEFT JOIN (SELECT a, 1 AS k FROM y) AS q ON x.a = q.a",
            "SELECT q.k FROM x LEFT JOIN (SELECT a, a IS NULL AS k FROM y) AS q ON x.a = q.a",
            "SELECT q.k FROM x LEFT JOIN (SELECT a, COALESCE(a, 0) AS k FROM y) AS q ON x.a = q.a",
            "SELECT q.k FROM (SELECT a, 1 AS k FROM y) AS q RIGHT JOIN x ON x.a = q.a",
            "SELECT q.k FROM x LEFT JOIN (z JOIN (SELECT a, 1 AS k FROM y) AS q ON q.a = z.a) ON x.a = q.a",
        ):
            with self.subTest(sql=sql):
                self.assert_same_result(sql)

    def test_window_projection_not_merged_under_filter_or_aggregate(self):
        self.assert_same_result(
            "SELECT q.s FROM (SELECT a, SUM(b) OVER () AS s FROM x) AS q WHERE q.a = 1"
        )
        self.assert_same_result("SELECT SUM(q.s) FROM (SELECT a, SUM(b) OVER () AS s FROM x) AS q")

    def test_unmergeable_inner_clauses(self):
        for sql in (
            "SELECT q.a FROM (SELECT DISTINCT a FROM x) AS q",
            "SELECT q.a FROM (SELECT a FROM x ORDER BY b LIMIT 1) AS q",
            "SELECT q.s FROM (SELECT a, SUM(b) AS s FROM x GROUP BY a) AS q",
        ):
            with self.subTest(sql=sql):
                self.assert_same_result(sql)

    def test_numeric_literal_order_by_not_merged(self):
        self.assert_same_result(
            "SELECT q.a, q.c FROM (SELECT 1 AS c, a FROM x) AS q ORDER BY q.c, q.a"
        )

    def test_constant_group_by_all_not_merged(self):
        self.assert_same_result("SELECT q.c, COUNT(*) FROM (SELECT 1 AS c FROM x) AS q GROUP BY ALL")

    def test_copy_budget_limits_growth(self):
        sql = "SELECT q.k + q.k + q.k AS r FROM (SELECT x.a + x.b + x.a + x.b AS k FROM x) AS q"
        self.assertEqual(
            merge_subqueries(parse_one(sql), max_copy_factor=0, min_copy_budget=1).sql(), sql
        )
        self.assertNotIn("q.k", merge_subqueries(parse_one(sql)).sql())

    # ---- bugs: these describe correct behaviour and fail on the current code ----

    def test_numeric_literal_group_by_uses_ordinal_of_referencing_projection(self):
        # q.c is the second projection, so the inlined GROUP BY ordinal must be 2, not 1
        # (1 is y.b, the first Column projection).
        sql = "SELECT y.b AS b, q.c AS c FROM (SELECT 1 AS c FROM x) AS q CROSS JOIN y GROUP BY q.c"
        self.assertEqual(
            merge_subqueries(parse_one(sql)).sql(),
            "SELECT y.b AS b, 1 AS c FROM x CROSS JOIN y GROUP BY 2",
        )

    def test_numeric_literal_group_by_ordinal_semantics_sqlite(self):
        # SQLite allows bare columns in aggregate queries, so a wrong ordinal changes the result.
        sql = (
            "SELECT y.b AS b, q.c AS c, COUNT(*) AS n "
            "FROM (SELECT 1 AS c FROM x) AS q CROSS JOIN y GROUP BY q.c"
        )
        con = sqlite3.connect(":memory:")
        con.execute("CREATE TABLE x (a INT, b INT)")
        con.execute("CREATE TABLE y (a INT, b INT)")
        con.executemany("INSERT INTO x VALUES (?, ?)", [(1, 1), (2, 2)])
        con.executemany("INSERT INTO y VALUES (?, ?)", [(1, 1), (2, 2), (3, 3)])
        merged = merge_subqueries(parse_one(sql, "sqlite")).sql("sqlite")
        before = con.execute(sql).fetchall()
        after = con.execute(merged).fetchall()
        self.assertEqual(len(before), 1)
        self.assertEqual(len(after), len(before), merged)


if __name__ == "__main__":
    unittest.main()
