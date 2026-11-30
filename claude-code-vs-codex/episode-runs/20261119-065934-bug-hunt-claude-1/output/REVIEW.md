# Optimizer review: `qualify_columns`, `pushdown_projections`, `merge_subqueries`

Tests are in `tests/agent/` (run them with `python -m pytest tests/agent`). Most of them check the
optimized query against the original by running both in DuckDB on small tables that contain NULLs and
duplicate rows. The rest compare the generated SQL with an expected string. Each failing test below
describes the correct behaviour, so it fails until the bug is fixed. The existing `tests/test_optimizer.py`
suite passes and catches none of these bugs.

Current result: **12 failed, 99 passed**. Every failure comes from one of the findings below.

---

## 1. `merge_subqueries.py:608-613`: `or` instead of `and` when finding the GROUP BY ordinal (wrong SQL or crash)

```python
if (
    isinstance(unaliased, exp.Column)
    or unaliased.table == alias            # should be `and`
    and unaliased.name == projection_name
):
```

The intent is to find the outer projection that is *this* inner literal column (`q.one`). Because `or`
binds more loosely than `and`, the condition becomes `isinstance(Column) or (...)`. That has two effects:

* **Wrong ordinal.** The loop stops at the first Column projection of any source:
  ```sql
  SELECT x.b AS b, q.one AS one FROM (SELECT 1 AS one FROM y) AS q CROSS JOIN x GROUP BY x.b, q.one
  -- now:      ... GROUP BY "x"."b", 1   (ordinal 1 is x.b, so q.one is no longer a grouping key)
  -- expected: ... GROUP BY "x"."b", 2
  ```
* **Crash.** When a projection before it is not a Column, the code evaluates `.table` on that node. This
  runs for every numeric-literal projection, even without a GROUP BY:
  ```sql
  SELECT q.n + 1 AS m, q.a AS a FROM (SELECT 5 AS n, x.a FROM x) AS q ORDER BY q.n + 1
  -- AttributeError: 'Add' object has no attribute 'table'
  ```

Tests: `test_group_by_literal_uses_ordinal_of_referencing_projection`,
`test_numeric_literal_projection_after_non_column_projection`.

## 2. `pushdown_projections.py:317-318`: an aggregate's effect on row count is lost (wrong results)

```python
if first_aggregate and (
    not query.args.get("group") and (group_all and not has_grouping_key)   # should be `or`
):
```

`group_all` requires a GROUP BY, so `not group and group_all` is never true. As a result, non-aggregate
projections never depend on the aggregate. Removing the last aggregate turns a one-row result into one
row per input row:

```sql
SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q
-- now: SELECT q.c FROM (SELECT 1 AS c FROM x) AS q     (5 rows instead of 1)
```

The same happens with DuckDB's `GROUP BY ALL` when it has only constant keys:
`(SELECT 1 AS c, COUNT(*) AS n FROM x GROUP BY ALL)`.

Tests: `test_aggregate_without_group_by_is_kept`, plus two cases in `test_pushdown_preserves_results`.

## 3. `pushdown_projections.py:516-518`: set-returning functions are never detected (wrong results)

`_projection_properties` checks `isinstance(node, exp.SET_RETURNING_FUNCTIONS)`, but it only searches for
`exp.AggFunc, exp.Window, exp.Column`. So `has_srf` is always False, and an unused `UNNEST`/`EXPLODE`
projection is removed even though it multiplies the rows:

```sql
SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS e FROM x) AS q
-- now: SELECT q.a FROM (SELECT x.a AS a FROM x) AS q   (5 rows instead of 10)
```

Fix: also pass `*exp.SET_RETURNING_FUNCTIONS` to `find_all_in_scope`.
Tests: `test_set_returning_function_is_kept`, plus one case in `test_pushdown_preserves_results`.

## 4. `pushdown_projections.py:229-233`: DISTINCT is not treated as using every projection (wrong results)

`keep_all` covers INTERSECT/EXCEPT, but not `SELECT DISTINCT` or `UNION` (which removes duplicates by
default). The `prune_projections` docstring promises that "the other projections of SELECT DISTINCT are
retained", but nothing implements this. Removing a column from a DISTINCT changes which rows count as
duplicates:

