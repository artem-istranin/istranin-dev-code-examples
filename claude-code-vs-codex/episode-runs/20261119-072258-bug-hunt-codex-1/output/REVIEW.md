# Optimizer review

Reviewed `qualify_columns.py`, `pushdown_projections.py`, and `merge_subqueries.py`.
The findings below concern the supplied checkout; without Git history, I cannot establish
which changes introduced them. Library code and existing tests were left unchanged.

## Reproduction and validation

Run from the repository root:

```sh
python -m pytest tests/agent
```

Result: **44 failed, 41 passed** (85 cases). The failures assert correct behavior; none
are skipped or marked xfail. There are **18 findings** below, grouping related symptoms.

The tests use an in-memory DuckDB database and compare original SQL with the rewritten
SQL, preserving duplicate row counts. Star tests also compare output column names.
Pushdown and merge tests first verify that qualification alone preserves the query,
so failures can be attributed to the pass under review. AST assertions cover BigQuery's
PIVOT column classification, volatile expression duplication, and optimization contracts.
BigQuery was not available for execution; its PIVOT finding is an AST invariant check.
The volatile-expression tests inspect the tree rather than rely on random outcomes.

Common data used in the examples:

```sql
CREATE TABLE t(a INTEGER, b INTEGER);
INSERT INTO t VALUES (1, 10), (1, 20), (2, 30);
CREATE TABLE u(a INTEGER, b INTEGER);
INSERT INTO u VALUES (1, 100), (3, 300);
```

Qualification uses `qualify(parse_one(sql, read="duckdb"), schema=..., dialect="duckdb",
identify=False)`, with the schema above. The other passes receive that qualified tree.

Python 3.12.16, pytest 9.2.0, DuckDB 2.0.0 were used. The existing
`TestOptimizer.test_qualify_columns`, `test_pushdown_projection`, and
`test_merge_subqueries` tests all passed. `make check` could not run because `make`
is not installed; `ruff` is also unavailable. No dependencies were installed.

## qualify_columns.py

### Q1. SEMI/ANTI USING joins construct an empty COALESCE — high

**Location:** `sqlglot/optimizer/qualify_columns.py:335–353`, `_expand_using`.

```sql
SELECT a FROM t SEMI JOIN u USING (a);
```

This must return two rows containing `1`. Qualification instead raises
`ValueError: Required keyword: 'this' missing ... Coalesce`. `setdefault` creates
an empty entry for the USING key, the SEMI/ANTI branch deliberately does not populate
it, and the subsequent unqualified-column rewrite calls `COALESCE()` with no arguments.
These joins expose the left key, not a merged key with the hidden right table.
`ANTI JOIN` fails for the same reason; its expected result is `(2)`.

**Test:** `test_using_semi_and_anti_join_keep_left_key`.

### Q2. HAVING/QUALIFY alias precedence is inverted — high

**Location:** `sqlglot/optimizer/qualify_columns.py:438–443`, `_expand_alias_refs`.

```sql
SELECT SUM(a) AS b FROM t GROUP BY b HAVING b > 15;
```

DuckDB binds HAVING's `b` to the grouped input `t.b`, returning `(1), (2)`.
Qualification rewrites it to `HAVING SUM(t.a) > 15`, returning no rows.
The grouped-input precedence adjustment is guarded by
`precedence != AliasPrecedence.GROUPED_SOURCE`, so it is not applied when needed.
Conversely, it overrides ordinary SOURCE precedence, causing
`SELECT a AS b, ROW_NUMBER() OVER (...) AS rn FROM t QUALIFY b > 15`
to filter on `a` instead of input `b`. Positional grouping has the same HAVING bug.

**Test:** `test_clause_input_precedence_over_colliding_alias`.

### Q3. Qualified stars incorrectly use merged USING keys — high

**Location:** `sqlglot/optimizer/qualify_columns.py:1341–1352`, `_expand_stars`.

```sql
SELECT u.* FROM t LEFT JOIN u USING (a);
```

The unmatched left row must produce `(NULL, NULL)`. The rewrite projects
`COALESCE(t.a, u.a)` instead of `u.a`, producing `(2, NULL)`.
Only an unqualified `*` uses the joined relation's merged key. `t.*` and `u.*`
must retain their own keys and null padding. Selecting both stars also loses a key
column entirely. FULL joins and NATURAL joins exhibit the same problem.

