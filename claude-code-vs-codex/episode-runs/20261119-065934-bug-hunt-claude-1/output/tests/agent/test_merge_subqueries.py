import pytest

from sqlglot.optimizer.merge_subqueries import merge_subqueries

from tests.agent.helpers import duckdb_connection, qualified, run


def merged(sql, **kwargs):
    return merge_subqueries(qualified(sql), **kwargs).sql("duckdb")


@pytest.fixture(scope="module")
def con():
    return duckdb_connection()


@pytest.mark.parametrize(
    "sql, expected",
    [
        (
            "SELECT q.a FROM (SELECT x.a FROM x) AS q",
            'SELECT "x"."a" AS "a" FROM "x" AS "x"',
        ),
        (
            "WITH c AS (SELECT x.a FROM x), d AS (SELECT y.b FROM y) SELECT c.a, d.b FROM c, d",
            'SELECT "x"."a" AS "a", "y"."b" AS "b" FROM "x" AS "x", "y" AS "y"',
        ),
        # A CTE referenced twice is not merged
        (
            "WITH c AS (SELECT x.a FROM x) SELECT c.a FROM c UNION ALL SELECT c.a FROM c",
            'WITH "c" AS (SELECT "x"."a" AS "a" FROM "x" AS "x") SELECT "c"."a" AS "a" FROM "c" AS "c" '
            'UNION ALL SELECT "c"."a" AS "a" FROM "c" AS "c"',
        ),
        # Conflicting inner source names are renamed
        (
            "SELECT x.a, q.b FROM x JOIN (SELECT x.b FROM x) AS q ON x.a = q.b",
            'SELECT "x"."a" AS "a", x_2."b" AS "b" FROM "x" AS "x" JOIN "x" AS x_2 ON "x"."a" = x_2."b"',
        ),
        # Operator precedence is preserved
        (
            "SELECT q.s * 2 AS r FROM (SELECT x.a + x.b AS s FROM x) AS q",
            'SELECT ("x"."a" + "x"."b") * 2 AS "r" FROM "x" AS "x"',
        ),
        (
            "SELECT q.s AND q.s AS r FROM (SELECT x.a = 1 OR x.b = 2 AS s FROM x) AS q",
            'SELECT ("x"."a" = 1 OR "x"."b" = 2) AND ("x"."a" = 1 OR "x"."b" = 2) AS "r" FROM "x" AS "x"',
        ),
        # Inner ORDER BY moves to a simple outer query, but not under DISTINCT
        (
            "SELECT q.a FROM (SELECT x.a FROM x ORDER BY x.b) AS q",
            'SELECT "x"."a" AS "a" FROM "x" AS "x" ORDER BY "x"."b"',
        ),
        (
            "SELECT DISTINCT q.a FROM (SELECT x.a FROM x ORDER BY x.b) AS q",
            'SELECT DISTINCT "x"."a" AS "a" FROM "x" AS "x"',
        ),
        # A literal under a bare ORDER BY key would become positional
        (
            "SELECT q.n FROM (SELECT 5 AS n, x.a FROM x) AS q ORDER BY q.n",
            'SELECT "q"."n" AS "n" FROM (SELECT 5 AS "n", "x"."a" AS "a" FROM "x" AS "x") AS "q" ORDER BY "q"."n"',
        ),
        # A constant projection of a null-extended source is not merged
        (
            "SELECT y.b, q.k FROM y LEFT JOIN (SELECT x.a, 1 AS k FROM x) AS q ON q.a = y.b",
            'SELECT "y"."b" AS "b", "q"."k" AS "k" FROM "y" AS "y" LEFT JOIN '
            '(SELECT "x"."a" AS "a", 1 AS "k" FROM "x" AS "x") AS "q" ON "q"."a" = "y"."b"',
        ),
        # Window functions are not merged into a filtered outer query
        (
            "SELECT q.r FROM (SELECT x.a, ROW_NUMBER() OVER (ORDER BY x.b) AS r FROM x) AS q WHERE q.a > 1",
            'SELECT "q"."r" AS "r" FROM (SELECT "x"."a" AS "a", ROW_NUMBER() OVER (ORDER BY "x"."b") AS "r" '
            'FROM "x" AS "x") AS "q" WHERE "q"."a" > 1',
        ),
        # A grouped numeric literal becomes the ordinal of the outer projection that selects it
        (
            "SELECT q.one AS one, x.b AS b FROM (SELECT 1 AS one FROM y) AS q CROSS JOIN x GROUP BY x.b, q.one",
            'SELECT 1 AS "one", "x"."b" AS "b" FROM "y" AS "y" CROSS JOIN "x" AS "x" GROUP BY "x"."b", 1',
        ),
    ],
)
def test_merge_sql(sql, expected):
    assert merged(sql) == expected


