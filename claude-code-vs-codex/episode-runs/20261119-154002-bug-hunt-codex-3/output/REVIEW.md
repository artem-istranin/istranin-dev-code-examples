# Optimizer review

Reviewed `qualify_columns.py`, `pushdown_projections.py`, and `merge_subqueries.py`.
The findings below describe **18 confirmed problems** in the current checkout; they do
not establish which commit introduced them. Library code and existing tests were left
unchanged. New tests are in `tests/agent/`, with no skips or expected-failure markers.

## Reproduction and validation

Run from the repository root:

```sh
python -m pytest tests/agent
```

Current result: **40 failed, 29 passed (69 tests)**. All 40 failures correspond to
the confirmed findings below; parameterized cases exercise multiple manifestations
of the same defect. The failing tests assert the correct behavior and are intended
to pass after the library is fixed.

The tests execute the original SQL in DuckDB against an explicit expected result, then
apply the optimizer and check the generated SQL against that same result. Unordered
results are compared as multisets, preserving duplicate counts; output column names
and positions are also checked. Tests of qualification use `qualify(...,
dialect="duckdb", schema=..., identify=False)`. Pruning and merging tests use explicit
table-qualified input columns, aliased projections, and expanded projection lists.
The BigQuery pivot test separately checks AST qualification; its SQL results are
cross-checked in DuckDB, not in a live BigQuery service.

Unless stated otherwise, examples use these tables:

```sql
CREATE TABLE t(a INTEGER, b INTEGER);
INSERT INTO t VALUES (1, 10), (1, 20), (2, 20);
CREATE TABLE u(a INTEGER, b INTEGER);
INSERT INTO u VALUES (1, 99), (3, 88);
```

Existing optimizer tests also ran successfully:
`python -m pytest tests/test_optimizer.py -q --tb=short` reported **159 passed,
5,978 subtests passed**. That success does not establish semantic correctness: for
example, the existing projection-pruning fixture at
`tests/fixtures/optimizer/pushdown_projections.sql:23` and `:32` already expects the
incorrect `DISTINCT`/`UNION` pruning described below.

`make check` could not run because `make` is not installed. No installation or network
access was attempted.

## `sqlglot/optimizer/qualify_columns.py`

### Q1. Alias precedence is reversed for HAVING and overwritten for QUALIFY

**Location:** lines **438–443**, especially `precedence != AliasPrecedence.GROUPED_SOURCE`.

```sql
SELECT t.a AS original, MAX(t.b) AS a
FROM t GROUP BY t.a HAVING a = 1;
```

DuckDB binds `a` in `HAVING` to the grouped input column and returns `(1, 20)`.
Qualification instead emits `HAVING MAX(t.b) = 1` and returns no rows. The grouped
source check is applied to the wrong precedence modes. Conversely, it overwrites
`SOURCE` precedence for `QUALIFY`: `SELECT t.b AS a, ROW_NUMBER() OVER (ORDER BY t.a,
t.b) AS rn FROM t QUALIFY a = 1` should return `(10, 1), (20, 2)`, but becomes a filter
on `t.b = 1` and returns nothing.

**Tests:** `test_having_prefers_grouped_input_over_colliding_aggregate_alias`
(including ordinal grouping), `test_qualify_prefers_input_column_over_colliding_projection_alias`.

### Q2. SEMI/ANTI JOIN USING constructs an empty COALESCE

**Location:** lines **335–353** in `_expand_using`.

```sql
SELECT a FROM t SEMI JOIN u USING (a);
```

This must return `(1), (1)`; the analogous `ANTI JOIN` returns `(2)`.
`column_tables.setdefault` creates an empty entry for `a`, but semi/anti joins do not
populate it. The later replacement loop still calls `exp.func("coalesce")` with no
arguments, raising `ValueError: Required keyword: 'this' missing`. Such joins expose
the left key, so qualification should retain that reference rather than manufacture
a merged key with no operands.

**Test:** `test_using_semi_anti_join_keeps_left_key`.

### Q3. A qualified star incorrectly coalesces USING keys

**Location:** lines **1346–1352** in `_expand_stars`.

```sql
SELECT t.* FROM t FULL JOIN u USING (a);
```

For the unmatched `u` row, `t.*` must produce `(NULL, NULL)`. Qualification expands it
to `COALESCE(t.a, u.a), t.b`, producing `(3, NULL)` instead. `u.*` similarly acquires
a left-side key for unmatched `t` rows. Only an unqualified joined `*` exposes the
merged USING column; `table.*` exposes that table's own null-extended columns. The
coalescing branch does not distinguish these forms.

**Test:** `test_qualified_star_keeps_null_extended_using_key`.