**Test:** `test_qualified_star_keeps_each_tables_own_using_key`.

### Q4. USING-key deduplication leaks between separate stars — high

**Location:** `sqlglot/optimizer/qualify_columns.py:1172,1195,1342–1347`, `_expand_stars`.

```sql
SELECT *, * FROM t FULL JOIN u USING (a);
```

Each star contributes three columns, so the result must have six columns.
The rewrite has five: the second merged `a` is missing. `coalesced_columns` is
initialized once for the entire SELECT list and suppresses a key already emitted
by a previous star. Deduplication must be local to each star expansion.

**Test:** `test_repeated_unqualified_star_repeats_using_key`.

### Q5. Star modifiers leak into subsequent stars — high

**Location:** `sqlglot/optimizer/qualify_columns.py:1167–1169,1195,1294–1297`, `_expand_stars`;
also `_add_except_columns`, `_add_replace_columns`, and `_add_rename_columns`.

```sql
SELECT * EXCLUDE (b), * FROM t;
SELECT * REPLACE (b + 1 AS b), * FROM t;
SELECT * RENAME (b AS c), * FROM t;
```

The modifier dictionaries persist across the SELECT list, keyed by source identity.
A subsequent plain star does not clear them. The first query loses the final `b`;
the second increments `b` in both stars instead of only the first; the third changes
the final output name from `b` to `c`. Modifiers belong to their individual star.

**Test:** `test_star_modifiers_do_not_leak_to_later_star`.

### Q6. REPLACE/RENAME are ignored for merged USING keys — high

**Location:** `sqlglot/optimizer/qualify_columns.py:1346–1365`, `_expand_stars`.

```sql
SELECT * REPLACE (a + 1 AS a) FROM t FULL JOIN u USING (a);
```

The output keys must be `2, 2, 3, 4`; the rewrite returns `1, 1, 2, 3`.
The USING branch creates its own `COALESCE` selection, bypassing replacement and
renaming logic in the other branch. `RENAME (a AS key)` likewise retains the wrong
output name `a`. The modifier must apply to the merged key as it does to other outputs.

**Test:** `test_star_modifiers_apply_to_merged_using_key`.

### Q7. Output ordinal zero silently selects the last projection — medium

**Location:** `sqlglot/optimizer/qualify_columns.py:711–715`, `_select_by_pos`.

```sql
SELECT a, b FROM t ORDER BY 0;
SELECT a, b FROM t GROUP BY 0;
```

SQL output ordinals are one-based. Both are invalid DuckDB references, but indexing
`selects[int(node.this) - 1]` accepts Python index `-1`. ORDER BY 0 becomes ORDER BY b,
silently accepting a query with a nonexistent output position. Check the lower bound
as well as the existing upper-bound error handling.

**Test:** `test_zero_is_not_a_valid_output_ordinal`.

### Q8. BigQuery PIVOT columns are misclassified as whole-table records — medium

**Location:** `sqlglot/optimizer/qualify_columns.py:1047–1052`, `_qualify_columns`.

```sql
SELECT year
FROM sales PIVOT(SUM(amount) FOR quarter IN ('Q1')) AS p;
```

With schema `sales(year INT, quarter VARCHAR, amount INT)`, `year` is an ordinary
column of the pivot result. The qualified AST contains `TableColumn(year)` rather
than `Column(year, table=p)`. The condition uses the dialect flag
`TABLE_ALIASES_SHADOW_COLUMN_NAMES` as sufficient evidence that every bare name is
a table alias. BigQuery enables that flag, but `year` does not name any table.
The result violates qualification's column-binding contract and loses the column's
source and type information needed by downstream analysis. This check does not claim
that the generated bare SQL, by itself, necessarily returns different values.

**Test:** `test_bigquery_pivot_output_column_is_not_a_table_record`.

## pushdown_projections.py

### P1. DISTINCT projections are pruned before duplicate elimination — high

**Location:** `sqlglot/optimizer/pushdown_projections.py:229–233,275–276`,
`projection_reachability`.

```sql
SELECT q.a FROM (SELECT DISTINCT a, b FROM t) q;
SELECT q.a FROM (SELECT a, b FROM t UNION SELECT a, b FROM t) q;
```

