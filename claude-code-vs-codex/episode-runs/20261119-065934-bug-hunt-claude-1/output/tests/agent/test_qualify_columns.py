import pytest

from sqlglot import parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify_columns import qualify_columns, validate_qualify_columns

from tests.agent.helpers import SCHEMA, duckdb_connection, qualified, run

QSCHEMA = {**SCHEMA, "x": {"a": "INT", "b": "INT", "ab": "INT"}}


def q(sql, dialect=None):
    return qualified(sql, dialect=dialect, schema=QSCHEMA).sql(dialect)


@pytest.fixture(scope="module")
def con():
    return duckdb_connection()


@pytest.mark.parametrize(
    "dialect, sql, expected",
    [
        (None, "SELECT a + 1, b FROM x", 'SELECT "x"."a" + 1 AS "_col_0", "x"."b" AS "b" FROM "x" AS "x"'),
        (None, "SELECT (SELECT 1), a FROM x", 'SELECT (SELECT 1 AS "1") AS "_col_0", "x"."a" AS "a" FROM "x" AS "x"'),
        (
            None,
            "SELECT a AS b, b AS a FROM x GROUP BY 1, 2",
            'SELECT "x"."a" AS "b", "x"."b" AS "a" FROM "x" AS "x" GROUP BY "x"."a", "x"."b"',
        ),
        (
            None,
            "SELECT a + 1 AS k FROM x GROUP BY 1 ORDER BY 1",
            'SELECT "x"."a" + 1 AS "k" FROM "x" AS "x" GROUP BY "x"."a" + 1 ORDER BY "k"',
        ),
        (
            "duckdb",
            "SELECT a AS k, k + 1 AS j FROM x WHERE j > 1",
            'SELECT "x"."a" AS "k", "x"."a" + 1 AS "j" FROM "x" AS "x" WHERE ("x"."a" + 1) > 1',
        ),
        (
            "duckdb",
            "SELECT SUM(a) AS s, b FROM x GROUP BY b HAVING s > 1",
            'SELECT SUM("x"."a") AS "s", "x"."b" AS "b" FROM "x" AS "x" GROUP BY "x"."b" HAVING SUM("x"."a") > 1',
        ),
        ("snowflake", "SELECT * ILIKE 'a%' FROM x", 'SELECT "X"."A" AS "A", "X"."AB" AS "AB" FROM "X" AS "X"'),
        ("snowflake", "SELECT * ILIKE 'a_' FROM x", 'SELECT "X"."AB" AS "AB" FROM "X" AS "X"'),
        (
            "snowflake",
            "SELECT * EXCLUDE (a) RENAME (b AS bb) FROM x",
            'SELECT "X"."B" AS "BB", "X"."AB" AS "AB" FROM "X" AS "X"',
        ),
        (
            "bigquery",
            "SELECT * REPLACE (a + 1 AS a) FROM x",
            "SELECT `x`.`a` + 1 AS `a`, `x`.`b` AS `b`, `x`.`ab` AS `ab` FROM `x` AS `x`",
        ),
        ("snowflake", "SELECT t.$2 FROM x AS t", 'SELECT "T"."B" AS "B" FROM "X" AS "T"'),
        (
            "snowflake",
            "WITH c(p, r) AS (SELECT a, b FROM x) SELECT p FROM c",
            'WITH "C" AS (SELECT "X"."A" AS "P", "X"."B" AS "R" FROM "X" AS "X") SELECT "C"."P" AS "P" FROM "C" AS "C"',
        ),
        (
            "duckdb",
            "SELECT * FROM x JOIN y USING (b) JOIN z USING (c)",
            'SELECT "x"."a" AS "a", COALESCE("x"."b", "y"."b") AS "b", "x"."ab" AS "ab", '
            'COALESCE("y"."c", "z"."c") AS "c", "z"."d" AS "d" FROM "x" AS "x" '
            'JOIN "y" AS "y" ON "x"."b" = "y"."b" JOIN "z" AS "z" ON "y"."c" = "z"."c"',
        ),
        (
            "postgres",
            "SELECT * FROM x JOIN y USING (b) JOIN z USING (c)",
            'SELECT COALESCE("y"."c", "z"."c") AS "c", COALESCE("x"."b", "y"."b") AS "b", "x"."a" AS "a", '
            '"x"."ab" AS "ab", "z"."d" AS "d" FROM "x" AS "x" '
            'JOIN "y" AS "y" ON "x"."b" = "y"."b" JOIN "z" AS "z" ON "y"."c" = "z"."c"',
        ),
        (
            "postgres",
            "SELECT * FROM x NATURAL JOIN y",
            'SELECT "x"."a" AS "a", COALESCE("x"."b", "y"."b") AS "b", "x"."ab" AS "ab", "y"."c" AS "c" '
            'FROM "x" AS "x" JOIN "y" AS "y" ON "x"."b" = "y"."b"',
        ),
        (
            None,
            "WITH RECURSIVE t AS (SELECT 1 AS n UNION ALL SELECT n + 1 AS n FROM t WHERE n < 3) SELECT n FROM t",
            'WITH RECURSIVE "t" AS (SELECT 1 AS "n" UNION ALL SELECT "t"."n" + 1 AS "n" FROM "t" AS "t" '
            'WHERE "t"."n" < 3) SELECT "t"."n" AS "n" FROM "t" AS "t"',
        ),
    ],
)
def test_qualify_sql(dialect, sql, expected):
    assert q(sql, dialect) == expected