### Q4. USING-key deduplication leaks across separate stars

**Location:** initialization at **1172**, use at **1342–1347**.

```sql
SELECT *, * FROM t JOIN u USING (a);
```

Each star has three outputs, so the query must return six columns. The second star
loses `a`, producing five. `SELECT *, t.*` similarly loses the second occurrence of
`a`. `coalesced_columns` is shared by the entire projection list, although USING-key
deduplication must restart for each independent star expansion.

**Test:** `test_using_key_deduplication_is_local_to_each_star`.

### Q5. EXCLUDE, REPLACE, and RENAME leak into subsequent stars

**Location:** dictionaries initialized at **1167–1169**, read at **1294–1297**;
helpers at **1428–1465** leave previous entries intact when a modifier is absent.

```sql
SELECT t.* EXCLUDE (b), t.* FROM t;
SELECT t.* REPLACE (42 AS b), t.* FROM t;
SELECT t.* RENAME (b AS c), t.* FROM t;
```

For the first input row these should respectively produce `(1, 1, 10)`,
`(1, 42, 1, 10)`, and columns named `a, c, a, b`. Instead the second star also
excludes `b`, replaces it with `42`, or renames it to `c`. Modifier state is keyed by
the table string's identity and persists across projection items. These modifiers
apply only to the star on which they are written.

**Test:** `test_star_modifiers_do_not_leak_into_later_stars`.

### Q6. Ordinal zero silently selects the last projection

**Location:** **711–715**, especially the unchecked index at **713**.

```sql
SELECT t.a AS a FROM t ORDER BY 0;
SELECT t.a AS a FROM t GROUP BY 0;
```

Both are invalid in DuckDB: projection ordinals start at one. `_select_by_pos`
subtracts one and indexes the list, so zero becomes Python index `-1` and resolves
to the last output. Qualification silently repairs the invalid query into one with
different meaning instead of reporting an out-of-range ordinal. The upper-bound
`IndexError` handler does not protect the lower bound.

**Test:** `test_zero_is_not_a_valid_projection_ordinal` checks both DuckDB's rejection
of the original input and the expected `OptimizeError` from qualification.

### Q7. BigQuery pivot outputs are classified as whole-table records

**Location:** **1047–1052** in `_qualify_columns`.

```sql
SELECT one FROM t
PIVOT (SUM(b) FOR a IN (1 AS one, 2 AS two)) AS p;
```

`one` is a scalar pivot output and should become `Column(table="p", this="one")`.
It instead becomes `TableColumn(this="one")`, with no source qualification. The
condition uses the dialect's `TABLE_ALIASES_SHADOW_COLUMN_NAMES` flag as a sufficient
condition, even when the identifier does not match any pivot alias. That flag should
only decide precedence when an actual table-name collision exists. This corrupts the
semantic AST and hides the column from ordinary `exp.Column` dependency traversal.
The generated SQL happens to remain executable in this minimal example; the test
therefore checks the AST contract explicitly rather than claiming changed SQL rows.

**Test:** `test_bigquery_pivot_output_is_a_qualified_column_not_a_table_record`.

## `sqlglot/optimizer/pushdown_projections.py`

### P1. DISTINCT and distinct UNION lose duplicate-defining columns

**Location:** **229–233**, `keep_all` omits duplicate elimination; pruning occurs at
**458–498**.

```sql
SELECT q.a AS a FROM (SELECT DISTINCT t.a AS a, t.b AS b FROM t) AS q;
SELECT q.a AS a FROM (
  SELECT t.a AS a, t.b AS b FROM t
  UNION SELECT u.a AS a, u.b AS b FROM u
) AS q;
```

The first query returns `(1), (1), (2)`. Dropping `b` below `DISTINCT` collapses the
two distinct `(a, b)` rows with `a = 1`, leaving only `(1), (2)`. The UNION example
must return five rows, including three occurrences of `1`, but returns three rows
with only one `1`. `UNION BY NAME` has the same problem. Unselected columns can still
determine the multiplicity of selected outputs and must remain dependencies of
these duplicate-eliminating scopes.

**Tests:** `test_distinct_retains_columns_that_determine_row_multiplicity`,
`test_union_distinct_retains_columns_that_determine_duplicates`.

### P2. Removing the last aggregate changes a constant projection's row count

**Location:** **317–324**, especially the conjunction at **318**.

```sql
SELECT q.k AS k FROM (SELECT 7 AS k, COUNT(*) AS n FROM t) AS q;
```

