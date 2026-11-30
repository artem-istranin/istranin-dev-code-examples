# Optimizer review: qualify_columns, pushdown_projections, merge_subqueries

Tests are in `tests/agent/` (run them with `python -m pytest tests/agent`). Each problem below has at least one
test that describes the correct behaviour, so these tests fail until the bug is fixed. Where the
problem changes query results, the test runs the query before and after optimization in DuckDB
and compares the outputs. The other tests (53) cover existing behaviour and currently pass.

Schema used in examples: `x(a, b)`, `y(b, c)`, `z(c, d)`.

---

## sqlglot/optimizer/pushdown_projections.py

### 1. `SELECT DISTINCT` projections are pruned (lines 229-233, `keep_all`)

```sql
SELECT q.a FROM (SELECT DISTINCT a, b FROM x) AS q
-- becomes
SELECT q.a AS a FROM (SELECT DISTINCT x.a AS a FROM x AS x) AS q
```
Removing `b` changes which rows are distinct, so the outer query returns fewer rows. The
`prune_projections` docstring says DISTINCT companions are kept, but `projection_reachability`
never looks at `distinct`. It should set `keep_all` for a `Select` that has a `distinct` arg.
Tests: `test_select_distinct_keeps_all_projections`, `test_select_distinct_structural`.

### 2. `UNION` (DISTINCT) arms are pruned (lines 229-233, `keep_all`)

```sql
SELECT q.a FROM (SELECT a, b FROM x UNION SELECT b, c FROM y) AS q
-- becomes
SELECT q.a AS a FROM (SELECT x.a AS a FROM x AS x UNION SELECT y.b AS b FROM y AS y) AS q
```
`UNION` removes duplicate whole rows, so every column takes part, just as with INTERSECT and EXCEPT,
which are already in `keep_all`. Only `UNION ALL` can be pruned. Here DuckDB returns a different
multiset of rows. Test: `test_union_distinct_keeps_all_projections`.

### 3. Removing the last aggregate of an ungrouped SELECT changes the row count (line 318)

```sql
SELECT q.c FROM (SELECT 1 AS c, COUNT(*) AS n FROM x) AS q
-- becomes
SELECT q.c AS c FROM (SELECT 1 AS c FROM x AS x) AS q   -- one row per row of x instead of 1
```
The condition is `not query.args.get("group") and (group_all and not has_grouping_key)`. Without a
GROUP BY, `group_all` is false, so the whole condition is never true and the non-aggregate
outputs don't depend on the aggregate. The comment above it describes an OR ("…, even with
GROUP BY ALL"), so it should be `not group or (group_all and not has_grouping_key)`.
Tests: `test_dropping_last_aggregate_without_group_by_keeps_one_row`, `..._structural`.

### 4. Projections with set-returning functions are pruned (lines 516-524, `_projection_properties`)

```sql
SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS e FROM x) AS q        -- duckdb
SELECT q.a FROM (SELECT a, EXPLODE(ARRAY(1, 2)) AS e FROM x) AS q  -- spark
-- the UNNEST/EXPLODE projection is removed, so each input row appears once instead of twice
```
`find_all_in_scope(selection, exp.AggFunc, exp.Window, exp.Column)` never returns an
`exp.SET_RETURNING_FUNCTIONS` node, so `has_srf` is always False and the `has_srf` dependency at
line 313 is dead code. The search must include `*exp.SET_RETURNING_FUNCTIONS`.
Tests: `test_set_returning_function_projection_is_kept`, `test_explode_projection_is_kept`.

### 5. Set operations with a kind/side (CORRESPONDING / BY NAME modes) can be pruned (line 255)

```sql
-- bigquery
SELECT q.a FROM (SELECT a, b FROM x INNER EXCEPT DISTINCT BY NAME SELECT a, b FROM x) AS q
-- becomes ... (SELECT x.a AS a FROM x INNER EXCEPT DISTINCT BY NAME SELECT x.a AS a FROM x)
```
The comment says these modes "need different column matching", which means every column must be
kept. But the code sets `keep_all = False`. That does nothing for UNION, and for INTERSECT/EXCEPT it
turns off the protection they would otherwise have. Here EXCEPT then compares only `a` instead of
`(a, b)`. The same applies to BY NAME with an alias list (`scope.outer_columns`). It should be
`keep_all = True`. Test: `test_corresponding_mode_set_operation_keeps_all_columns`.

### 6. `prune_projections(..., remove_ctes=True)` removes the entire WITH clause (line 447)

