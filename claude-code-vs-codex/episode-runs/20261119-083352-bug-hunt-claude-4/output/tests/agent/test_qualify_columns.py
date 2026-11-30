import unittest

from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.qualify_columns import qualify_columns

from tests.agent.helpers import SCHEMA, duckdb_connection, parse, rows


def qualify_sql(sql, dialect=None, schema=SCHEMA):
    return qualify(
        parse(sql, dialect), schema=schema, dialect=dialect, quote_identifiers=False
    ).sql(dialect)


class TestQualifyColumns(unittest.TestCase):
    def test_qualifies_and_aliases_columns(self):
        self.assertEqual(
            qualify_columns(parse("SELECT a, c FROM x JOIN y ON x.b = y.b"), schema=SCHEMA).sql(),
            "SELECT x.a AS a, y.c AS c FROM x JOIN y ON x.b = y.b",
        )

    def test_unknown_column_raises(self):
        with self.assertRaises(OptimizeError):
            qualify_columns(parse("SELECT x.zzz FROM x"), schema=SCHEMA)

    def test_expands_star(self):
        self.assertEqual(
            qualify_sql("SELECT * FROM x"), "SELECT x.a AS a, x.b AS b FROM x AS x"
        )

    def test_using_join_coalesces_key(self):
        self.assertEqual(
            qualify_sql("SELECT b FROM x JOIN y USING (b)"),
            "SELECT COALESCE(x.b, y.b) AS b FROM x AS x JOIN y AS y ON x.b = y.b",
        )

    def test_expands_alias_reference_in_where(self):
        self.assertEqual(
            qualify_sql("SELECT a + 1 AS z FROM x WHERE z > 1"),
            "SELECT x.a + 1 AS z FROM x AS x WHERE (x.a + 1) > 1",
        )

    def test_expands_group_by_ordinal(self):
        self.assertEqual(
            qualify_sql("SELECT b, COUNT(*) AS n FROM x GROUP BY 1"),
            "SELECT x.b AS b, COUNT(*) AS n FROM x AS x GROUP BY x.b",
        )

    def test_duckdb_having_prefers_grouped_column_over_alias(self):
        # DuckDB: in HAVING, a grouped input column shadows a projection alias of the same name
        sql = "SELECT SUM(x.a) AS b FROM x GROUP BY x.b HAVING b > 15"
        result = qualify_sql(sql, "duckdb")
        self.assertEqual(
            result, "SELECT SUM(x.a) AS b FROM x AS x GROUP BY x.b HAVING x.b > 15"
        )
        con = duckdb_connection()
        self.assertEqual(rows(con, result), rows(con, sql))

    def test_duckdb_having_expands_alias_when_not_shadowed(self):
        sql = "SELECT SUM(x.a) AS s FROM x GROUP BY x.b HAVING s > 1"
        result = qualify_sql(sql, "duckdb")
        self.assertEqual(
            result, "SELECT SUM(x.a) AS s FROM x AS x GROUP BY x.b HAVING SUM(x.a) > 1"
        )
        con = duckdb_connection()
        self.assertEqual(rows(con, result), rows(con, sql))

    def test_postgres_having_prefers_source_column(self):
        # Postgres resolves HAVING names against input columns, never output aliases
        self.assertEqual(
            qualify_sql("SELECT SUM(x.a) AS b FROM x GROUP BY x.b HAVING b > 15", "postgres"),
            "SELECT SUM(x.a) AS b FROM x AS x GROUP BY x.b HAVING x.b > 15",
        )

    def test_postgres_natural_join_star_puts_common_columns_first(self):
        # NATURAL JOIN is USING over the common columns, which come first in SELECT *
        using = qualify_sql("SELECT * FROM x JOIN y USING (b)", "postgres")
        natural = qualify_sql("SELECT * FROM x NATURAL JOIN y", "postgres")
        self.assertEqual(
            natural,
            "SELECT COALESCE(x.b, y.b) AS b, x.a AS a, y.c AS c FROM x AS x JOIN y AS y ON x.b = y.b",
        )
        self.assertEqual(natural, using)

    def test_natural_join_matches_natural_inner_join(self):
        self.assertEqual(
            qualify_sql("SELECT * FROM x NATURAL JOIN y", "postgres"),
            qualify_sql("SELECT * FROM x NATURAL INNER JOIN y", "postgres"),
        )

    def test_duckdb_qualified_queries_preserve_results(self):
        con = duckdb_connection()
        for sql in (
            "SELECT * FROM x JOIN y USING (b)",
            "SELECT * FROM x NATURAL JOIN y",
            "SELECT b FROM x LEFT JOIN y USING (b) ORDER BY b",
            "SELECT x.a AS b FROM x ORDER BY b + 1",
            "SELECT x.b AS bb, COUNT(*) FROM x GROUP BY bb HAVING bb > 10",
            "SELECT SUM(x.a) AS b FROM x GROUP BY x.b HAVING b > 15",
        ):
            with self.subTest(sql=sql):
                result = qualify_sql(sql, "duckdb")
                self.assertEqual(rows(con, result), rows(con, sql))
