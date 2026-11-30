import unittest

import duckdb

from sqlglot import exp, parse_one
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)
from sqlglot.optimizer.qualify import qualify

SCHEMA = {
    "x": {"a": "int", "b": "int", "arr": "int[]"},
    "y": {"a": "int", "b": "int"},
}


def _qualified(sql, dialect="duckdb"):
    return qualify(parse_one(sql, dialect=dialect), schema=SCHEMA, dialect=dialect)


def _pushdown(sql, dialect="duckdb"):
    return pushdown_projections(_qualified(sql, dialect)).sql(dialect)


def _projection_names(select):
    return [s.alias_or_name for s in select.selects]


class TestPushdownProjections(unittest.TestCase):
    def setUp(self):
        self.con = duckdb.connect()
        self.con.execute(
            "CREATE TABLE x AS SELECT * FROM (VALUES (1, 10, [1, 2, 3]), (1, 20, [4]), "
            "(2, 20, []), (NULL, 5, [7, 8])) AS t(a, b, arr)"
        )
        self.con.execute("CREATE TABLE y AS SELECT * FROM (VALUES (1, 1), (1, 1), (3, 7)) AS t(a, b)")

    def tearDown(self):
        self.con.close()

    def assert_same_result(self, sql):
        """Pruning projections must never change the result of a query."""
        original = _qualified(sql)
        before = sorted(map(repr, self.con.execute(original.sql("duckdb")).fetchall()))
        pruned = pushdown_projections(original).sql("duckdb")
        after = sorted(map(repr, self.con.execute(pruned).fetchall()))
        self.assertEqual(before, after, pruned)
        return pruned

    # ---- expected, currently working behaviour ----

    def test_docstring_example(self):
        sql = "SELECT y.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x) AS y"
        self.assertEqual(
            pushdown_projections(parse_one(sql)).sql(),
            "SELECT y.a AS a FROM (SELECT x.a AS a FROM x) AS y",
        )

    def test_where_column_is_retained(self):
        pruned = self.assert_same_result("SELECT q.a FROM (SELECT a, b FROM x) AS q WHERE q.b > 5")
        self.assertIn('"x"."b" AS "b"', pruned)

    def test_unused_column_removed_from_cte(self):
        expression = pushdown_projections(
            _qualified("WITH q AS (SELECT a, b FROM x) SELECT q.a FROM q")
        )
        self.assertEqual(_projection_names(expression.find(exp.CTE).this), ["a"])

    def test_empty_projection_list_gets_placeholder(self):
        self.assertIn('SELECT 1 AS _ FROM "x"', _pushdown("SELECT 1 AS o FROM (SELECT a FROM x)"))

    def test_empty_aggregate_projection_list_keeps_one_row(self):
        pruned = self.assert_same_result("SELECT 1 AS o FROM (SELECT SUM(a) AS s FROM x)")
        self.assertIn("MAX(1) AS _", pruned)

    def test_group_by_ordinal_renumbered(self):
        expression = pushdown_projections(
            parse_one(
                "SELECT q.s AS s FROM (SELECT x.z AS z, 0 AS c, x.a AS a, SUM(x.b) AS s "
                "FROM x GROUP BY x.z, 2, 3) AS q"
            )
        )
        self.assertEqual(
            expression.sql(),
            "SELECT q.s AS s FROM (SELECT 0 AS c, x.a AS a, SUM(x.b) AS s "
            "FROM x GROUP BY x.z, 1, 2) AS q",
        )

    def test_order_by_ordinal_prefix_kept(self):
        pruned = self.assert_same_result(
            "SELECT q.a FROM (SELECT a, b FROM x ORDER BY 2 LIMIT 1) AS q"
        )
        self.assertIn('"x"."b" AS "b"', pruned)

    def test_intersect_keeps_all_columns(self):
        self.assert_same_result(
            "SELECT q.a FROM (SELECT a, b FROM x INTERSECT SELECT a, b FROM y) AS q"
        )

    def test_union_all_prunes_both_branches(self):
        pruned = self.assert_same_result(
            "SELECT q.a FROM (SELECT a, b FROM x UNION ALL SELECT a, b FROM y) AS q"
        )
        self.assertNotIn('AS "b"', pruned)

    def test_semi_join_source_keeps_columns(self):
        self.assert_same_result("SELECT q.a FROM (SELECT a, b FROM x) AS q WHERE q.a IN (SELECT a FROM y)")

    def test_window_qualify(self):
        self.assert_same_result(
            "SELECT q.a FROM (SELECT a, ROW_NUMBER() OVER (PARTITION BY a ORDER BY b) AS r FROM x QUALIFY r = 1) AS q"
        )

    def test_unresolved_star_raises(self):
        from sqlglot.errors import OptimizeError

        with self.assertRaises(OptimizeError):
            pushdown_projections(parse_one("SELECT q.a FROM (SELECT * FROM x) AS q"))

    # ---- bugs: these describe correct behaviour and fail on the current code ----

    def test_select_distinct_projections_are_not_pruned(self):
        # DISTINCT a, b yields one row per distinct (a, b) pair; dropping b changes row count.
        pruned = self.assert_same_result("SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q")
        self.assertIn('"x"."b" AS "b"', pruned)

    def test_union_distinct_projections_are_not_pruned(self):
        pruned = self.assert_same_result(
            "SELECT q.a FROM (SELECT a, b FROM x UNION SELECT a, b FROM y) AS q"
        )
        self.assertIn('"x"."b" AS "b"', pruned)
        self.assertIn('"y"."b" AS "b"', pruned)

    def test_set_returning_function_projection_is_not_pruned(self):
        # UNNEST in the projection multiplies rows, so it affects every output column.
        pruned = self.assert_same_result("SELECT q.a FROM (SELECT a, UNNEST(arr) AS u FROM x) AS q")
        self.assertIn("UNNEST", pruned)

    def test_explode_projection_is_not_pruned_spark(self):
        expression = pushdown_projections(
            parse_one("SELECT q.a AS a FROM (SELECT x.a AS a, EXPLODE(x.arr) AS u FROM x) AS q", "spark")
        )
        self.assertEqual(_projection_names(expression.find(exp.Subquery).this), ["a", "u"])

    def test_constant_with_aggregate_without_group_by(self):
        # SELECT 1, COUNT(*) FROM x returns one row; SELECT 1 FROM x returns one per row of x.
        self.assert_same_result("SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q")

    def test_constant_with_aggregate_group_by_all(self):
        # GROUP BY ALL with only a constant non-aggregate has no grouping key -> one row.
        self.assert_same_result(
            "SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x GROUP BY ALL) AS q"
        )

    def test_outer_or_inner_intersect_by_name_keeps_all_columns(self):
        # INTERSECT / EXCEPT compare whole rows; pruning b changes which rows match,
        # regardless of an INNER / FULL / LEFT set-operation modifier.
        for op in ("INNER INTERSECT DISTINCT", "FULL EXCEPT DISTINCT"):
            with self.subTest(op=op):
                sql = (
                    "SELECT q.a AS a FROM (SELECT x.a AS a, x.b AS b FROM x "
                    f"{op} BY NAME SELECT y.a AS a, y.b AS b FROM y) AS q"
                )
                expression = pushdown_projections(parse_one(sql, "bigquery"))
                self.assertEqual(expression.sql("bigquery"), sql)

    def test_prune_with_remove_ctes_keeps_used_ctes(self):
        expression = parse_one(
            "WITH a AS (SELECT x.a AS a FROM x), b AS (SELECT y.b AS b FROM y) "
            "SELECT a.a AS a FROM a"
        )
        reachability = projection_reachability(expression, whole_query=True)
        prune_projections(reachability, root=0, remove_ctes=True)
        self.assertEqual(
            expression.sql(), "WITH a AS (SELECT x.a AS a FROM x) SELECT a.a AS a FROM a"
        )


if __name__ == "__main__":
    unittest.main()
