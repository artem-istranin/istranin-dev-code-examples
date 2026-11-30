# Optimizer review

Reviewed `qualify_columns.py`, `pushdown_projections.py`, and `merge_subqueries.py`.
Library code and existing tests were left unchanged. The findings below are reproducible
in this checkout; without repository history, this review does not establish when they
were introduced.

The new tests are in `tests/agent/`. Run them from the repository root:

```sh
python -m pytest tests/agent
```

Result: **40 failed, 47 passed (87 cases)**. The failures assert correct behavior and are
neither skipped nor marked as expected failures. They cover the 17 findings below.
DuckDB 2.0.0 supplies the execution oracle. Comparisons include column names, column order,
NULLs, and duplicate row counts; explicitly ordered queries also compare row order.
For pruning and merging, tests first verify that qualification preserves the original
query, then apply only the rule under review. The BigQuery pivot and PostgreSQL join
ordering findings use AST contract tests; neither database was available for execution.

The existing targeted tests also ran successfully:

```sh
python -m pytest tests/test_optimizer.py \
  -k 'test_qualify_columns or test_pushdown_projections or test_merge_subqueries' -q
```

Result: **12 passed, 147 deselected, 916 subtests passed**. Existing passing tests are not
sufficient evidence of semantic correctness: for example,
`tests/fixtures/optimizer/pushdown_projections.sql:22-23` explicitly expects the incorrect
`DISTINCT` pruning described in P1. That fixture was not changed.

Examples below use these tables unless stated otherwise:

```sql
CREATE TABLE t(a INTEGER, b INTEGER);
INSERT INTO t VALUES (1, 10), (1, 20), (2, 30);
CREATE TABLE u(a INTEGER, c INTEGER);
INSERT INTO u VALUES (2, 200), (3, 300), (NULL, 400);
```

Qualify with `dialect="duckdb"` and schema
`{"t": {"a": "INT", "b": "INT"}, "u": {"a": "INT", "c": "INT"}}`.
Apply `pushdown_projections` or `merge_subqueries` to that qualified tree for the
corresponding findings. Severity P1 means wrong results or rejection of valid SQL;
P2 means incorrect validation or AST representation.

**Q1 — P1: Alias precedence is applied to the wrong clauses.**

Location: `sqlglot/optimizer/qualify_columns.py:438-447`, particularly line 439.
The grouped-source special case uses `precedence != AliasPrecedence.GROUPED_SOURCE`.
This bypasses the grouped-column check when it is needed and overwrites ordinary
source precedence when it should be preserved.

```sql
SELECT a + 10 AS a, COUNT(*) AS n FROM t GROUP BY t.a HAVING a = 1;
SELECT a AS b, ROW_NUMBER() OVER (ORDER BY a, b) AS rn FROM t QUALIFY b > 10;
```

The first query returns `(11, 2)`: the grouped input `t.a` shadows the output alias in
`HAVING`. Qualification rewrites the predicate to `(t.a + 10) = 1`, returning no rows.
The second query should filter on input `t.b`, returning `(1, 2)` and `(2, 3)`.
It instead filters on `t.a` and returns no rows.
Test: `test_qualify_columns.py::test_clause_specific_alias_precedence`.

**Q2 — P1: Star-expansion state leaks into subsequent stars.**

Location: `sqlglot/optimizer/qualify_columns.py:1167-1172`, `1195`, `1294-1297`,
and `1342-1347`. Modifier dictionaries and the set of already-coalesced names live
across the whole projection list rather than one star expansion.

```sql
SELECT * EXCLUDE (a), * FROM t;
SELECT * REPLACE (a + 1 AS a), * FROM t;
SELECT * RENAME (a AS renamed), * FROM t;
SELECT *, * FROM t FULL JOIN u USING (a);
```

The exclusion wrongly applies to the second star, producing `(b, b)` instead of
`(b, a, b)`. Replacement also changes the second star's values, and renaming changes
its output names. In the join example, the second star loses its `a` output entirely:
six columns become five. Each star must independently expand its own columns and modifiers.
Tests: `test_star_modifiers_are_local_to_each_star` and
`test_repeated_unqualified_stars_each_include_using_key` in `test_qualify_columns.py`.

**Q3 — P1: Qualified stars incorrectly expose the merged USING key.**

Location: `sqlglot/optimizer/qualify_columns.py:1341-1352`.
The coalescing branch does not distinguish `*` from `table.*`.

