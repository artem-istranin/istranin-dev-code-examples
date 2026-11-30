# Optimizer review: qualify_columns, pushdown_projections, merge_subqueries

Tests live in `tests/agent/` and run with `python -m pytest tests/agent`. Each test below describes the
**correct** behaviour, so it fails until the bug is fixed. All other tests in that folder pass. Where
possible, a test runs the query before and after the rule on DuckDB (or SQLite) and checks that the
results are the same.

## sqlglot/optimizer/pushdown_projections.py

### 1. `SELECT DISTINCT` / `UNION` (distinct) projections are pruned (around line 229, `keep_all`)
The code never looks at the `distinct` arg, even though the `prune_projections` docstring says the
other projections of `SELECT DISTINCT` are kept.

```sql
SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q
-- becomes
SELECT q.a FROM (SELECT DISTINCT x.a AS a FROM x) AS q
```
`DISTINCT a, b` returns one row per distinct `(a, b)` pair. Dropping `b` collapses those rows, so the
query returns fewer rows. `UNION` (without `ALL`) has the same problem: both branches lose `b`.
The `keep_all` condition needs `query.args.get("distinct")` for both SELECT and set operations.
Note: the existing fixture `tests/fixtures/optimizer/pushdown_projections.sql` (lines 22–23) expects
the wrong output for this case.
Tests: `test_select_distinct_projections_are_not_pruned`, `test_union_distinct_projections_are_not_pruned`.

### 2. A set-operation modifier turns off `keep_all` (line 255)
```python
if query.kind or query.side or (by_name and scope.outer_columns):
    keep_all = False
```
The comment says these modes "need different column matching", so they should keep every column
(`keep_all = True`). Setting it to `False` does nothing for UNION, and it re-enables pruning for
`INTERSECT`/`EXCEPT`, which compare whole rows:
```sql
SELECT q.a FROM (SELECT x.a, x.b FROM x INNER INTERSECT DISTINCT BY NAME SELECT y.a, y.b FROM y) AS q
-- b is removed from both branches, so rows that differ only in b now match
```
Test: `test_outer_or_inner_intersect_by_name_keeps_all_columns`.

### 3. Set-returning functions are never detected (lines 516–517, `_projection_properties`)
`find_all_in_scope(selection, exp.AggFunc, exp.Window, exp.Column)` leaves out
`*exp.SET_RETURNING_FUNCTIONS`, so `has_srf` is always False and SRF projections get dropped:
```sql
SELECT q.a FROM (SELECT a, UNNEST(arr) AS u FROM x) AS q
-- becomes
SELECT q.a FROM (SELECT x.a AS a FROM x) AS q   -- one row per x row instead of one per array element
```
The same happens with Spark `EXPLODE`.
Tests: `test_set_returning_function_projection_is_not_pruned`, `test_explode_projection_is_not_pruned_spark`.

### 4. A constant can be kept while its aggregate is dropped (line 318)
```python
if first_aggregate and (not query.args.get("group") and (group_all and not has_grouping_key)):
```
`group_all` is only true when a GROUP BY exists, so `not group and group_all` can never be true and
the guard never fires. The comment describes the intended check:
`not query.args.get("group") or (group_all and not has_grouping_key)`.
```sql
SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q
-- becomes
SELECT q.c FROM (SELECT 1 AS c FROM x) AS q      -- N rows instead of 1
```
The same happens with `... GROUP BY ALL` when the only non-aggregate is a constant.
Tests: `test_constant_with_aggregate_without_group_by`, `test_constant_with_aggregate_group_by_all`.

### 5. `remove_ctes=True` removes the whole WITH clause (line 447)
```python
if with_node is not None or not with_node.expressions:
```
This should be `and`. As written, the `WITH` node is popped as soon as one unused CTE is removed, which
also drops the CTEs that are still used. It would also raise `AttributeError` when `with_node` is None.
```sql
WITH a AS (...), b AS (...) SELECT a.a AS a FROM a
-- prune_projections(..., remove_ctes=True) gives
SELECT a.a AS a FROM a           -- a is no longer defined
```
Test: `test_prune_with_remove_ctes_keeps_used_ctes`.

## sqlglot/optimizer/merge_subqueries.py

