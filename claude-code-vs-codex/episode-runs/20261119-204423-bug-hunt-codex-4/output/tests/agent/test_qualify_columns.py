import duckdb
import pytest

from sqlglot import exp
from sqlglot.errors import OptimizeError


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a + 10 AS a, COUNT(*) AS n FROM t GROUP BY t.a HAVING a = 1",
        "SELECT a AS b, ROW_NUMBER() OVER (ORDER BY a, b) AS rn FROM t QUALIFY b > 10",
    ],
    ids=["having-grouped-source-shadows-alias", "qualify-source-shadows-alias"],
)
def test_clause_specific_alias_precedence(sql, qualified, assert_equivalent):
    """An output alias must not capture a name that the clause binds to an input column."""
    assert_equivalent(sql, qualified(sql))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * EXCLUDE (a), * FROM t",
        "SELECT * REPLACE (a + 1 AS a), * FROM t",
        "SELECT * RENAME (a AS renamed), * FROM t",
    ],
    ids=["exclude", "replace", "rename"],
)
def test_star_modifiers_are_local_to_each_star(sql, qualified, assert_equivalent):
    assert_equivalent(sql, qualified(sql))


@pytest.mark.parametrize("projection", ["t.*", "u.*", "t.*, u.*"])
def test_qualified_star_keeps_own_using_column(projection, qualified, assert_equivalent):
    """A table star includes that table's key, including its NULL padding."""
    sql = f"SELECT {projection} FROM t FULL JOIN u USING (a)"
    assert_equivalent(sql, qualified(sql))


def test_repeated_unqualified_stars_each_include_using_key(qualified, assert_equivalent):
    sql = "SELECT *, * FROM t FULL JOIN u USING (a)"
    assert_equivalent(sql, qualified(sql))


@pytest.mark.parametrize("kind", ["SEMI", "ANTI"])
def test_using_key_on_semi_or_anti_join_resolves_to_left_source(
    kind, qualified, assert_equivalent
):
    sql = f"SELECT a FROM t {kind} JOIN u USING (a)"
    assert_equivalent(sql, qualified(sql))


@pytest.mark.parametrize(
    "modifier", ["REPLACE (99 AS a)", "RENAME (a AS renamed)"]
)
def test_star_modifiers_apply_to_using_key(modifier, qualified, assert_equivalent):
    sql = f"SELECT * {modifier} FROM t FULL JOIN u USING (a)"
    assert_equivalent(sql, qualified(sql))


@pytest.mark.parametrize("clause", ["ORDER BY 0", "GROUP BY 0"])
def test_zero_is_not_a_valid_projection_ordinal(clause, db, qualified):
    sql = f"SELECT a FROM t {clause}"
    with pytest.raises(duckdb.BinderException):
        db.execute(sql)
    with pytest.raises(OptimizeError):
        qualified(sql)


def test_bigquery_pivot_output_is_a_qualified_column(qualified):
    sql = "SELECT k FROM t PIVOT(SUM(b) FOR a IN (1 AS k)) AS p"
    expression = qualified(sql, dialect="bigquery")
    output = expression.selects[0].unalias()
    assert isinstance(output, exp.Column), expression.sql("bigquery")
    assert output.table == "p"
    assert output.name == "k"


@pytest.mark.parametrize(
    "join, names",
    [
        ("NATURAL JOIN u", ["a", "b", "c"]),
        ("JOIN (SELECT 9 AS d) r ON TRUE JOIN u USING (a)", ["a", "b", "d", "c"]),
        ("NATURAL LEFT JOIN u", ["a", "b", "c"]),
        ("JOIN u USING (a)", ["a", "b", "c"]),
    ],
    ids=["natural-inner", "on-before-using", "natural-left", "explicit-using"],
)
def test_postgres_join_keys_precede_non_key_star_outputs(join, names, qualified):
    """Postgres puts the shared USING/NATURAL keys before either side's other columns."""
    sql = f"SELECT * FROM (SELECT b, a FROM t) x {join}"
    expression = qualified(sql, dialect="postgres")
    assert expression.named_selects == names, expression.sql("postgres")


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a + 10 AS a, COUNT(*) AS n FROM t GROUP BY 1 HAVING a = 11",
        "SELECT a + b AS total FROM t ORDER BY total DESC",
        "SELECT a + 1 AS x, x * 2 AS y FROM t",
        "SELECT * FROM t FULL JOIN u USING (a)",
        "SELECT a FROM t WHERE EXISTS (SELECT 1 FROM u WHERE u.a = t.a)",
        "SELECT q.renamed FROM (SELECT a, b FROM t) AS q(renamed, other)",
        "SELECT DISTINCT ON (a) a, b FROM t ORDER BY a, b DESC",
        "SELECT a AS same, b AS same FROM t ORDER BY 2",
    ],
    ids=[
        "having-alias-of-grouping-expression",
        "order-alias",
        "lateral-projection-alias",
        "full-join-using",
        "correlated-subquery",
        "positional-derived-aliases",
        "distinct-on",
        "ordinal-with-duplicate-aliases",
    ],
)
def test_qualification_preserves_supported_queries(sql, qualified, assert_equivalent):
    assert_equivalent(sql, qualified(sql), ordered="ORDER BY" in sql)


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a FROM t JOIN u ON t.a = u.a",
        "SELECT t.missing FROM t",
        "SELECT a FROM t ORDER BY 2",
    ],
)
def test_invalid_column_references_are_rejected(sql, qualified):
    with pytest.raises(OptimizeError):
        qualified(sql)