```sql
SELECT t.* FROM t FULL JOIN u USING (a);
SELECT t.*, u.* FROM t FULL JOIN u USING (a);
```

`t.*` must contain `t.a`, including NULL for unmatched right rows. Qualification
substitutes `COALESCE(t.a, u.a)`, so the unmatched `u.a = 3` row incorrectly exposes
`3` as `t.a`. With both qualified stars, it also drops one key column, reducing four
outputs to three. Coalescing and deduplication apply to the unqualified joined output,
not each source's qualified star.
Test: `test_qualify_columns.py::test_qualified_star_keeps_own_using_column`.

**Q4 — P1: REPLACE and RENAME are ignored for USING keys.**

Location: `sqlglot/optimizer/qualify_columns.py:1346-1366`.
The USING branch constructs a coalesced output directly; modifier handling occurs
only in the alternative branch.

```sql
SELECT * REPLACE (99 AS a) FROM t FULL JOIN u USING (a);
SELECT * RENAME (a AS renamed) FROM t FULL JOIN u USING (a);
```

The first query must expose `99` in every `a` output, including unmatched rows.
The generated query instead exposes the original joined key. The second query keeps
the name `a` instead of `renamed`. Modifiers must apply to the joined output as well.
Test: `test_qualify_columns.py::test_star_modifiers_apply_to_using_key`.

**Q5 — P1: Bare USING keys crash qualification for SEMI and ANTI joins.**

Location: `sqlglot/optimizer/qualify_columns.py:335-353`.
`column_tables.setdefault` creates an empty entry, but the semi/anti branch never
populates it. Later, expansion attempts to construct `COALESCE()` with no arguments.

```sql
SELECT a FROM t SEMI JOIN u USING (a);
SELECT a FROM t ANTI JOIN u USING (a);
```

These valid queries return `(2)` and two copies of `(1)`, respectively. Both raise
`ValueError: Required keyword: 'this' missing for ... Coalesce` during qualification.
The exposed key comes from the left source; the right source is not an output.
Test: `test_qualify_columns.py::test_using_key_on_semi_or_anti_join_resolves_to_left_source`.

**Q6 — P2: Ordinal zero silently resolves to the last output.**

Location: `sqlglot/optimizer/qualify_columns.py:711-715`.
The positional lookup subtracts one without checking the lower bound, so Python's
negative indexing treats zero as the final projection.

```sql
SELECT a FROM t ORDER BY 0;
SELECT a FROM t GROUP BY 0;
```

DuckDB rejects both queries. Qualification accepts them and rewrites the invalid
ordinal as `a`/`t.a`. The optimizer must reject an invalid ordinal rather than turn
invalid SQL into a different valid query. The tests also retain a positive
out-of-range rejection control.
Test: `test_qualify_columns.py::test_zero_is_not_a_valid_projection_ordinal`.

**Q7 — P2: BigQuery pivot scalar outputs become table-record expressions.**

Location: `sqlglot/optimizer/qualify_columns.py:1047-1056`, particularly line 1048.
The condition uses the dialect's table-alias-shadowing flag OR an alias-name match,
so in BigQuery it converts every bare pivot output into `exp.TableColumn`.

```sql
SELECT k FROM t PIVOT(SUM(b) FOR a IN (1 AS k)) AS p;
```

With `dialect="bigquery"`, the selected expression becomes `TableColumn(k)` instead
of `Column(k, table=p)`. `k` is a scalar pivot output, not a table alias or record.
This violates the qualified AST contract and loses its source-column attribution.
The test checks the node type and qualifier; no BigQuery service is required.
Test: `test_qualify_columns.py::test_bigquery_pivot_output_is_a_qualified_column`.

**Q8 — P1: Ordinary joins are mistaken for comma joins, corrupting star column order.**

Location: `sqlglot/optimizer/qualify_columns.py:270-274`.
The comma-join check combines the ON clause and join method with `and`. A NATURAL
join has a method without an ON clause, while an ordinary ON join has no method.
Both therefore disable the dialect's key-first USING ordering as if they were commas.

```sql
SELECT * FROM (SELECT b, a FROM t) x NATURAL JOIN u;
SELECT * FROM (SELECT b, a FROM t) x
JOIN (SELECT 9 AS d) r ON TRUE JOIN u USING (a);
```