The result must contain one `7`. Pruning removes `COUNT(*)` and produces three rows.
With `WHERE FALSE`, the aggregate query still returns one row, but pruning returns
zero. Both failures also occur with bare `GROUP BY ALL`.
The dependency intended to retain an aggregate requires both no GROUP BY and
`group_all`, mutually exclusive conditions. The aggregate placeholder only helps
when *all* projections are removed; it does not protect a retained constant.

**Test:** `test_retained_constant_does_not_lose_aggregate_cardinality` covers both
grouping forms and both empty and nonempty inputs.

### P3. Select-list set-returning functions are never detected

**Location:** **516–524** in `_projection_properties`; dependency intended at **313**.

```sql
SELECT q.a AS a FROM (
  SELECT t.a AS a, UNNEST([1, 2]) AS n FROM t
) AS q;
```

The query returns six rows. Pruning the unused `n` projection reduces it to three.
With an empty integer array, the original returns zero rows and the transformed
query incorrectly returns three. The traversal requests only `AggFunc`, `Window`,
and `Column`, then tests those yielded nodes for membership in
`SET_RETURNING_FUNCTIONS`. `Unnest` is never visited, leaving `has_srf` false.

**Test:** `test_unused_select_list_unnest_still_determines_cardinality`.

### P4. The public pushdown pass never removes unused CTEs

**Location:** call at **39**, default argument at **419**, deletion gate at **438**.

```sql
WITH unused AS (SELECT 9 AS a), used AS (SELECT t.a AS a FROM t)
SELECT used.a AS a FROM used;
```

`pushdown_projections` documents removal of unused CTEs, but calls
`prune_projections` without enabling `remove_ctes`. The default is false, so the
unused CTE remains. This is an optimization/API-contract defect rather than a row
value change. The test verifies the query still returns its expected rows and that
only the reachable `used` definition remains.

**Test:** `test_pushdown_removes_unreferenced_ctes`.

### P5. Explicit CTE removal deletes the entire WITH, including live siblings

**Location:** **447–451**, `with_node is not None or not with_node.expressions`.

Using the preceding query, call:

```python
reachability = projection_reachability(expression, whole_query=True)
prune_projections(reachability, root=0, remove_ctes=True)
```

Instead of removing only `unused`, this emits `SELECT used.a AS a FROM used`, with
no definition of `used`, and DuckDB raises a missing-table error. A present WITH
node makes the `or` condition true regardless of its remaining definitions. The
WITH wrapper must remain while it still contains reachable CTEs. P4 currently masks
this separate defect in the public pushdown entry point.

**Test:** `test_removing_one_dead_cte_preserves_live_siblings`.

### P6. Projection aliases used in DISTINCT ON, HAVING, or QUALIFY are dropped

**Location:** dependency collection at **289–290** and **352–358**;
`_output_column_refs` at **533–537** only considers ordering/distribution clauses.

```sql
SELECT q.a AS a FROM (
  SELECT DISTINCT ON (k) t.a AS a, t.b + 1 AS k
  FROM t ORDER BY t.a, t.b
) AS q;
```

This returns two rows with `a = 1`. Pruning drops `k` even though `DISTINCT ON (k)`
still references it, producing invalid SQL. Likewise,
`SELECT t.a AS a, 7 AS k FROM t GROUP BY t.a HAVING k > 3`, or
`SELECT t.a AS a, 7 AS k FROM t QUALIFY k = 7 AND ROW_NUMBER() OVER () > 0`, breaks
when wrapped in `SELECT q.a ...` and pruned. These alias references also survive the
normal qualification pass; they are not merely unqualified source columns passed
incorrectly to the optimizer. All retained clauses need dependency edges to the
projection aliases they use.

**Test:** `test_clause_alias_references_keep_their_projections`.

### P7. Pruning the last window function invalidates a retained QUALIFY clause

**Location:** SELECT dependency analysis at **294–324**, projection removal at **498**.

```sql
SELECT q.a AS a FROM (
  SELECT t.a AS a, ROW_NUMBER() OVER () AS rn FROM t QUALIFY t.a = 1
) AS q;
```

The original is valid and returns `(1), (1)`. Pruning removes `rn`, leaving a QUALIFY
clause in a query with no window function. DuckDB rejects this with "at least one
window function must appear in the SELECT column or QUALIFY clause". This is
separate from P6: the clause references no output alias. Keeping QUALIFY requires
retaining a window function or making another valid, semantics-preserving rewrite.

**Test:** `test_qualify_retains_at_least_one_window_function`.

## `sqlglot/optimizer/merge_subqueries.py`

### M1. Numeric-projection ordinal lookup crashes or selects an unrelated column

**Location:** **608–614**, especially the `or` at **610**.

```sql
SELECT COUNT(*) AS n, q.k AS k
FROM (SELECT t.a AS a, 7 AS k FROM t) AS q GROUP BY q.k;
```

