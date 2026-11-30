import duckdb
import pytest

from sqlglot import parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.qualify_columns import qualify_columns, qualify_outputs
from sqlglot.dialects.dialect import Dialect

SCHEMA = {
    "t": {"a": "INT", "b": "INT"},
    "u": {"a": "INT", "c": "INT"},
    "v": {"c": "INT", "d": "INT"},
}


def q(sql, dialect="duckdb", schema=SCHEMA, **kwargs):
    kwargs.setdefault("identify", False)
    return qualify(parse_one(sql, dialect=dialect), schema=schema, dialect=dialect, **kwargs).sql(
        dialect
    )


@pytest.fixture(scope="module")
def con():
    con = duckdb.connect()
    con.execute("CREATE TABLE t AS SELECT * FROM (VALUES (1, 10), (2, 20), (2, -5), (3, -30)) v(a, b)")
    con.execute("CREATE TABLE u AS SELECT * FROM (VALUES (1, 100), (2, 200), (4, 400)) v(a, c)")
    con.execute("CREATE TABLE v AS SELECT * FROM (VALUES (100, 7), (200, 8)) x(c, d)")
    return con


def rows(con, sql):
    return sorted(con.execute(sql).fetchall(), key=repr)


def assert_same_result(con, sql, dialect="duckdb"):
    qualified = q(sql, dialect=dialect)
    assert rows(con, sql) == rows(con, qualified), qualified
    return qualified


# ---------------------------------------------------------------------------
# Bug: GROUPED_SOURCE precedence (DuckDB/MySQL/Spark HAVING) is never applied
# ---------------------------------------------------------------------------


def test_having_grouped_source_prefers_grouped_column_over_alias(con):
    sql = "SELECT t.a AS b FROM t GROUP BY t.a, t.b HAVING b > 15"
    qualified = assert_same_result(con, sql)
    assert "HAVING t.b > 15" in qualified


def test_having_grouped_source_prefers_input_column_inside_aggregate(con):
    sql = "SELECT a AS b FROM t GROUP BY a HAVING MAX(b) > 0"
    qualified = assert_same_result(con, sql)
    assert "HAVING MAX(t.b) > 0" in qualified


def test_having_grouped_source_alias_of_expression(con):
    sql = "SELECT a + 100 AS b FROM t GROUP BY b, a HAVING b > 15"
    assert_same_result(con, sql)


def test_having_alias_expanded_when_not_shadowed(con):
    sql = "SELECT a AS a1 FROM t GROUP BY a1 HAVING a1 > 1"
    qualified = assert_same_result(con, sql)
    assert "HAVING t.a > 1" in qualified


# ---------------------------------------------------------------------------
# Bug: a plain `JOIN ... ON` is treated like a comma join, so USING columns
# are no longer moved first in star expansion
# ---------------------------------------------------------------------------


def test_using_columns_first_after_plain_join_on():
    # plain JOIN and INNER JOIN are the same thing, star expansion must agree
    plain = q("SELECT * FROM t JOIN u ON t.a = u.a JOIN v USING (c)", dialect="postgres")
    inner = q("SELECT * FROM t INNER JOIN u ON t.a = u.a JOIN v USING (c)", dialect="postgres")
    assert plain == (
        "SELECT COALESCE(u.c, v.c) AS c, t.a AS a, t.b AS b, u.a AS a, v.d AS d FROM t AS t "
        "JOIN u AS u ON t.a = u.a JOIN v AS v ON u.c = v.c"
    )
    assert plain.replace("JOIN u", "INNER JOIN u") == inner


def test_using_columns_stay_in_place_after_comma_join():
    sql = q("SELECT * FROM t, u JOIN v USING (c)", dialect="postgres")
    assert sql.startswith("SELECT t.a AS a, t.b AS b, u.a AS a, COALESCE(u.c, v.c) AS c")


def test_using_join_star_expansion_and_coalesce(con):
    qualified = assert_same_result(con, "SELECT * FROM t JOIN u USING (a)")
    assert qualified.startswith("SELECT COALESCE(t.a, u.a) AS a, t.b AS b, u.c AS c")
    assert "ON t.a = u.a" in qualified


def test_natural_join(con):
    qualified = assert_same_result(con, "SELECT * FROM t NATURAL JOIN u")
    assert "NATURAL" not in qualified


def test_using_multiple_joins(con):
    assert_same_result(con, "SELECT * FROM t JOIN u USING (a) JOIN u AS u2 USING (a, c)")


def test_using_left_join_order_by(con):
    qualified = assert_same_result(con, "SELECT * FROM t LEFT JOIN u USING (a) ORDER BY a")
    assert "ORDER BY COALESCE(t.a, u.a)" in qualified


