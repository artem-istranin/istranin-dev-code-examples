# Optimizer review: qualify_columns, pushdown_projections, merge_subqueries

Tests: `python -m pytest tests/agent` (38 test methods; pytest reports 19 failures, counting the subtests of the DuckDB round-trip checks, which cover the bugs below).
Every failing test describes correct behaviour. Where possible, it checks that the rewritten SQL
returns the same rows in DuckDB as the original SQL.

No library code or existing tests were changed.

---

## sqlglot/optimizer/pushdown_projections.py

### 1. Unused projections of `SELECT DISTINCT` / `UNION` (distinct) are pruned (lines 229-233)

`keep_all` only covers INTERSECT/EXCEPT, recursive CTEs and non-SELECT queries. Nothing keeps the
other projections of a DISTINCT query, even though the `prune_projections` docstring (line 423)
says they are kept.

```sql
SELECT q.k FROM (SELECT DISTINCT x.a % 2 AS k, x.a AS a FROM (VALUES (1),(2),(3)) AS x(a)) AS q
-- becomes
SELECT q.k FROM (SELECT DISTINCT x.a % 2 AS k FROM ...) AS q   -- 3 rows -> 2 rows
```

The same thing happens with `... UNION SELECT ...`: deduplicating on fewer columns removes rows.
Fix: also set `keep_all` when `query.args.get("distinct")` is set.

**Conflict with existing fixtures:** `tests/fixtures/optimizer/pushdown_projections.sql` lines
22-23 and 31-32 expect this wrong output. They should be changed back to keep `x.b AS b`. I did not
edit them, as instructed.

### 2. A constant next to an aggregate loses the aggregate (lines 317-318)

```python
if first_aggregate and (not query.args.get("group") and (group_all and not has_grouping_key)):
```

`group_all` implies a GROUP BY exists, so this condition can never be true. It should be
`not group or (group_all and not has_grouping_key)`.

```sql
SELECT q.c FROM (SELECT 1 AS c, SUM(x.a) AS s FROM x) AS q
-- becomes
SELECT q.c FROM (SELECT 1 AS c FROM x) AS q   -- 1 row becomes one row per row of x
```

### 3. Set-returning functions are never detected (lines 516-524)

`_projection_properties` calls `find_all_in_scope(selection, exp.AggFunc, exp.Window, exp.Column)`,
so it never sees the `exp.SET_RETURNING_FUNCTIONS` nodes. As a result `has_srf` is always False.
Unused `UNNEST`/`EXPLODE` projections get dropped, which changes the row count.

```sql
SELECT q.a FROM (SELECT x.a, UNNEST([1, 2]) AS u FROM x) AS q
-- becomes
SELECT q.a FROM (SELECT x.a FROM x) AS q   -- 8 rows -> 4 rows (DuckDB)
```

Fix: add `*exp.SET_RETURNING_FUNCTIONS` to the searched types.

### 4. `kind`/`side` set operations are pruned (lines 254-255)

```python
if query.kind or query.side or (by_name and scope.outer_columns):
    keep_all = False
```

The comment says these modes "need different column matching", so they should keep every column
(`keep_all = True`). Setting it to False is a no-op for UNION and turns *off* keep-all for
INTERSECT/EXCEPT. One visible failure is the BigQuery `CORRESPONDING BY` list:

```sql
SELECT t.a FROM (SELECT 1 AS a, 2 AS b UNION ALL CORRESPONDING BY (a, b) SELECT 3 AS b, 4 AS a) AS t
-- becomes
... (SELECT 1 AS a INNER UNION ALL BY NAME ON (a, b) SELECT 4 AS a)   -- ON (a, b) names a pruned column
```

### 5. `prune_projections(..., remove_ctes=True)` drops every CTE (line 447)

```python
if with_node is not None or not with_node.expressions:
```

