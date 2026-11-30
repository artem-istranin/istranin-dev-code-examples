import pytest
import sqlglot

from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify_columns import qualify_columns, qualify_outputs, validate_qualify_columns
from tests.agent.helpers import SCHEMA, qualified, run


def qc(sql, dialect=None, **kwargs):
    return qualified(sql, dialect=dialect, **kwargs).sql(dialect)


def assert_same_result(con, sql):
    optimized = qc(sql, "duckdb")
    assert run(con, optimized) == run(con, sql), optimized
    return optimized


# ---------------------------------------------------------------------------
# Basic behaviour (regression coverage)
# ---------------------------------------------------------------------------


def test_qualifies_and_aliases_columns():
    assert qc("SELECT a, b + 1 FROM x") == "SELECT x.a AS a, x.b + 1 AS _col_1 FROM x AS x"


def test_star_expansion():
    assert qc("SELECT * FROM x") == "SELECT x.a AS a, x.b AS b FROM x AS x"


def test_star_except_replace_rename():
    assert qc("SELECT * EXCLUDE (a) FROM x", "duckdb") == "SELECT x.b AS b FROM x AS x"
    assert (
        qc("SELECT * REPLACE (a + 1 AS a) FROM x", "duckdb")
        == "SELECT x.a + 1 AS a, x.b AS b FROM x AS x"
    )
    assert (
        qc("SELECT * RENAME (a AS aa) FROM x", "snowflake")
        == "SELECT X.A AS AA, X.B AS B FROM X AS X"
    )


def test_unknown_column_raises():
    with pytest.raises(OptimizeError):
        qc("SELECT x.nope FROM x")


def test_ambiguous_column_is_rejected():
    expression = qualify_columns(
        sqlglot.parse_one("SELECT b FROM x CROSS JOIN y"), schema=SCHEMA
    )
    with pytest.raises(OptimizeError):
        validate_qualify_columns(expression)


def test_alias_ref_expansion_in_where_and_group_by():
    assert qc("SELECT a + 1 AS z FROM x WHERE z > 1", "duckdb") == (
        "SELECT x.a + 1 AS z FROM x AS x WHERE (x.a + 1) > 1"
    )
    assert qc("SELECT a + 1 AS z FROM x GROUP BY z") == (
        "SELECT x.a + 1 AS z FROM x AS x GROUP BY x.a + 1"
    )


def test_positional_group_and_order_by():
    assert qc("SELECT a AS z, b FROM x GROUP BY 1, 2 ORDER BY 2") == (
        "SELECT x.a AS z, x.b AS b FROM x AS x GROUP BY x.a, x.b ORDER BY b"
    )
    # Literal projections stay positional
    assert qc("SELECT a, 1 AS one FROM x GROUP BY 1, 2") == (
        "SELECT x.a AS a, 1 AS one FROM x AS x GROUP BY x.a, 2"
    )


def test_correlated_subquery_columns():
    assert qc("SELECT x.a FROM x WHERE x.a IN (SELECT b FROM y WHERE c = a)") == (
        "SELECT x.a AS a FROM x AS x WHERE x.a IN (SELECT y.b AS b FROM y AS y WHERE y.c = x.a)"
    )


def test_cte_column_aliases_are_pushed_into_projections():
    assert qc("WITH t(c1, c2) AS (SELECT a, b FROM x) SELECT * FROM t") == (
        "WITH t AS (SELECT x.a AS c1, x.b AS c2 FROM x AS x) SELECT t.c1 AS c1, t.c2 AS c2 FROM t AS t"
    )


def test_using_join_coalesces_and_moves_column_first():
    assert qc("SELECT * FROM x JOIN y USING (b)") == (
        "SELECT COALESCE(x.b, y.b) AS b, x.a AS a, y.c AS c FROM x AS x JOIN y AS y ON x.b = y.b"
    )


def test_qualify_outputs_on_expression():
    expression = sqlglot.parse_one("SELECT x.a, x.b + 1 FROM x")
    qualify_outputs(expression, dialect=sqlglot.Dialect.get_or_raise(None))
    assert expression.sql() == "SELECT x.a AS a, x.b + 1 AS _col_1 FROM x"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM x JOIN y USING (b)",
        "SELECT * FROM x NATURAL JOIN y",
        "SELECT * FROM x LEFT JOIN y USING (b) JOIN z USING (c)",
        "SELECT * FROM x JOIN y ON x.b = y.b JOIN z USING (c)",
        "SELECT b, COUNT(*) AS n FROM x FULL JOIN y USING (b) GROUP BY 1 ORDER BY 1",
        "SELECT a + 1 AS a2, SUM(b) AS s FROM x GROUP BY a2 HAVING SUM(b) > 1",
        "SELECT * EXCLUDE (b) FROM x JOIN y USING (b)",
    ],
)
def test_qualify_preserves_duckdb_results(con, sql):
    assert_same_result(con, sql)


# ---------------------------------------------------------------------------
# Bugs: these describe the correct behaviour
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("dialect", ["postgres", None])
def test_using_column_moves_first_after_plain_join_on(dialect):
    # `JOIN ... ON` is an inner join exactly like `INNER JOIN ... ON`; it isn't a comma join,
    # so in USING_LIST dialects (e.g. Postgres) the USING column must still come first.
    expected = (
        "SELECT COALESCE(y.c, z.c) AS c, x.a AS a, x.b AS b, y.b AS b, z.d AS d "
        "FROM x AS x {join} y AS y ON x.b = y.b JOIN z AS z ON y.c = z.c"
    )
    assert qc("SELECT * FROM x INNER JOIN y ON x.b = y.b JOIN z USING (c)", dialect) == (
        expected.format(join="INNER JOIN")
    )
    assert qc("SELECT * FROM x JOIN y ON x.b = y.b JOIN z USING (c)", dialect) == (
        expected.format(join="JOIN")
    )


@pytest.mark.parametrize("dialect", ["postgres", "mysql"])
def test_natural_join_columns_come_first(dialect):
    # NATURAL JOIN is USING over the common columns, so `SELECT *` lists b first
    # in dialects that move USING columns, exactly like the equivalent USING join.
    natural = qc("SELECT * FROM x NATURAL JOIN y", dialect)
    using = qc("SELECT * FROM x JOIN y USING (b)", dialect)
    assert natural == using