Both queries return the multiset `(1), (1), (2)`. The rewrite drops `b` before
duplicate elimination and returns only `(1), (2)`. `keep_all` protects INTERSECT
and EXCEPT but omits SELECT DISTINCT and UNION DISTINCT. Unused outputs still
distinguish rows at these operations; they cannot generally be removed.
UNION DISTINCT BY NAME has the same failure.

**Test:** `test_duplicate_elimination_keeps_all_distinguishing_values`.

### P2. DISTINCT ON alias dependencies are not retained — high

**Location:** `sqlglot/optimizer/pushdown_projections.py:289–290,530–537`,
`projection_reachability` / `_output_column_refs`.

```sql
SELECT q.b
FROM (SELECT DISTINCT ON (k) a + 1 AS k, b FROM t ORDER BY b) q;
```

The original returns `(10), (30)`. The rewrite deletes the projection defining `k`
but leaves `DISTINCT ON (k)`, causing a DuckDB binding error. Qualification legitimately
retains this output-alias reference. Alias dependency collection handles ORDER, SORT,
DISTRIBUTE, and CLUSTER but not DISTINCT ON. Even an implementation that permits
pruning non-key DISTINCT ON outputs must retain its key definitions.

**Test:** `test_distinct_on_alias_remains_available`.

### P3. Removing the last aggregate changes scalar aggregation into a scan — high

**Location:** `sqlglot/optimizer/pushdown_projections.py:316–324`, `projection_reachability`.

```sql
SELECT q.k FROM (SELECT 7 AS k, COUNT(*) AS n FROM t) q;
```

This must return exactly one `(7)`, including when `t` is empty. Pruning COUNT returns
three rows for the sample data and zero rows for empty input. The protection requires
both `not query.args.get("group")` and `group_all`, which cannot hold together:
`group_all` requires a GROUP BY node. It must protect both global aggregation and
GROUP BY ALL with no inferred keys. The latter fails too. An aggregate used only by
an unused named window also loses its cardinality effect.

**Tests:** `test_unused_last_aggregate_still_controls_cardinality`,
`test_aggregate_in_unused_named_window_still_controls_cardinality`.

### P4. Set-returning projections are not discovered — high

**Location:** `sqlglot/optimizer/pushdown_projections.py:515–524`, `_projection_properties`.

```sql
SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS element FROM t) q;
```

This must return six rows. The rewrite removes UNNEST and returns three.
With `UNNEST([])`, the original has no rows but the rewrite produces three.
The traversal only yields AggFunc, Window, and Column nodes; its subsequent
SET_RETURNING_FUNCTIONS check therefore never sees the UNNEST/UDTF node. A projection
whose value is unused may still multiply or eliminate rows.

**Test:** `test_unused_unnest_still_controls_cardinality`.

### P5. Removing one dead CTE drops the entire WITH clause — high

**Location:** `sqlglot/optimizer/pushdown_projections.py:447–451`, `prune_projections`.

```sql
WITH live AS (SELECT a FROM t), dead AS (SELECT b FROM t)
SELECT live.a FROM live;
```

After analysis with `whole_query=True`, calling
`prune_projections(reachability, root=0, remove_ctes=True)` produces a SELECT from
`live` with no WITH clause. The condition
`with_node is not None or not with_node.expressions` is true for any normal WITH
node, even when live siblings remain. Pop the WITH only when it exists and is empty.
Otherwise the result references a missing relation (or could accidentally bind a
physical table with the same name).

**Test:** `test_pruning_one_dead_cte_does_not_remove_live_sibling`.

### P6. Public pushdown no longer removes unused CTEs as documented — low

**Location:** `sqlglot/optimizer/pushdown_projections.py:38–39,419`,
`pushdown_projections` / `prune_projections`.

```sql
WITH dead AS (SELECT a, b FROM t) SELECT u.a FROM u;
```

`pushdown_projections` advertises removal of unused projections and CTEs, but it calls
`prune_projections` without enabling `remove_ctes`, whose default is false. The entire
dead CTE survives. This is an optimization/API-contract regression, not a demonstrated
wrong-result case. Fixing the call also requires fixing P5, or enabling the documented
behavior would delete live CTE definitions.

**Test:** `test_public_pushdown_removes_unreachable_cte`.

## merge_subqueries.py

### M1. Numeric projection matching crashes or chooses the wrong GROUP BY ordinal — high