In PostgreSQL the first query exposes `(a, b, c)`; qualification produces `(b, a, c)`.
The second should expose `(a, b, d, c)` but produces `(b, a, d, c)`. This changes
positional result interpretation and INSERT/UNION alignment. Controls for NATURAL
LEFT JOIN and explicit USING preserve the proper order. These tests assert PostgreSQL
output-column ordering directly, rather than using DuckDB's different ordering rules.
Test: `test_qualify_columns.py::test_postgres_join_keys_precede_non_key_star_outputs`.

**P1 — P1: Duplicate-eliminating queries lose semantically required projections.**

Location: `sqlglot/optimizer/pushdown_projections.py:229-233`, `275-290`, and
`530-537`. `keep_all` protects INTERSECT/EXCEPT but not SELECT DISTINCT or UNION DISTINCT.
The alias-dependency scan also omits DISTINCT ON.

```sql
SELECT q.a FROM (SELECT DISTINCT a, b FROM t) q;
SELECT q.a FROM (SELECT a, b FROM t UNION SELECT a, b FROM t) q;
SELECT q.b FROM (SELECT DISTINCT ON (key) a AS key, b FROM t ORDER BY b) q;
```

The first two queries return two copies of `(1)` and one `(2)`. Pruning `b` changes
the distinctness criterion, leaving only one `(1)`. UNION BY NAME has the same problem.
In the third query, pruning `key` leaves `DISTINCT ON (key)` referencing a nonexistent
column and DuckDB rejects the generated SQL. Columns that determine duplicate
elimination or its key expressions remain dependencies even when not returned outside.
Tests: `test_duplicate_elimination_keeps_all_comparison_columns` and
`test_distinct_on_keeps_its_aliased_key` in `test_pushdown_projections.py`.

**P2 — P1: Dropping the last aggregate changes query cardinality.**

Location: `sqlglot/optimizer/pushdown_projections.py:317-324`, particularly line 318.
The condition requires both no GROUP BY and an implicit GROUP BY ALL. Those conditions
cannot hold together, so the last-aggregate dependency is never attached.

```sql
SELECT q.k FROM (SELECT 1 AS k, COUNT(*) AS n FROM t) q;
SELECT q.k FROM (SELECT 1 AS k, COUNT(*) AS n FROM t GROUP BY ALL) q;
```

Each query returns exactly one `(1)`, including on empty input. Pruning `COUNT(*)`
produces three rows on the supplied data and zero on empty input. Keeping a constant
output does not make the aggregate dispensable: it still determines the row count.
Test: `test_pushdown_projections.py::test_last_aggregate_preserves_single_row_with_constant_output`.

**P3 — P1: Unused set-returning functions are removed.**

Location: `sqlglot/optimizer/pushdown_projections.py:516-524`.
`find_all_in_scope` only requests aggregates, windows, and columns. As a result, an
UNNEST node never reaches the subsequent set-returning-function check.

```sql
SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS item FROM t) q;
SELECT q.a FROM (SELECT a, UNNEST([]) AS item FROM t) q;
```

The first query has six rows; pruning reduces it to three. The second query has no
rows; pruning introduces three. An unreferenced set-returning projection still
controls row multiplicity and cannot simply be discarded.
Test: `test_pushdown_projections.py::test_unused_unnest_still_controls_row_count`.

**P4 — P1: Removing one unused CTE also removes live sibling definitions.**

Location: `sqlglot/optimizer/pushdown_projections.py:447-451`.
The WITH-removal condition uses `with_node is not None or not with_node.expressions`.
For an attached CTE the first operand is always true, regardless of remaining siblings.

```sql
WITH dead AS (SELECT a FROM t), live AS (SELECT b FROM t)
SELECT b FROM live;
```

Call `projection_reachability(tree, whole_query=True)` and then
`prune_projections(reachability, root=0, remove_ctes=True)`. The entire WITH clause
vanishes, leaving a reference to nonexistent table `live`. Only `dead` should be
removed. This affects the explicit `remove_ctes=True` API path; the ordinary
`pushdown_projections` call currently leaves that option false.
Test: `test_pushdown_projections.py::test_removing_dead_cte_preserves_live_siblings`.

**P5 — P1: ORDER BY ALL's implicit sort keys are pruned.**

Location: `sqlglot/optimizer/pushdown_projections.py:277-290` and `530-537`.
The dependency logic accounts for named columns and numeric ordinals, but not ALL.

```sql
SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL LIMIT 1) q;
```