```sql
WITH u AS (SELECT a FROM x), v AS (SELECT b FROM y) SELECT u.a FROM u
-- becomes
SELECT u.a AS a FROM u AS u            -- u no longer exists
```
`if with_node is not None or not with_node.expressions:` is always true once a CTE is popped from a
real WITH, so the whole WITH is removed even when CTEs that are still used remain. (If
`with_node` were None, it would raise `AttributeError` instead.) It should be
`with_node is not None and not with_node.expressions`.
Tests: `test_prune_projections_remove_ctes_keeps_used_ctes` (fails),
`test_prune_projections_remove_ctes_removes_last_unused_cte` (passes).

---

## sqlglot/optimizer/merge_subqueries.py

### 7. Wrong GROUP BY ordinal or crash when a literal projection is merged (lines 608-612, `_merge_expressions`)

```python
if (
    isinstance(unaliased, exp.Column)
    or unaliased.table == alias
    and unaliased.name == projection_name
):
```
Because `and` binds tighter than `or`, this matches the first outer projection that is any column,
or it calls `.table` on a non-column.

* Wrong ordinal:
  ```sql
  SELECT y.b AS b, q.c AS c, COUNT(*) AS n
  FROM y CROSS JOIN (SELECT 1 AS c, x.a AS a FROM x) AS q GROUP BY y.b, q.c
  -- becomes ... GROUP BY y.b, 1     (1 is y.b; it should be 2, the position of c)
  ```
* Crash:
  ```sql
  SELECT COUNT(*) AS n, q.c AS c FROM (SELECT 1 AS c, x.a AS a FROM x) AS q GROUP BY q.c
  -- AttributeError: 'Count' object has no attribute 'table'
  ```
It should be `isinstance(unaliased, exp.Column) and unaliased.table == alias and unaliased.name == projection_name`.
Tests: `test_literal_group_key_becomes_ordinal_of_its_own_projection`,
`test_literal_group_key_after_non_column_projection_does_not_crash`.

---

## sqlglot/optimizer/qualify_columns.py

### 8. Plain `JOIN ... ON` and `NATURAL JOIN` are treated as comma joins when ordering USING columns (line 270, `_expand_using`)

```python
if not (using or join.args.get("on") and join.method or join.side or join.kind):
    move_using_columns = False
```
`on and method` is only true for joins that have both an ON clause and a method, which almost
never happens. A bare `JOIN y ON ...` (no kind, side or method) and a `NATURAL JOIN` (method only,
and `using` isn't computed yet) are both treated as comma joins. After that, USING columns are
no longer moved to the front in `USING_LIST`/`LEFT_TABLE` dialects (default, Postgres, MySQL, …):

```sql
-- postgres
SELECT * FROM x INNER JOIN y ON x.b = y.b JOIN z USING (c)  -> COALESCE(y.c, z.c) AS c, x.a, x.b, y.b, z.d
SELECT * FROM x       JOIN y ON x.b = y.b JOIN z USING (c)  -> x.a, x.b, y.b, COALESCE(y.c, z.c) AS c, z.d   (wrong)

SELECT * FROM x JOIN y USING (b)  -> COALESCE(x.b, y.b) AS b, x.a AS a, y.c AS c
SELECT * FROM x NATURAL JOIN y    -> x.a AS a, COALESCE(x.b, y.b) AS b, y.c AS c         (wrong)
```
Two queries that mean the same thing expand `*` to different column orders, and the NATURAL JOIN order doesn't
match the engine's, so positional consumers such as `INSERT ... SELECT *`, set operations and ordinals break. It
should be `using or join.args.get("on") or join.method or join.side or join.kind`. (DuckDB and
SQLite use `IN_PLACE` ordering, so the bug doesn't show there.)
Tests: `test_using_column_moves_first_after_plain_join_on[postgres|None]`,
`test_natural_join_columns_come_first[postgres|mysql]`.

---

## Minor observations (no test, low confidence / pre-existing)

* `merge_subqueries.py:443`: merging into a JOIN is rejected whenever the inner query has joins.
  This makes `_outer_select_joins_on_inner_select_join` (lines 332-358) effectively dead code. It is
  conservative, so results are not wrong, but some merges are skipped that would be valid.
* `qualify_columns.py:713` (`_select_by_pos`): an ordinal of `0` or a negative ordinal indexes from
  the end of the list (`selects[-1]`), so `ORDER BY 0` silently becomes the last projection instead
  of raising "Unknown output column".