**Location:** `sqlglot/optimizer/merge_subqueries.py:603–625`, `_merge_expressions`.

```sql
SELECT SUM(q.a) AS total, q.k
FROM (SELECT a, 7 AS k FROM t) q GROUP BY q.k;
```

This valid query should return `(4, 7)`, but merging raises `AttributeError` on
`Sum.table`. The matching condition uses `isinstance(unaliased, exp.Column) OR ...`:
non-columns reach attributes they do not have, while any column matches without
checking its source or name. It also crashes with literal outer outputs even without
GROUP BY, and after inlining the first of two constants.

The wrong-column match can silently alter results:

```sql
SELECT q.a, q.k, COUNT(*) AS n
FROM (SELECT a, 7 AS k FROM t) q GROUP BY ROLLUP(q.a), q.k;
```

The expected rows are `(1,7,2), (2,7,1), (NULL,7,3)`. It generates
`GROUP BY ROLLUP(t.a), 1`, grouping on `a` instead of the constant output at position 2.
The total row disappears and each per-a row appears twice.

**Tests:** `test_numeric_projection_merge_handles_noncolumn_outer_outputs`,
`test_numeric_group_key_uses_its_own_projection_ordinal`.

### M2. Promoted ORDER BY aliases bind in the wrong scope — high

**Location:** `sqlglot/optimizer/merge_subqueries.py:699–720`, `_merge_order`.

```sql
SELECT q.a FROM (SELECT a, b + 1 AS k FROM t ORDER BY k DESC) q LIMIT 1;
```

This returns `(2)`. The rewrite moves `ORDER BY k` into the outer query without
moving or expanding its defining projection, causing an unknown-column error.

```sql
SELECT -q.a AS k FROM (SELECT a, b AS k FROM t ORDER BY k DESC) q LIMIT 1;
```

Here the rewrite binds the moved key to outer `k = -a`, silently returning `(-1)`
instead of `(-2)`. ORDER BY aliases must be resolved against the inner projection
before moving the clause, or the subquery boundary must remain.

**Test:** `test_promoted_order_by_keeps_its_original_binding`.

### M3. Whole-row references are left pointing at a removed source — high

**Location:** `sqlglot/optimizer/merge_subqueries.py:427–490,581–585`,
`_mergeable` / `_merge_expressions`.

```sql
SELECT q FROM (SELECT a FROM t) q;
```

DuckDB returns STRUCT rows containing only field `a`. Qualification correctly models
this as `TableColumn(q)`. Merging removes source `q` but substitutes only ordinary
`scope.columns`, producing `SELECT q AS q FROM t AS t`, which fails to bind.
Whole-row references must block merging or be reconstructed with the exact inner
row shape; merely replacing `q` with `t` would incorrectly expose field `b` as well.

**Test:** `test_whole_row_reference_survives_merging`.

### M4. Repeated references duplicate volatile evaluation — high

**Location:** `sqlglot/optimizer/merge_subqueries.py:466–480,628–641`,
`_mergeable` / `_merge_expressions`.

```sql
SELECT q.r AS r1, q.r AS r2 FROM (SELECT RANDOM() AS r FROM t) q;
```

Each original output pair shares one random value. The rewrite is
`SELECT RANDOM() AS r1, RANDOM() AS r2 FROM t`, which evaluates two independent
draws. The mergeability scan blocks aggregates and set-returning functions but not
known volatile functions such as Rand. The same duplication occurs for a single-use
`WITH q AS MATERIALIZED (SELECT RANDOM() AS r FROM t)` CTE. Copy-budget limits bound
tree growth but do not establish that copying an expression is semantically safe.

**Test:** `test_repeated_volatile_value_is_not_reevaluated`.

## Passing coverage

The passing cases exercise alias expansion without collisions, correlated references,
basic USING joins, valid output ordinals, unknown/ambiguous-column errors, direct
qualification, pruning dependencies from filters/joins/order/limits, shared and recursive
CTEs, UNION ALL and BY NAME null padding, INTERSECT/EXCEPT multiplicities, GROUP BY ALL
keys, grouping-ordinal renumbering, aggregate placeholders, per-output reachability,
mutation journals, star preconditions, safe derived-table/CTE merges, source-name
collisions, operator precedence, null padding, merge barriers, isolation settings,
and copy budgets.
