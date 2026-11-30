"""Qualification must preserve binding, output shape, and join semantics."""

import pytest

from sqlglot import exp, parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.qualify_columns import qualify_columns, validate_qualify_columns


@pytest.mark.parametrize("kind", ["SEMI", "ANTI"])
def test_using_semi_and_anti_join_keep_left_key(kind, qualified, equivalent):
    sql = f"SELECT a FROM t {kind} JOIN u USING (a)"
    equivalent(sql, qualified(sql).sql("duckdb"))


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT SUM(a) AS b FROM t GROUP BY b HAVING b > 15",
        "SELECT SUM(a) AS b, b AS source_b FROM t GROUP BY 2 HAVING b > 15",
        "SELECT a AS b, ROW_NUMBER() OVER (ORDER BY a, b) AS rn FROM t QUALIFY b > 15",
    ],
    ids=["having_grouped_input", "having_positional_group", "qualify_input"],
)
def test_clause_input_precedence_over_colliding_alias(sql, qualified, equivalent):
    equivalent(sql, qualified(sql).sql("duckdb"))


@pytest.mark.parametrize("stars", ["t.*", "u.*", "t.*, u.*"])
@pytest.mark.parametrize("join", ["LEFT JOIN", "FULL JOIN", "NATURAL FULL JOIN"])
def test_qualified_star_keeps_each_tables_own_using_key(stars, join, qualified, equivalent):
    using = "" if join.startswith("NATURAL") else " USING (a)"
    sql = f"SELECT {stars} FROM t {join} u{using}"
    equivalent(sql, qualified(sql).sql("duckdb"), names=True)


def test_repeated_unqualified_star_repeats_using_key(qualified, equivalent):
    sql = "SELECT *, * FROM t FULL JOIN u USING (a)"
    equivalent(sql, qualified(sql).sql("duckdb"), names=True)


@pytest.mark.parametrize(
    "modifier",
    ["EXCLUDE (b)", "REPLACE (b + 1 AS b)", "RENAME (b AS c)"],
)
def test_star_modifiers_do_not_leak_to_later_star(modifier, qualified, equivalent):
    sql = f"SELECT * {modifier}, * FROM t"
    equivalent(sql, qualified(sql).sql("duckdb"), names=True)


@pytest.mark.parametrize("modifier", ["REPLACE (a + 1 AS a)", "RENAME (a AS key)"])
def test_star_modifiers_apply_to_merged_using_key(modifier, qualified, equivalent):
    sql = f"SELECT * {modifier} FROM t FULL JOIN u USING (a)"
    equivalent(sql, qualified(sql).sql("duckdb"), names=True)


@pytest.mark.parametrize("clause", ["ORDER BY 0", "GROUP BY 0"])
def test_zero_is_not_a_valid_output_ordinal(clause, qualified):
    with pytest.raises(OptimizeError):
        qualified(f"SELECT a, b FROM t {clause}")


def test_bigquery_pivot_output_column_is_not_a_table_record():
    sql = "SELECT year FROM sales PIVOT(SUM(amount) FOR quarter IN ('Q1')) AS p"
    expression = qualify(
        parse_one(sql, read="bigquery"),
        schema={"sales": {"year": "INT", "quarter": "VARCHAR", "amount": "INT"}},
        dialect="bigquery",
        identify=False,
    )
    column = expression.selects[0].unalias()
    assert isinstance(column, exp.Column), expression.sql("bigquery")
    assert column.table == "p"
    assert column.name == "year"


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a + 1 AS k, k * 2 AS doubled FROM t WHERE k > 2",
        "SELECT SUM(a) AS b FROM t HAVING b > 3",
        "SELECT * FROM t FULL JOIN u USING (a)",
        "SELECT a, SUM(b) AS total FROM t GROUP BY 1 ORDER BY 2 DESC",
        "SELECT t.a, (SELECT MAX(u.b) FROM u WHERE u.a = t.a) AS matched FROM t",
        "SELECT * EXCLUDE (b) FROM t",
        "SELECT * REPLACE (b + 1 AS b) FROM t",
    ],
    ids=[
        "select_alias",
        "ungrouped_having_alias",
        "full_using",
        "ordinals",
        "correlation",
        "exclude",
        "replace",
    ],
)
def test_valid_qualification_preserves_results(sql, qualified, equivalent):
    equivalent(sql, qualified(sql).sql("duckdb"))


@pytest.mark.parametrize(
    "sql",
    ["SELECT a FROM t JOIN u ON t.a = u.a", "SELECT t.missing FROM t"],
)
def test_ambiguous_or_unknown_column_is_rejected(sql, qualified):
    with pytest.raises(OptimizeError):
        qualified(sql)


def test_direct_column_qualification_api():
    expression = qualify_columns(parse_one("SELECT a FROM t"), {"t": {"a": "INT"}})
    validate_qualify_columns(expression)
    column = expression.selects[0].unalias()
    assert isinstance(column, exp.Column)
    assert (column.table, column.name) == ("t", "a")