This must return `(3, 7)`. Merging raises `AttributeError: 'Count' object has no
attribute 'table'`. The `isinstance(..., Column) or ...` condition reads `.table`
on non-columns, and accepts *every* Column regardless of its source/name.
Even a nongrouped `SELECT q.a + 1 AS n, q.k AS k ...` crashes on `Add`.

When the first projection is an unrelated column, the wrong ordinal is observable:
`SELECT q.a AS a, q.k AS k, GROUPING(q.k) AS g ... GROUP BY q.a, q.k` should return
`(1, 7, 0), (2, 7, 0)`. It instead becomes `GROUP BY t.a, 1` with `GROUPING(7)` and
fails binding. The numeric key is projection 2, not projection 1.

**Tests:** `test_numeric_group_key_can_follow_non_column_projection`,
`test_numeric_group_key_ordinal_matches_its_own_projection`,
`test_numeric_projection_can_merge_without_group_by`.

### M2. Moving ORDER BY loses its inner projection-alias bindings

**Location:** **707–720**, especially direct assignment of `inner_order` at **720**.

```sql
SELECT q.a AS a FROM (
  SELECT t.a AS a, -t.b AS sort_key FROM t ORDER BY sort_key DESC
) AS q LIMIT 1;
```

The result must be `(1)`. Merging removes the `sort_key` projection but carries
`ORDER BY sort_key DESC` into the parent unchanged, causing a binding error. If the
outer projection is instead `q.a AS sort_key`, and the inner order additionally
uses `t.a DESC`, the moved sort key silently binds to the outer alias and returns
`(2)` instead of `(1)`. An alias must be resolved to its inner expression before
moving the order to a different projection namespace, or the merge must be withheld.

**Tests:** `test_merged_order_by_retains_inner_computed_alias_binding`,
`test_merged_order_by_is_not_captured_by_outer_alias`.

### M3. A window result can be inlined into another window's PARTITION BY

**Location:** **290–295** in `_window_projection_blocks_merge`.

```sql
SELECT ROW_NUMBER() OVER (PARTITION BY q.rn ORDER BY q.a) AS n
FROM (
  SELECT t.a AS a, ROW_NUMBER() OVER (ORDER BY t.a, t.b) AS rn FROM t
) AS q;
```

Each inner row has a distinct `rn`, so the result is three `1` values. Merging emits
`PARTITION BY ROW_NUMBER() OVER (...)` inside the outer window, which DuckDB rejects:
window functions cannot be nested in window definitions. The ancestor restriction
checks `Group`, `Order`, `Having`, and `AggFunc`, but misses a `Window` reached
through `partition_by` under nonaggregate window functions such as `ROW_NUMBER`.

**Test:** `test_window_partition_cannot_inline_another_window`.

### M4. Source renaming ignores alias capture across correlated scope boundaries

**Location:** **497–502** in `_rename_inner_sources`, with replacements at **630–641**.

```sql
SELECT o.a AS a FROM t AS o WHERE EXISTS (
  SELECT q.a AS a FROM (SELECT o.a AS a FROM t AS o) AS q
  WHERE q.a = o.a AND q.a = 1
);
```

The original returns two `1` values. Merging introduces the derived table's local
`o` into the EXISTS scope and turns the correlation into `o.a = o.a`. The result
incorrectly also includes `2`. The same failure occurs when `q` is a CTE.

Capture also happens in the opposite direction:

```sql
SELECT (SELECT q.a AS a FROM u AS t ORDER BY t.a LIMIT 1) AS a
FROM (SELECT t.a AS a FROM t) AS q;
```

Replacing `q.a` with `t.a` inside the scalar subquery binds it to `u AS t`, changing
`(1), (1), (2)` into `(1), (1), (1)`. The rename set contains only the two merging
scopes' local sources. It misses both ancestor aliases used by correlated references
and descendant aliases that can capture newly inlined references.

**Tests:** `test_inner_alias_does_not_capture_correlated_outer_reference`,
`test_inlined_projection_is_not_captured_by_descendant_source`.

## Additional coverage

Passing tests cover safe arithmetic/filter and CTE merges, local alias renaming,
outer-join NULL preservation, window/filter and LIMIT barriers, and merge copy
budgets. Projection tests also exercise INTERSECT/EXCEPT (including ALL), UNION ALL,
BY NAME NULL padding, shared CTE consumers, correlated filter dependencies, ordinal
renumbering, aggregate placeholders, per-output reachability, star rejection before
mutation, and journal rollback including parent/index links. Qualification controls
cover full-join coalescing for unqualified stars, noncolliding HAVING behavior,
correlation, ambiguity rejection, and idempotence.