def test_mysql_using_left_table_order():
    assert q("SELECT * FROM t JOIN u USING (a) JOIN v USING (c)", dialect="mysql").startswith(
        "SELECT COALESCE(u.c, v.c) AS c, COALESCE(t.a, u.a) AS a, t.b AS b, v.d AS d"
    )


def test_semi_anti_using(con):
    assert_same_result(con, "SELECT * FROM t SEMI JOIN u USING (a)")
    assert_same_result(con, "SELECT * FROM t ANTI JOIN u USING (a)")


def test_cannot_automatically_join():
    with pytest.raises(OptimizeError, match="Cannot automatically join"):
        q("SELECT * FROM t JOIN v USING (a)")


def test_postgres_order_by_using_key_ambiguous():
    with pytest.raises(OptimizeError, match="Ambiguous column: a"):
        q(
            "SELECT t.b AS a FROM t JOIN u USING (a) CROSS JOIN u AS u2 ORDER BY a + 0",
            dialect="postgres",
        )


# ---------------------------------------------------------------------------
# Bug: unqualified columns over a chain of (UN)PIVOTs are qualified with the
# first operator's alias instead of the last (which names the result)
# ---------------------------------------------------------------------------


def test_chained_unpivot_unqualified_columns_use_last_alias(con):
    sql = (
        "WITH t AS (SELECT 1 AS id, 100 AS jan, 200 AS feb, 7 AS north, 8 AS south) "
        "SELECT id, month FROM t UNPIVOT(revenue FOR month IN (jan, feb)) "
        "UNPIVOT(headcount FOR region IN (north, south)) AS w"
    )
    qualified = q(sql)
    assert qualified.startswith("WITH t AS (") and "SELECT w.id AS id, w.month AS month FROM" in qualified
    assert rows(con, sql) == rows(con, qualified)


def test_chained_pivot_unpivot_snowflake_unqualified_columns():
    schema = {"t": {"a": "INT", "b": "INT", "c": "INT"}}
    sql = q(
        "SELECT c, k FROM t PIVOT(SUM(b) FOR a IN (1 AS x, 2 AS y)) UNPIVOT(v FOR k IN (x, y)) AS p",
        dialect="snowflake",
        schema=schema,
    )
    assert sql.startswith("SELECT P.C AS C, P.K AS K FROM")


def test_single_pivot_unqualified_column(con):
    sql = "SELECT c FROM (SELECT * FROM t JOIN u USING (a)) AS s PIVOT(SUM(b) FOR a IN (1, 2)) AS p"
    qualified = q(sql)
    assert "SELECT p.c AS c FROM" in qualified
    assert rows(con, sql) == rows(con, qualified)


def test_pivot_star_expansion(con):
    sql = "SELECT * FROM t PIVOT(SUM(b) FOR a IN (1, 2)) AS p"
    qualified = q(sql)
    assert qualified.startswith('SELECT p."1" AS "1", p."2" AS "2" FROM')
    assert rows(con, sql) == rows(con, qualified)


# ---------------------------------------------------------------------------
# Bug: unknown columns inside a single PIVOT are qualified with the pivot's
# own output alias (only columns produced by an earlier operator should be)
# ---------------------------------------------------------------------------


def test_pivot_unknown_column_not_qualified_with_pivot_alias():
    schema = {"t": {"a": "INT", "b": "INT", "c": "INT"}}
    sql = q(
        "SELECT * FROM t PIVOT(SUM(zz) FOR a IN (1, 2)) AS p",
        dialect="snowflake",
        schema=schema,
        validate_qualify_columns=False,
    )
    assert "SUM(ZZ)" in sql
    assert "P.ZZ" not in sql


def test_pivot_known_columns_qualified_with_source():
    schema = {"t": {"a": "INT", "b": "INT", "c": "INT"}}
    sql = q(
        "SELECT * FROM t PIVOT(SUM(b) FOR a IN (1, 2)) AS p", dialect="snowflake", schema=schema
    )
    assert "PIVOT(SUM(T.B) FOR T.A IN (1, 2)) AS P" in sql


# ---------------------------------------------------------------------------
# Bug: ORDER BY 0 / GROUP BY 0 wraps around to the last projection
# ---------------------------------------------------------------------------


def test_order_by_zero_is_out_of_range():
    with pytest.raises(OptimizeError, match="Unknown output column"):
        q("SELECT a, b FROM t ORDER BY 0")


def test_group_by_zero_is_out_of_range():
    with pytest.raises(OptimizeError, match="Unknown output column"):
        q("SELECT a, b FROM t GROUP BY 0")


def test_order_by_out_of_range():
    with pytest.raises(OptimizeError, match="Unknown output column"):
        q("SELECT a, b FROM t ORDER BY 3")


# ---------------------------------------------------------------------------
# General behaviour
# ---------------------------------------------------------------------------