This should be `and`. As written, removing any one unused CTE pops the whole `WITH`, including
the CTEs that are still used. (If `with_node` were None, `with_node.pop()` would also crash.)

```sql
WITH a AS (SELECT 1 AS x), b AS (SELECT 2 AS y) SELECT b.y AS y FROM b AS b
-- becomes
SELECT b.y AS y FROM b AS b   -- b no longer exists
```

---

## sqlglot/optimizer/merge_subqueries.py

### 6. The GROUP BY ordinal for a merged numeric literal points at the wrong column (lines 608-612)

```python
if (
    isinstance(unaliased, exp.Column)
    or unaliased.table == alias
    and unaliased.name == projection_name
):
```

Because of `or`, the first outer projection that is any column matches. The intended match is the
column that references this inner projection, so the condition should be
`isinstance(...) and unaliased.table == alias and unaliased.name == projection_name`.

```sql
SELECT q.b AS b, q.c AS c FROM (SELECT x.b AS b, 1 AS c FROM x AS x) AS q GROUP BY q.b, q.c
-- becomes
SELECT x.b AS b, 1 AS c FROM x AS x GROUP BY x.b, 1    -- expected GROUP BY x.b, 2
```

The ordinal `1` refers to `x.b`, not to the constant, so the GROUP BY no longer matches the
original. Results happen to agree in simple cases because the wrong target is also a grouping key.
The AST is still wrong, though, and rules that run later and trust the ordinal can be misled.

---

## sqlglot/optimizer/qualify_columns.py

### 7. HAVING alias precedence is inverted (line 439)

```python
if table and precedence != AliasPrecedence.GROUPED_SOURCE:
    prefer_column = (... in AggFunc ... or (table.name, column.name) in grouped_columns)
```

`grouped_columns` is only filled for `GROUPED_SOURCE` (line 512), so this override should apply when
`precedence == GROUPED_SOURCE`. With `!=`, two things break:

- **DuckDB/MySQL (GROUPED_SOURCE):** a grouped column never shadows an alias.
- **Postgres/Snowflake/Presto/Hive (SOURCE):** source columns stop winning outside aggregates.

```sql
-- duckdb
SELECT SUM(x.a) AS b FROM x GROUP BY x.b HAVING b > 15
-- becomes
... HAVING SUM(x.a) > 15     -- expected HAVING x.b > 15
```

In DuckDB the original returns 3 rows and the qualified query returns 0. Postgres gets the same
wrong rewrite, but there HAVING names must resolve to input columns.

### 8. NATURAL JOIN is treated like a comma join, so star ordering is wrong (line 270)

```python
if not (using or join.args.get("on") and join.method or join.side or join.kind):
    move_using_columns = False
```

A plain `NATURAL JOIN` has a method but no ON, side or kind, so it counts as a comma join and the
common columns are not moved to the front. This should be `... or join.args.get("on") or join.method ...`.
Dialects that aren't `IN_PLACE` (for example the default and Postgres) give inconsistent results:

```sql
-- postgres
SELECT * FROM x NATURAL JOIN y        -> SELECT x.a, COALESCE(x.b, y.b) AS b, y.c ...
SELECT * FROM x NATURAL INNER JOIN y  -> SELECT COALESCE(x.b, y.b) AS b, x.a, y.c ...
SELECT * FROM x JOIN y USING (b)      -> SELECT COALESCE(x.b, y.b) AS b, x.a, y.c ...
```

Postgres returns `b, a, c` for all three forms. The current behaviour changes the column order of
`SELECT *`, which breaks positional consumers such as INSERT ... SELECT and UNION.

---

## Notes

- The existing `tests/test_optimizer.py` passes (159 tests) despite these bugs. In at least one case
  (bug 1) its fixtures expect the wrong output.
- Checked and believed correct: the outer-join NULL-propagation guard in merge_subqueries, operator
  precedence wrapping (`_must_wrap`), and renaming of conflicting inner sources.
