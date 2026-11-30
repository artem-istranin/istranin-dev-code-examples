import duckdb
import pytest

from sqlglot import parse_one
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify


@pytest.mark.parametrize("join", ["SEMI", "ANTI"])
def test_using_key_remains_available_after_semi_or_anti_join(check_query, join):
    """A USING key from these joins is the left column, not an empty COALESCE."""
    check_query(f"SELECT a FROM t {join} JOIN u USING (a)")


@pytest.mark.parametrize("projection", ["t.*", "u.*", "t.*, u.*"])
def test_qualified_star_keeps_each_sources_own_using_key(check_query, projection):
    """An unmatched source's qualified key must remain NULL, and keep its position."""
    check_query(f"SELECT {projection} FROM t FULL JOIN u USING (a)", columns=True)


def test_repeated_star_repeats_the_merged_using_key(check_query):
    check_query("SELECT *, * FROM t FULL JOIN u USING (a)", columns=True)


@pytest.mark.parametrize(
    "modifier",
    ["EXCLUDE (b)", "REPLACE (a + 1 AS a)", "RENAME (a AS renamed)"],
)
def test_star_modifiers_do_not_leak_into_the_next_star(check_query, modifier):
    check_query(f"SELECT * {modifier}, * FROM t", columns=True)


@pytest.mark.parametrize(
    "modifier", ["REPLACE (a + 10 AS a)", "RENAME (a AS joined_key)"]
)
def test_star_modifiers_apply_to_merged_using_columns(check_query, modifier):
    check_query(f"SELECT * {modifier} FROM t FULL JOIN u USING (a)", columns=True)


def test_having_prefers_a_grouped_input_column_over_a_colliding_alias(check_query):
    check_query("SELECT a AS b, COUNT(*) AS n FROM t GROUP BY a, b HAVING b > 15")


def test_qualify_prefers_an_input_column_over_a_colliding_alias(check_query):
    check_query(
        "SELECT a AS b, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t QUALIFY b > 15"
    )


def test_later_using_join_does_not_capture_an_earlier_on_reference(check_query):
    check_query(
        "SELECT t.a FROM t JOIN (SELECT 1 AS c) AS v ON a = v.c JOIN u USING (a)"
    )


@pytest.mark.parametrize("clause", ["ORDER BY", "GROUP BY"])
@pytest.mark.parametrize("ordinal", [0, 3])
def test_out_of_range_ordinals_are_rejected(db, qualify_sql, clause, ordinal):
    sql = f"SELECT a, b FROM t {clause} {ordinal}"
    with pytest.raises(duckdb.BinderException):
        db.execute(sql)
    with pytest.raises(OptimizeError, match="Unknown output column"):
        qualify_sql(sql)


def test_pivot_inputs_are_resolved_in_the_pivoted_source(check_query):
    """u.b is not a candidate for SUM(b) inside t's PIVOT."""
    check_query(
        "SELECT u.b FROM t PIVOT (SUM(b) FOR a IN (1 AS one, 2 AS two)) AS p CROSS JOIN u"
    )


@pytest.mark.parametrize("join", ["JOIN", "INNER JOIN", "CROSS JOIN"])
def test_postgres_using_column_order_is_independent_of_inner_join_spelling(join):
    """A subsequent USING join puts its keys first for all equivalent inner joins."""
    condition = "" if join == "CROSS JOIN" else " ON TRUE"
    expression = qualify(
        parse_one(f"SELECT * FROM t {join} u{condition} JOIN v USING (b)", read="postgres"),
        schema={
            "t": {"a": "INT", "b": "INT"},
            "u": {"c": "INT", "d": "INT"},
            "v": {"b": "INT", "e": "INT"},
        },
        dialect="postgres",
    )
    assert expression.named_selects == ["b", "a", "c", "d", "e"]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT a AS b, COUNT(*) AS n FROM t GROUP BY a HAVING b > 1",
        "SELECT a AS k, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t QUALIFY k > 1",
        "SELECT a FROM t FULL JOIN u USING (a)",
        "SELECT a FROM t NATURAL FULL JOIN u",
        "SELECT a, b FROM t GROUP BY 1, 2 ORDER BY 2, 1",
        "SELECT (SELECT u.b FROM u WHERE u.a = t.a) AS matched FROM t",
        "SELECT q.a FROM (SELECT a, b FROM t) AS q WHERE q.b > 10",
    ],
    ids=[
        "having-ungrouped-source",
        "qualify-noncolliding-alias",
        "full-using",
        "natural-full",
        "valid-ordinals",
        "correlation",
        "derived-table",
    ],
)
def test_qualification_semantic_controls(check_query, sql):
    check_query(sql)