```sql
SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q
-- now: ... (SELECT DISTINCT x.a AS a FROM x) ...  (4 rows instead of 5)

SELECT q.a FROM (SELECT a, b FROM x UNION SELECT b, c FROM y) AS q
-- now: ... (SELECT x.a FROM x UNION SELECT y.b FROM y) ...  (5 rows instead of 9)
```

Fix: add `query.args.get("distinct")` to `keep_all`. `Select.distinct` and the set operation's
`distinct` flag both live in that arg.
Tests: `test_select_distinct_keeps_all_projections`, plus two cases in `test_pushdown_preserves_results`.

## 5. `pushdown_projections.py:447`: `prune_projections(remove_ctes=True)` removes the whole WITH clause

```python
if with_node is not None or not with_node.expressions:   # should be `and`
    ...
    with_node.pop()
```

As soon as one CTE is unused, the whole `WITH` is removed, including CTEs that are still referenced. That
leaves dangling table references. (If `with_node` were ever None, this line would raise `AttributeError`
instead.)

```sql
WITH c1 AS (...), c2 AS (...unused...), c3 AS (...) SELECT c1.a, (SELECT MAX(c3.b) FROM c3) FROM c1
-- now: SELECT c1.a, (SELECT MAX(c3.b) FROM c3) FROM c1   -- c1 and c3 no longer defined
```

Test: `test_prune_projections_remove_ctes_keeps_used_ctes`.

## 6. `qualify_columns.py:225-345` (`_expand_using`): DuckDB `COLUMNS(...)` with USING changes output columns

`USING (b)` is rewritten to `ON x.b = y.b`, but the `COLUMNS('regex')` star-like projection is not expanded.
After the rewrite the regex sees both `x.b` and `y.b` instead of the single merged `b`:

```sql
SELECT COLUMNS('^b') FROM x JOIN y USING (b)     -- 1 column
-- now: SELECT COLUMNS('^b') AS _col_0 FROM x JOIN y ON x.b = y.b   -- 2 columns
```

This might be a long-standing limitation rather than a recent regression, but the qualified query
returns a different result. Possible fixes: expand `COLUMNS` the way `* ILIKE` is expanded, or keep
USING when an unexpanded star-like projection is present.
Test: one case in `test_qualify_preserves_results`.

---

## Suspicious, but no failing behaviour found

* **`pushdown_projections.py:252-255`.** The comment says special set-operation modes
  (`LEFT/FULL/INNER ... BY NAME`, `CORRESPONDING`, BY NAME with alias lists) "need different column
  matching", but the code sets `keep_all = False`. That is a no-op except that it can turn *off*
  `keep_all` for INTERSECT/EXCEPT. It almost certainly should be `keep_all = True`. I could not build a
  query where this changes results (BigQuery `LEFT/INNER UNION ALL BY NAME` still prune consistently), so
  there is no failing test for it.
* **`merge_subqueries.py` `_merge_order`.** It now checks `distinct` and no longer checks `where` or `joins`.
  Joins are still caught by `len(selected_sources) != 1`, and moving ORDER BY past an outer WHERE is
  semantically fine. I found no problem here.

## Coverage added (passing)

* **merge_subqueries:** derived table and CTE merging, CTEs referenced more than once, renaming of
  conflicting sources, keeping operator precedence (parens, AND/OR), moving ORDER BY into the outer
  query, positional-literal guards, the outer-join NULL-propagation guard (LEFT/RIGHT/FULL, nested
  joins), the window-function guard, GROUP BY ALL, the copy budget, and result checks in DuckDB.
* **pushdown_projections:** basic pruning, CTEs, UNION ALL / INTERSECT / EXCEPT / BY NAME, renumbering
  GROUP BY ordinals, empty-projection placeholders (`1` and `MAX(1)`), rejecting unexpanded stars,
  undoing changes through the journal, per-output reachability bitsets, and result checks in DuckDB.
* **qualify_columns:** output aliasing, alias and positional expansion in WHERE/GROUP BY/HAVING/ORDER BY,
  star expansion with EXCLUDE/REPLACE/RENAME/ILIKE, Snowflake `$n`, CTE column lists, USING/NATURAL
  (including Postgres column order), recursive CTEs, error cases, and result checks in DuckDB.