def test_unknown_column_raises():
    with pytest.raises(OptimizeError):
        qualify_columns(parse_one("SELECT x.nope FROM x"), schema=QSCHEMA)


def test_ambiguous_column_is_rejected_by_validation():
    expression = qualify_columns(parse_one("SELECT b FROM x CROSS JOIN y"), schema=QSCHEMA)
    with pytest.raises(OptimizeError):
        validate_qualify_columns(expression)


def test_using_with_mismatched_column_raises():
    with pytest.raises(OptimizeError):
        qualify_columns(parse_one("SELECT * FROM x JOIN z USING (a)"), schema=QSCHEMA)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a, b FROM x JOIN y USING (b)",
        "SELECT * FROM x JOIN y USING (b) JOIN z USING (c)",
        "SELECT * FROM x NATURAL JOIN y",
        "SELECT * FROM x LEFT JOIN y USING (b) FULL JOIN z USING (c)",
        "SELECT b FROM x FULL JOIN y USING (b)",
        "SELECT b, COUNT(*) FROM x FULL JOIN y USING (b) GROUP BY b",
        "SELECT * FROM x LEFT JOIN y USING (b) LEFT JOIN y AS y2 USING (b)",
        "SELECT x.* FROM x JOIN y USING (b)",
        "SELECT * EXCLUDE (b) FROM x JOIN y USING (b)",
        "SELECT * FROM (SELECT a, b FROM x) q JOIN (SELECT b, c FROM y) r USING (b)",
        "SELECT a + 1 AS a2, a2 * 2 AS a3 FROM x",
        "SELECT a AS k, COUNT(*) AS n FROM x GROUP BY k",
        "SELECT a AS k, COUNT(*) AS n FROM x GROUP BY 1 HAVING n > 1",
        "SELECT a, b AS a2 FROM x ORDER BY a2",
        "SELECT x.a AS b FROM x WHERE b > 1",
        "SELECT a AS b, b AS a FROM x ORDER BY a",
        "SELECT a, SUM(b) AS b FROM x GROUP BY a HAVING b > 1",
        "SELECT b AS c FROM x GROUP BY b HAVING c > 1",
        "SELECT DISTINCT ON (a) a, b FROM x ORDER BY a, b",
        "SELECT x.a AS a FROM x QUALIFY ROW_NUMBER() OVER (PARTITION BY a ORDER BY b) = 1",
        "SELECT * REPLACE (a + 1 AS a) FROM x",
        "SELECT a, (SELECT MAX(c) FROM y WHERE y.b = x.b) AS m FROM x",
        "SELECT a, b FROM x UNION ALL BY NAME SELECT b, c AS a FROM y",
        "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t WHERE n < 3) SELECT n FROM t",
        # COLUMNS(...) is not expanded, but USING is rewritten into ON, so the
        # regex now matches both x.b and y.b instead of the single merged b column
        "SELECT COLUMNS('^b') FROM x JOIN y USING (b)",
    ],
)
def test_qualify_preserves_results(con, sql):
    out = qualified(sql, dialect="duckdb", schema=SCHEMA).sql("duckdb")
    assert run(con, out) == run(con, sql)