def test_docstring_example():
    expression = parse_one("SELECT col FROM tbl")
    assert qualify_columns(expression, {"tbl": {"col": "INT"}}).sql() == (
        "SELECT tbl.col AS col FROM tbl"
    )


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a AS x, SUM(b) AS s FROM t GROUP BY x ORDER BY x",
        "SELECT a, b AS a2 FROM t WHERE a2 > 0",
        "SELECT a, 1 AS x, COUNT(*) AS n FROM t GROUP BY a, x",
        "SELECT a, b, a + b AS s FROM t ORDER BY 3",
        "SELECT a, COUNT(*) FROM t GROUP BY 1 HAVING COUNT(*) > 1 ORDER BY 2",
        "SELECT DISTINCT ON (a) a, b FROM t ORDER BY a, b",
        "SELECT b AS a FROM t ORDER BY a + 0",
        "SELECT a AS b FROM t ORDER BY b",
        "SELECT * EXCLUDE (b) FROM t",
        "SELECT * REPLACE (a + 1 AS a) FROM t",
        "SELECT x FROM t, UNNEST([1, 2]) AS u(x)",
        "WITH c(x, y) AS (SELECT a, b FROM t) SELECT x, y FROM c",
        "SELECT z.* FROM (SELECT a, b FROM t) AS z(p, q)",
        "SELECT * FROM t WHERE a IN (SELECT a FROM u WHERE c > b)",
        "SELECT * FROM t, LATERAL (SELECT c FROM u WHERE u.a = t.a)",
        "WITH RECURSIVE r(n) AS (SELECT 1 AS n UNION ALL SELECT n + 1 AS n FROM r WHERE n < 3) SELECT n FROM r",
        "SELECT t.b AS a FROM t JOIN u USING (a) ORDER BY a + 0",
        "SELECT DISTINCT ON (a + 0) t.b AS a FROM t JOIN u USING (a)",
    ],
)
def test_semantics_preserved(con, sql):
    assert_same_result(con, sql)


def test_where_alias_expansion():
    assert q("SELECT a + 1 AS x FROM t WHERE x > 1") == (
        "SELECT t.a + 1 AS x FROM t AS t WHERE (t.a + 1) > 1"
    )


def test_group_by_literal_alias_becomes_position():
    assert q("SELECT 1 AS x FROM t GROUP BY x", dialect="snowflake").endswith("GROUP BY 1")


def test_order_by_positional_reference():
    assert q("SELECT a, a + b AS s FROM t ORDER BY 2").endswith("ORDER BY s")


def test_ambiguous_column_raises():
    with pytest.raises(OptimizeError):
        q("SELECT a FROM t, u")


def test_unknown_qualified_column_raises():
    with pytest.raises(OptimizeError, match="Unknown column: zz"):
        q("SELECT t.zz FROM t")


def test_snowflake_star_ilike_exclude_rename():
    schema = {"t": {"a": "INT", "b": "INT", "ab": "INT", "a_b": "INT"}}
    assert q("SELECT * ILIKE 'a%' FROM t", dialect="snowflake", schema=schema) == (
        "SELECT T.A AS A, T.AB AS AB, T.A_B AS A_B FROM T AS T"
    )
    assert q("SELECT * ILIKE 'a_b' FROM t", dialect="snowflake", schema=schema) == (
        "SELECT T.A_B AS A_B FROM T AS T"
    )
    assert q(
        "SELECT * EXCLUDE (a) RENAME (b AS bb) FROM t", dialect="snowflake", schema=schema
    ) == ("SELECT T.B AS BB, T.AB AS AB, T.A_B AS A_B FROM T AS T")


def test_snowflake_positional_column():
    assert q("SELECT t.$2 FROM t", dialect="snowflake") == "SELECT T.B AS B FROM T AS T"
    with pytest.raises(OptimizeError, match="out of range"):
        q("SELECT t.$9 FROM t", dialect="snowflake")


def test_bigquery_struct_star_and_field_access():
    schema = {"s": {"col": "STRUCT<x INT64, y INT64>", "id": "INT64"}}
    assert q("SELECT col.* FROM s", dialect="bigquery", schema=schema) == (
        "SELECT s.col.x AS x, s.col.y AS y FROM s AS s"
    )
    assert q("SELECT col.x FROM s", dialect="bigquery", schema=schema) == (
        "SELECT s.col.x AS x FROM s AS s"
    )


def test_qualify_outputs():
    expression = parse_one("SELECT a, b + 1, (SELECT 1), x.y FROM t")
    qualify_outputs(expression, Dialect.get_or_raise(None))
    assert expression.sql() == "SELECT a AS a, b + 1 AS _col_1, (SELECT 1) AS _col_2, x.y AS y FROM t"