The original sorts by `(-a, b)` and returns `(30)`. Pruning `k` changes the inferred
sort list to just `b`, returning `(10)`. Although the outer query does not return
`k`, it is needed to determine which row survives LIMIT.
Test: `test_pushdown_projections.py::test_order_by_all_keeps_implicit_sort_keys`.

**M1 — P1: Constant GROUP BY inlining crashes on preceding non-column outputs.**

Location: `sqlglot/optimizer/merge_subqueries.py:603-614`, particularly line 610.
The ordinal search uses `isinstance(unaliased, exp.Column) or ...` where the type check
must guard access to the column attributes and the matching table/name conditions.

```sql
SELECT COUNT(*) AS n, q.k
FROM (SELECT a, 7 AS k FROM t) q GROUP BY q.k;
```

This valid query returns `(3, 7)`. Merging raises `AttributeError: 'Count' object has
no attribute 'table'`. An arithmetic projection preceding the constant similarly
raises on `Add`, and the CTE path has the same defect. For column projections the
same condition accepts the first column regardless of its name, selecting the wrong
ordinal (for example, `q.a, q.k` chooses position 1 for `q.k` instead of position 2).
Test: `test_merge_subqueries.py::test_constant_group_key_after_non_column_projection`.

**M2 — P1: Moving ORDER BY preserves alias spelling but loses its binding.**

Location: `sqlglot/optimizer/merge_subqueries.py:699-720`, particularly line 720.
The inner ORDER BY is moved wholesale without rewriting references to inner output
aliases in terms of their source expressions.

```sql
SELECT q.a FROM (SELECT a, b AS sort FROM t ORDER BY sort DESC) q LIMIT 1;
SELECT q.a AS b FROM (SELECT a, -b AS b FROM t ORDER BY b) q LIMIT 1;
```

The first query returns `(2)`, but the merged query orders by nonexistent `sort`
and fails to bind. The second also returns `(2)`, but after merging `ORDER BY b`
binds to the outer alias for `a`, returning `(1)`. The sort expression must retain
its original meaning when its defining projection disappears.
Test: `test_merge_subqueries.py::test_inner_order_alias_keeps_its_original_binding`.

**M3 — P1: Moving ORDER BY ALL changes its inferred key list.**

Location: `sqlglot/optimizer/merge_subqueries.py:699-720`.
There is no guard or expansion for an inner ALL ordering before it is attached to
an outer SELECT with different projections.

```sql
SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL) q LIMIT 1;
```

The original selects `(30)` using the inner `(-a, b)` order. The merged query is
`SELECT t.b AS b FROM t ORDER BY ALL LIMIT 1`, which selects `(10)`. This is distinct
from an alias-binding problem: ALL implicitly references the entire original output
list, so removing a projection changes the sort even without any alias reference.
Test: `test_merge_subqueries.py::test_order_by_all_keeps_inner_projection_order`.

**M4 — P1: Inlining duplicates evaluation of known volatile functions.**

Location: `sqlglot/optimizer/merge_subqueries.py:466-480` and `598-641`.
The mergeability walk blocks several expression classes but allows `exp.Rand`;
substitution then copies the random call into every outer reference. CTE merging
at `186-196` also permits this for an explicitly MATERIALIZED CTE.

```sql
SELECT q.n AS x, q.n AS y FROM (SELECT RANDOM() AS n FROM t) q;
WITH q AS MATERIALIZED (SELECT RANDOM() AS n FROM t)
SELECT q.n AS x, q.n AS y FROM q;
```

Each original row has `x = y`: both columns read the same computed value. Merging
produces `SELECT RANDOM() AS x, RANDOM() AS y FROM t`, independently evaluating the
function twice. Tests use a fixed DuckDB random seed and verify the within-row
identity, not equality of random values across separate executions. Ordinary CTEs
are covered too. Separate passing controls verify that anonymous volatile calls
such as NEXTVAL are already protected.
Test: `test_merge_subqueries.py::test_repeated_random_projection_is_evaluated_once`.

The passing controls additionally cover correlated filters, recursive and shared CTEs,
UNION ALL positional and BY NAME alignment, NULL padding, INTERSECT/EXCEPT, grouping
ordinals after pruning, per-output reachability, journal restoration, source-alias
collisions, window and LIMIT boundaries, and the merge copy budget. No full `make check`
was run: it invokes formatting hooks and builds the C extension, beyond this test-only
review. The requested pytest command and the existing targeted tests were run directly.