### 6. Wrong GROUP BY ordinal for an inlined numeric literal (lines 607–613, `_merge_expressions`)
```python
if (
    isinstance(unaliased, exp.Column)
    or unaliased.table == alias
    and unaliased.name == projection_name
):
```
Because of `or` (it should be `and`), the first outer projection that is any column is picked, not
the projection that references the inlined literal.
```sql
SELECT y.b AS b, q.c AS c FROM (SELECT 1 AS c FROM x) AS q CROSS JOIN y GROUP BY q.c
-- becomes
SELECT y.b AS b, 1 AS c FROM x CROSS JOIN y GROUP BY 1     -- groups by y.b; should be GROUP BY 2
```
On SQLite (which allows bare columns) this returns 3 rows instead of 1.
Tests: `test_numeric_literal_group_by_uses_ordinal_of_referencing_projection`,
`test_numeric_literal_group_by_ordinal_semantics_sqlite`.

I checked about 45 other merge cases (outer joins with non-NULL-propagating projections, windows,
WHERE moving into ON, operator precedence wrapping, ORDER BY, CTEs, source renaming, copy budget)
against DuckDB, and all gave the same results before and after merging.

## sqlglot/optimizer/qualify_columns.py

Tests: `tests/agent/test_qualify_columns.py`. Most of its tests run the original and the qualified SQL
on DuckDB and compare the results.

### 7. The HAVING rule for GROUPED_SOURCE dialects is inverted (line 439)
```python
if table and precedence != AliasPrecedence.GROUPED_SOURCE:
```
This should be `==`. DuckDB, MySQL and Spark use GROUPED_SOURCE: in HAVING, a grouped input column,
or a column inside an aggregate, takes priority over a SELECT alias. With `!=` that logic runs only for
the other dialects, where the set of grouped columns is always empty.
```sql
-- duckdb
SELECT a AS b FROM t GROUP BY a HAVING MAX(b) > 0
-- becomes  ... HAVING MAX("t"."a") > 0     expected: MAX("t"."b")
```
DuckDB returns different rows for the two versions.
Tests: `test_having_grouped_source_prefers_grouped_column_over_alias`,
`test_having_grouped_source_prefers_input_column_inside_aggregate`, `test_having_grouped_source_alias_of_expression`.

### 8. A plain `JOIN ... ON` is treated like a comma join (line 270)
```python
if not (using or join.args.get("on") and join.method or join.side or join.kind):
```
Operator precedence makes this `on and method`. A plain `JOIN ... ON` has no method, side or kind, so
it counts as a comma join, and later `USING` columns stop moving to the front when `*` is expanded.
The intended condition is `on or method or side or kind`.
```sql
-- postgres
SELECT * FROM t JOIN u ON t.a = u.a JOIN v USING (c)
-- becomes  SELECT t.a, t.b, u.a, COALESCE(u.c, v.c) AS c, v.d ...
-- expected: COALESCE(u.c, v.c) AS c first (the output `INNER JOIN` already gives)
```
Test: `test_using_columns_first_after_plain_join_on`.

### 9. Columns over a chain of PIVOT/UNPIVOT get the first operator's alias (line 1056)
`scope.pivots[0].alias` should be `scope.pivots[-1].alias`: the last operator's alias names the
result. The first operator in a chain usually has no alias, so columns are qualified as `""."id"`,
which DuckDB rejects.
```sql
SELECT id, month FROM t UNPIVOT(...) UNPIVOT(...) AS w     -- expected w.id, w.month
```
Tests: `test_chained_unpivot_unqualified_columns_use_last_alias`,
`test_chained_pivot_unpivot_snowflake_unqualified_columns`.

### 10. Unknown columns inside a single PIVOT get the pivot's alias (line 1110)
```python
elif single_chain or column.name in produced:
```
This should be `and`. The comment above it says only columns produced by an earlier operator in the
chain should get the result's alias. With `or`, any unresolvable column in a single pivot is
qualified with the pivot's own output alias.
```sql
-- snowflake
SELECT * FROM t PIVOT(SUM(zz) FOR a IN (1, 2)) AS p
-- becomes  PIVOT(SUM("P"."ZZ") ...)    expected: SUM("ZZ"), left unqualified
```
Test: `test_pivot_unknown_column_not_qualified_with_pivot_alias`.

### 11. `ORDER BY 0` / `GROUP BY 0` picks the last column (line 713, `_select_by_pos`)
`expression.selects[int(node.this) - 1]` with position 0 reads index `-1`, the last projection,
instead of raising "Unknown output column".
`SELECT a, b FROM t ORDER BY 0` becomes `ORDER BY "b"`; DuckDB rejects position 0 as out of range.
This may predate the recent edits.
Tests: `test_order_by_zero_is_out_of_range`, `test_group_by_zero_is_out_of_range`.
