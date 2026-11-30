import pytest

from sqlglot import parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.journal import Journal, revert
from sqlglot.optimizer.pushdown_projections import (
    projection_reachability,
    prune_projections,
    pushdown_projections,
)

from tests.agent.helpers import duckdb_connection, qualified, run


def pushed(sql, dialect="duckdb"):
    return pushdown_projections(qualified(sql, dialect=dialect)).sql(dialect)


@pytest.fixture(scope="module")
def con():
    return duckdb_connection()


@pytest.mark.parametrize(
    "sql, expected",
    [
        (
            "SELECT q.a FROM (SELECT x.a, x.b FROM x) AS q",
            'SELECT "q"."a" AS "a" FROM (SELECT "x"."a" AS "a" FROM "x" AS "x") AS "q"',
        ),
        (
            "WITH c AS (SELECT a, b FROM x) SELECT c.a FROM c",
            'WITH "c" AS (SELECT "x"."a" AS "a" FROM "x" AS "x") SELECT "c"."a" AS "a" FROM "c" AS "c"',
        ),
        # UNION ALL prunes both operands by position
        (
            "SELECT q.a FROM (SELECT a, b FROM x UNION ALL SELECT b, c FROM y) AS q",
            'SELECT "q"."a" AS "a" FROM (SELECT "x"."a" AS "a" FROM "x" AS "x" '
            'UNION ALL SELECT "y"."b" AS "b" FROM "y" AS "y") AS "q"',
        ),
        # INTERSECT / EXCEPT compare whole rows
        (
            "SELECT q.a FROM (SELECT a, b FROM x INTERSECT SELECT b, c FROM y) AS q",
            'SELECT "q"."a" AS "a" FROM (SELECT "x"."a" AS "a", "x"."b" AS "b" FROM "x" AS "x" '
            'INTERSECT SELECT "y"."b" AS "b", "y"."c" AS "c" FROM "y" AS "y") AS "q"',
        ),
        # GROUP BY ordinals are renumbered after pruning
        (
            "SELECT q.s FROM (SELECT b, a, SUM(b) AS s FROM x GROUP BY 2, 1) AS q",
            'SELECT "q"."s" AS "s" FROM (SELECT SUM("x"."b") AS "s" FROM "x" AS "x" GROUP BY "x"."a", "x"."b") AS "q"',
        ),
        # All projections unused -> placeholder
        (
            "SELECT 1 AS one FROM (SELECT x.a, x.b FROM x) AS q",
            'SELECT 1 AS "one" FROM (SELECT 1 AS _ FROM "x" AS "x") AS "q"',
        ),
        (
            "SELECT 1 AS one FROM (SELECT x.a, SUM(x.b) AS s FROM x GROUP BY x.a) AS q",
            'SELECT 1 AS "one" FROM (SELECT MAX(1) AS _ FROM "x" AS "x" GROUP BY "x"."a") AS "q"',
        ),
    ],
)
def test_pushdown_sql(sql, expected):
    assert pushed(sql) == expected


def test_requires_expanded_stars():
    with pytest.raises(OptimizeError):
        pushdown_projections(parse_one("SELECT q.a FROM (SELECT * FROM x) AS q"))


def test_journal_reverts_pruning():
    expression = qualified("SELECT q.a FROM (SELECT x.a, x.b FROM x) AS q")
    original = expression.sql()
    journal = Journal()
    pushdown_projections(expression, journal=journal)
    assert expression.sql() != original
    revert(journal)
    assert expression.sql() == original


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT q.a FROM (SELECT x.a, x.b FROM x) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x UNION ALL SELECT b, c FROM y) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x INTERSECT SELECT b, c FROM y) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x EXCEPT SELECT b, c FROM y) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x GROUP BY a, b) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x ORDER BY 2 LIMIT 2) AS q",
        "SELECT q.a FROM (SELECT a, b, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM x) AS q WHERE q.a > 1",
        "SELECT q.a FROM (SELECT a, b FROM x UNION ALL BY NAME SELECT c AS a, b FROM y) AS q",
        "SELECT q.c FROM (SELECT a AS c, COUNT(*) AS n FROM x GROUP BY ALL) AS q",
        "SELECT q.n FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q",
        "SELECT a FROM x WHERE EXISTS (SELECT y.b, y.c FROM y WHERE y.b = x.b)",
        # Aggregate projections decide the cardinality of a query without GROUP BY
        "SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q",
        "SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x GROUP BY ALL) AS q",
        # Set-returning functions decide the number of rows
        "SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS e FROM x) AS q",
        # DISTINCT deduplicates on every projection
        "SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q",
        "SELECT q.a FROM (SELECT a, b FROM x UNION SELECT b, c FROM y) AS q",
    ],
)
def test_pushdown_preserves_results(con, sql):
    assert run(con, pushed(sql)) == run(con, sql)


def test_aggregate_without_group_by_is_kept():
    # pushdown_projections.py: `not group and (group_all and ...)` can never be true, so a constant
    # projection no longer depends on the aggregate that makes the query return a single row.
    assert pushed("SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q") == (
        'SELECT "q"."c" AS "c" FROM (SELECT 1 AS "c", COUNT(*) AS "n" FROM "x" AS "x") AS "q"'
    )


def test_set_returning_function_is_kept():
    # _projection_properties never searches for SET_RETURNING_FUNCTIONS, so has_srf is always False.
    assert pushed("SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS e FROM x) AS q") == (
        'SELECT "q"."a" AS "a" FROM (SELECT "x"."a" AS "a", UNNEST([1, 2]) AS "e" FROM "x" AS "x") AS "q"'
    )


def test_select_distinct_keeps_all_projections():
    assert pushed("SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q") == (
        'SELECT "q"."a" AS "a" FROM (SELECT DISTINCT "x"."a" AS "a", "x"."b" AS "b" FROM "x" AS "x") AS "q"'
    )


def test_prune_projections_remove_ctes_keeps_used_ctes():
    # `with_node is not None or not with_node.expressions` drops the whole WITH as soon as one CTE is unused.
    expression = qualified(
        "WITH c1 AS (SELECT a FROM x), c2 AS (SELECT b FROM y), c3 AS (SELECT b FROM x) "
        "SELECT c1.a, (SELECT MAX(c3.b) FROM c3) AS m FROM c1"
    )
    prune_projections(projection_reachability(expression, whole_query=True), 0, remove_ctes=True)
    assert expression.sql("duckdb") == (
        'WITH "c1" AS (SELECT "x"."a" AS "a" FROM "x" AS "x"), '
        '"c3" AS (SELECT "x"."b" AS "b" FROM "x" AS "x") '
        'SELECT "c1"."a" AS "a", (SELECT MAX("c3"."b") AS "_col_0" FROM "c3" AS "c3") AS "m" FROM "c1" AS "c1"'
    )


def test_prune_projections_remove_ctes_drops_with_when_empty():
    expression = qualified("WITH c AS (SELECT a FROM x) SELECT 1 AS one")
    prune_projections(projection_reachability(expression, whole_query=True), 0, remove_ctes=True)
    assert expression.sql("duckdb") == 'SELECT 1 AS "one"'


def test_reachability_per_output():
    expression = qualified("WITH q AS (SELECT a, b, x.a + 1 AS c FROM x) SELECT q.a AS u, q.b AS v FROM q WHERE q.c > 0")
    reachability = projection_reachability(expression)
    cte_scope = next(s for s in reachability.scopes if s.is_cte)
    # a needed by output 0, b by output 1, c (WHERE) by both
    assert reachability.selections[cte_scope] == [0b01, 0b10, 0b11]