def test_group_by_literal_uses_ordinal_of_referencing_projection():
    # merge_subqueries.py `_merge_expressions`: the ordinal search uses `or` where `and` is meant,
    # so it stops at the first Column projection (x.b, ordinal 1) instead of q.one (ordinal 2).
    sql = "SELECT x.b AS b, q.one AS one FROM (SELECT 1 AS one FROM y) AS q CROSS JOIN x GROUP BY x.b, q.one"
    assert merged(sql) == (
        'SELECT "x"."b" AS "b", 1 AS "one" FROM "y" AS "y" CROSS JOIN "x" AS "x" GROUP BY "x"."b", 2'
    )


def test_numeric_literal_projection_after_non_column_projection(con):
    # The same broken condition evaluates `.table` on a non-Column projection (q.n + 1) and crashes.
    sql = "SELECT q.n + 1 AS m, q.a AS a FROM (SELECT 5 AS n, x.a FROM x) AS q ORDER BY q.n + 1"
    assert run(con, merged(sql)) == run(con, sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT x.a FROM x WHERE x.b > 1) AS q LEFT JOIN y ON q.a = y.b",
        "SELECT y.b, q.a, q.k FROM y LEFT JOIN (SELECT x.a, 1 AS k FROM x) AS q ON q.a = y.b",
        "SELECT y.b, q.k FROM y LEFT JOIN (SELECT x.a, COALESCE(x.b, 0) AS k FROM x) AS q ON q.a = y.b",
        "SELECT y.b, q.k FROM y LEFT JOIN (SELECT x.a, x.b IS NULL AS k FROM x) AS q ON q.a = y.b",
        "SELECT y.b, q.k FROM y LEFT JOIN (SELECT x.a, x.a + x.b AS k FROM x) AS q ON q.a = y.b",
        "SELECT y.b, q.k FROM y FULL JOIN (SELECT x.a, 'c' AS k FROM x) AS q ON q.a = y.b",
        "SELECT q.k, y.b FROM (SELECT x.a, 'c' AS k FROM x) AS q RIGHT JOIN y ON q.a = y.b",
        "SELECT q.a FROM (SELECT x.a FROM x WHERE x.a > 1) AS q RIGHT JOIN y ON q.a = y.b",
        "SELECT q.a FROM (SELECT x.a FROM x WHERE x.a > 1) AS q FULL JOIN y ON q.a = y.b",
        "SELECT y.b, q.a FROM y LEFT JOIN (SELECT x.a FROM x WHERE x.b > 1) AS q ON q.a = y.b",
        "SELECT q.k FROM z LEFT JOIN (y JOIN (SELECT x.a, 1 AS k FROM x) AS q ON TRUE) ON TRUE",
        "SELECT -q.s AS r FROM (SELECT x.a - x.b AS s FROM x) AS q",
        "SELECT q.s = FALSE AS r FROM (SELECT x.a = 1 AS s FROM x) AS q",
        "SELECT NOT q.s AS r FROM (SELECT x.a = 1 AS s FROM x) AS q",
        "SELECT q.s BETWEEN 1 AND 3 AS r FROM (SELECT x.a + x.b AS s FROM x) AS q",
        "SELECT q.a, q.cnt FROM (SELECT x.a, COUNT(*) OVER () AS cnt FROM x) AS q WHERE q.a > 1",
        "SELECT q.k, COUNT(*) AS n FROM (SELECT 1 AS k, x.a FROM x) AS q GROUP BY ALL",
        "SELECT x.b, q.one FROM (SELECT 1 AS one FROM y) AS q CROSS JOIN x GROUP BY x.b, q.one",
        "SELECT q.one, COUNT(*) AS n FROM (SELECT 1 AS one FROM y) AS q GROUP BY q.one",
        "WITH c AS (SELECT x.a, x.b FROM x) SELECT c1.a, c2.b FROM c AS c1 JOIN c AS c2 ON c1.a = c2.a",
        "SELECT * FROM (SELECT x.a, x.b FROM x) AS q JOIN (SELECT y.b, y.c FROM y) AS r USING (b)",
    ],
)
def test_merge_preserves_results(con, sql):
    assert run(con, merged(sql)) == run(con, sql)


def test_copy_budget_skips_explosive_merges():
    sql = "SELECT q.s + q.s + q.s AS r FROM (SELECT x.a + x.b AS s FROM x) AS q"
    assert merged(sql, max_copy_factor=0, min_copy_budget=0) == qualified(sql).sql("duckdb")
    assert merged(sql, max_copy_factor=None).startswith('SELECT ("x"."a" + "x"."b")')
