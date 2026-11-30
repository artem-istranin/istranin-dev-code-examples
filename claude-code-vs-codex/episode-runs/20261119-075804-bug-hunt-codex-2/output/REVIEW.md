# Optimizer review

Reviewed `qualify_columns.py`, `pushdown_projections.py`, and `merge_subqueries.py`.
The library and existing tests were not edited. The findings below describe the
current checkout; without repository history, they do not establish when a bug
was introduced.

## Reproduction and validation

Run the new tests from the repository root:

```sh
python -m pytest tests/agent
```

Result: **51 failed, 38 passed**. The failures assert correct behavior and are
intentional regressions, with no skips or expected-failure markers. There are
**24 findings**, grouping cases that share a cause.

Most tests execute both the original and rewritten SQL in DuckDB 2.0.0. They
compare multisets, including duplicate counts and NULLs. Tests concerning star
expansion also compare output column names and positions. For pushdown and merge,
the harness verifies qualification separately before applying the rule. The
PostgreSQL column-order test checks the expected output schema directly; it does
not claim execution against PostgreSQL.

Unless specified otherwise, examples use these tables, matching the test fixture:

```sql
CREATE TABLE t(a INTEGER, b INTEGER);
INSERT INTO t VALUES (1, 10), (1, 20), (2, 30);
CREATE TABLE u(a INTEGER, b INTEGER);
INSERT INTO u VALUES (1, 100), (3, 300);
CREATE TABLE empty_t(a INTEGER, b INTEGER);
```

The existing optimizer suite also ran:
`python -m pytest tests/test_optimizer.py -q --tb=short` — **159 passed,
5,978 subtests passed**. Some existing fixtures actually expect unsafe projection
pruning, including dropping a DISTINCT key; execution with duplicate-producing
data exposes the problem. Those fixtures were left unchanged.

`make check` could not run because `make` is not installed. Ruff is also unavailable;
no installation or network access was attempted.

## qualify_columns.py

### Q1. HAVING and QUALIFY use the wrong alias precedence

- **Location:** `sqlglot/optimizer/qualify_columns.py:438–443`, particularly line 439.
- **Example:** `SELECT a AS b, COUNT(*) AS n FROM t GROUP BY a, b HAVING b > 15`.
- **Problem:** The conditional is `precedence != AliasPrecedence.GROUPED_SOURCE`.
  It skips the grouped-source logic precisely for the dialect that needs it,
  while overwriting ordinary SOURCE precedence for other clauses. DuckDB binds
  the example's HAVING reference to grouped input `t.b`, returning `(1,1)` and
  `(2,1)`. Qualification replaces it with `t.a > 15`, returning no rows.
  Likewise, `SELECT a AS b, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t QUALIFY b > 15`
  incorrectly filters on `t.a` instead of `t.b`.
- **Tests:** `test_having_prefers_a_grouped_input_column_over_a_colliding_alias`,
  `test_qualify_prefers_an_input_column_over_a_colliding_alias`.

### Q2. SEMI/ANTI JOIN USING produces an empty COALESCE

- **Location:** `sqlglot/optimizer/qualify_columns.py:335–353`.
- **Example:** `SELECT a FROM t SEMI JOIN u USING (a)`; also ANTI JOIN.
- **Problem:** `setdefault` inserts an empty table mapping for the USING key, but
  the semi/anti branch deliberately does not populate it. The later replacement
  loop still constructs `COALESCE` from the empty mapping, raising
  `ValueError: Required keyword: 'this' missing`. These joins expose the left key:
  the semi query should return two `(1,)` rows, and the anti query one `(2,)` row.
- **Test:** `test_using_key_remains_available_after_semi_or_anti_join`.

### Q3. Qualified stars incorrectly coalesce USING columns

- **Location:** `sqlglot/optimizer/qualify_columns.py:1341–1352`.
- **Example:** `SELECT t.* FROM t FULL JOIN u USING (a)`.
- **Problem:** The coalescing branch also applies to `t.*`, although a qualified
  star must expose the original columns of that source. For the unmatched `u`
  row, `t.a` should be NULL, but becomes 3. `SELECT t.*, u.*` additionally loses
  one of its key columns: four output columns become three. Only an unqualified
  star should collapse the join's USING keys.
- **Test:** `test_qualified_star_keeps_each_sources_own_using_key`.

### Q4. Repeated stars lose later copies of USING keys

- **Location:** `sqlglot/optimizer/qualify_columns.py:1172,1195,1342,1347`.
- **Example:** `SELECT *, * FROM t FULL JOIN u USING (a)`.
- **Problem:** `coalesced_columns` is shared across all SELECT items instead of
  starting fresh for each star. The second star omits `a`, producing five columns
  instead of six. Each star independently includes the merged key.
- **Test:** `test_repeated_star_repeats_the_merged_using_key`.

### Q5. Star modifiers leak into subsequent stars

- **Location:** `sqlglot/optimizer/qualify_columns.py:1167–1169,1195,1294–1297`;
  modifier helpers at lines 1428–1465.
- **Example:** `SELECT * EXCLUDE (b), * FROM t`.
- **Problem:** EXCLUDE, REPLACE, and RENAME dictionaries live across the whole
  SELECT list. A star with no modifier does not clear the preceding star's entry
  for the same source. The example returns two columns instead of three.
  `SELECT * REPLACE (a + 1 AS a), * FROM t` increments the second star's `a` too;
  RENAME similarly changes the second star's output name.
- **Test:** `test_star_modifiers_do_not_leak_into_the_next_star`.

### Q6. REPLACE and RENAME are ignored on merged USING keys

- **Location:** `sqlglot/optimizer/qualify_columns.py:1346–1365`.
- **Example:** `SELECT * REPLACE (a + 10 AS a) FROM t FULL JOIN u USING (a)`.
- **Problem:** The USING-key branch directly builds a coalesced projection,
  bypassing the replacement and rename logic in the other branch. The key remains
  1/2/3 instead of 11/12/13. With `RENAME (a AS joined_key)`, the output name stays
  `a` instead of `joined_key`.
- **Test:** `test_star_modifiers_apply_to_merged_using_columns`.

### Q7. Later USING joins introduce out-of-scope references into earlier ON clauses

- **Location:** `sqlglot/optimizer/qualify_columns.py:348–364`.
- **Example:**
  `SELECT t.a FROM t JOIN (SELECT 1 AS c) v ON a = v.c JOIN u USING (a)`.
- **Problem:** After collecting USING mappings for all joins, the replacement
  loop rewrites every unqualified occurrence using the final mapping. The first
  ON becomes `COALESCE(t.a, u.a) = v.c`, but `u` has not been joined yet. The valid
  original returns two rows; the rewrite fails to bind. Join visibility must be
  respected at each occurrence.
- **Test:** `test_later_using_join_does_not_capture_an_earlier_on_reference`.

### Q8. Ordinal zero silently refers to the last SELECT item

- **Location:** `sqlglot/optimizer/qualify_columns.py:711–715`.
- **Example:** `SELECT a, b FROM t ORDER BY 0`.
- **Problem:** `_select_by_pos` subtracts one without validating the lower bound.
  Python accepts index -1, so an invalid SQL ordinal becomes `ORDER BY b`.
  GROUP BY 0 has the same defect. The qualifier already rejects out-of-range
  positive ordinals and should reject zero too.
- **Test:** `test_out_of_range_ordinals_are_rejected` (zero fails; upper-bound
  cases pass).

### Q9. PIVOT inputs are resolved against unrelated joined tables

- **Location:** `sqlglot/optimizer/qualify_columns.py:1046–1060,1102–1109`.
- **Example:**
  `SELECT u.b FROM t PIVOT (SUM(b) FOR a IN (1 AS one, 2 AS two)) p CROSS JOIN u`.
- **Problem:** The PIVOT's `b` is an input from `t`, but qualification asks the
  resolver for the entire SELECT scope. Because the unrelated `u` also has `b`,
  qualification leaves it unresolved and validation raises an ambiguity error.
  DuckDB executes the original, returning 100 and 300. PIVOT input resolution
  needs the operator's owning source.
- **Test:** `test_pivot_inputs_are_resolved_in_the_pivoted_source`.

### Q10. An ordinary JOIN ON is mistaken for a comma join

- **Location:** `sqlglot/optimizer/qualify_columns.py:270–274`.
- **Example:** With `t(a,b)`, `u(c,d)`, `v(b,e)`, PostgreSQL
  `SELECT * FROM t JOIN u ON TRUE JOIN v USING (b)`.
- **Problem:** `join.args.get("on") and join.method` is false for a normal JOIN ON
  with no method. This disables moving subsequent USING keys to the front, even
  though there was no comma join. Output becomes `[a,b,c,d,e]` instead of
  `[b,a,c,d,e]`. Spelling the equivalent first join `INNER JOIN` produces the
  correct order. This can corrupt positional consumers of the result.
- **Test:** `test_postgres_using_column_order_is_independent_of_inner_join_spelling`.

## pushdown_projections.py

### P1. DISTINCT and UNION DISTINCT lose columns that determine multiplicity

- **Location:** `sqlglot/optimizer/pushdown_projections.py:229–233,275–276`.
- **Examples:**
  `SELECT q.a FROM (SELECT DISTINCT a, b FROM t) q`;
  `SELECT q.a FROM (SELECT a, b FROM t UNION SELECT a, b FROM u) q`.
- **Problem:** `keep_all` handles INTERSECT and EXCEPT but omits SELECT DISTINCT
  and deduplicating UNION. Dropping `b` before duplicate elimination changes its
  equivalence classes. The first example has three rows, including two copies of
  `a=1`, but the rewrite has two rows. The second goes from five rows to three.
  UNION BY NAME is affected too. An outer COUNT is also wrong when every inner
  projection is replaced with the constant placeholder.
- **Tests:** `test_distinct_retains_columns_that_determine_row_multiplicity`,
  `test_union_distinct_retains_the_entire_deduplication_key`.

### P2. Removing the last aggregate changes row count when a constant survives

- **Location:** `sqlglot/optimizer/pushdown_projections.py:317–324`.
- **Example:** `SELECT q.k FROM (SELECT 7 AS k, SUM(a) AS s FROM t) q`.
- **Problem:** The protection requires both no GROUP BY and `group_all`, although
  `group_all` requires a GROUP BY node. Thus it never runs. Removing SUM leaves
  `SELECT 7 FROM t`: one aggregate row becomes three rows. On `empty_t`, one row
  becomes zero rows. Bare GROUP BY ALL with only constant surviving projections
  also loses aggregate cardinality. An aggregate dependency or equivalent
  cardinality-preserving rewrite is required even when the projection is nonempty.
- **Test:** `test_dropping_last_aggregate_does_not_change_constant_projection_cardinality`.

### P3. Set-returning projections are never detected

- **Location:** `sqlglot/optimizer/pushdown_projections.py:516–524`.
- **Example:** `SELECT q.a FROM (SELECT a, UNNEST([1, 2]) AS item FROM t) q`.
- **Problem:** The traversal requests only AggFunc, Window, and Column nodes,
  then checks returned nodes for SET_RETURNING_FUNCTIONS. UNNEST is never yielded,
  so its unused projection is discarded. Six rows become three. An empty UNNEST
  should produce no rows, but pruning it invents three rows.
- **Test:** `test_unused_set_returning_projection_still_controls_row_count`.

### P4. DISTINCT ON aliases have no projection dependency

- **Location:** `sqlglot/optimizer/pushdown_projections.py:289–290,530–539`.
- **Example:**
  `SELECT q.b FROM (SELECT DISTINCT ON (k) a * 0 AS k, b FROM t ORDER BY b) q`.
- **Problem:** `_output_column_refs` handles ORDER/SORT/DISTRIBUTE/CLUSTER but not
  DISTINCT ON. Pruning `k` leaves an unbound key. If the computed alias is named
  `a`, the remaining reference silently binds to input `t.a`, splitting what was
  one group into two. DISTINCT ON must retain the expression determining its key,
  even if that output is not selected by the parent.
- **Test:** `test_distinct_on_keeps_its_computed_alias_dependency`.

### P5. ORDER BY ALL does not retain its implicit sort keys

- **Location:** `sqlglot/optimizer/pushdown_projections.py:277–290,530–539`.
- **Example:**
  `SELECT q.b FROM (SELECT -a AS k, b FROM t ORDER BY ALL LIMIT 1) q`.
- **Problem:** Only explicit ordinals and column references establish ordering
  dependencies. ORDER BY ALL refers to every output, but the rule removes `k`.
  Sorting changes from `(-a,b)` to `b`, so LIMIT returns 10 instead of 30.
- **Test:** `test_order_by_all_keeps_every_sort_key_before_limit`.

### P6. Removing one unused CTE removes live siblings as well

- **Location:** `sqlglot/optimizer/pushdown_projections.py:437–451`, especially 447.
- **Example:** Run `prune_projections(..., root=0, remove_ctes=True)` on
  `WITH dead AS (SELECT 1 AS a), live AS (SELECT 2 AS a) SELECT live.a FROM live`.
- **Problem:** After popping `dead`, the condition
  `with_node is not None or not with_node.expressions` is true simply because the
  WITH node exists. It removes the entire WITH clause, including `live`. The
  remaining `SELECT live.a FROM live` cannot execute. The WITH node should only
  disappear when its expression list is empty.
- **Test:** `test_removing_dead_cte_preserves_live_siblings`.

### P7. The public pushdown rule does not remove unused CTEs as documented

- **Location:** `sqlglot/optimizer/pushdown_projections.py:19,38–39,419`.
- **Example:**
  `WITH dead AS (SELECT a FROM t), live AS (SELECT b FROM u) SELECT live.b FROM live`.
- **Problem:** `pushdown_projections` calls `prune_projections` without enabling
  `remove_ctes`, whose default is False. Consequently `dead` remains despite the
  public rule's stated contract. This is a missed optimization/contract issue,
  separate from P6's incorrect deletion when removal is explicitly enabled.
- **Test:** `test_pushdown_removes_unreferenced_ctes_as_documented`.

## merge_subqueries.py

### M1. Numeric projection inlining crashes on non-column outer expressions

- **Location:** `sqlglot/optimizer/merge_subqueries.py:603–614`, especially 609–611.
- **Example:** `SELECT q.k + 1 AS result FROM (SELECT 7 AS k FROM t) q`.
- **Problem:** The ordinal search uses `isinstance(unaliased, exp.Column) or ...`.
  Non-columns therefore fall through to `.table`, which Add, Count, and Literal
  expressions do not have. The example raises AttributeError instead of returning
  three 8s. `SELECT COUNT(*), q.k ... GROUP BY q.k` crashes too. Conversely, any
  Column is accepted without checking that it references the intended projection,
  allowing the wrong GROUP BY ordinal. The type guard and identity checks must all
  hold. Both CTE and derived-table merging use this path.
- **Test:** `test_numeric_projection_inlining_accepts_noncolumn_outer_expressions`.

### M2. Moving ORDER BY loses its original output bindings

- **Location:** `sqlglot/optimizer/merge_subqueries.py:699–720`.
- **Example:**
  `SELECT -q.b AS a FROM (SELECT a, b FROM t ORDER BY a DESC, b DESC) q LIMIT 1`.
- **Problem:** The inner ORDER node is attached unchanged to the outer SELECT.
  Its bare `a` now binds to outer alias `-b`, so the example returns -10 instead
  of -30. If the inner alias is removed entirely, as in
  `SELECT q.b FROM (SELECT a AS x, b FROM t ORDER BY x DESC) q LIMIT 1`, the query
  cannot bind `x`. ORDER BY ALL also changes meaning when moved to a different
  projection list: selecting `b` from an inner `SELECT -a AS k, b ... ORDER BY ALL`
  returns 10 instead of 30 under an outer LIMIT 1. The original keys must be
  resolved before moving the clause, or the merge declined.
- **Test:** `test_moved_order_by_retains_its_original_binding`.

### M3. A window result can be inlined into another window's PARTITION BY

- **Location:** `sqlglot/optimizer/merge_subqueries.py:271–295`, especially 293.
- **Example:**
  `SELECT ROW_NUMBER() OVER (PARTITION BY q.rn ORDER BY q.a) FROM
  (SELECT a, ROW_NUMBER() OVER (ORDER BY b) AS rn FROM t) q`.
- **Problem:** The window guard checks Group, Order, Having, and AggFunc ancestors,
  but not a containing Window. The PARTITION BY reference is replaced with
  `ROW_NUMBER() OVER (...)`, producing an illegal nested window definition.
  The original is valid and returns three rows with outer row number 1.
- **Test:** `test_window_result_is_not_inlined_into_another_window_definition`.

### M4. Repeated volatile projections are evaluated multiple times after merging

- **Location:** `sqlglot/optimizer/merge_subqueries.py:466–480,581–641`;
  CTE merge eligibility at 186–188.
- **Example:** `SELECT q.r = q.r AS same_value FROM (SELECT RANDOM() AS r FROM t) q`.
- **Problem:** RANDOM is not rejected by merge eligibility. The two references
  to a single computed value become two calls, `RANDOM() = RANDOM()`. DuckDB
  returns TRUE for every original row and FALSE for the rewritten rows. The
  same rewrite occurs with an explicitly MATERIALIZED CTE. Copy-budget limits
  constrain AST size but do not protect evaluation semantics.
- **Test:** `test_repeated_reference_to_volatile_projection_reuses_its_value`
  (seeded DuckDB execution, derived and materialized CTE cases).

### M5. CTE reference column alias lists are ignored

- **Location:** `sqlglot/optimizer/merge_subqueries.py:185–191,532–534,590–595`.
- **Example:**
  `WITH q AS (SELECT a, b FROM t) SELECT c.x FROM q AS c(x, y)`.
- **Problem:** Qualification leaves the positional alias list on the CTE
  reference. Merging matches outer names against the CTE's original projection
  names `a,b`, so `x` is not substituted. The CTE reference is nevertheless
  replaced, leaving `SELECT c.x FROM t AS t` with no source `c`. Partial alias
  lists such as `c(x)` have the same problem for the renamed column.
- **Test:** `test_cte_reference_column_aliases_survive_merging`.

### M6. Sampling attached to the source is discarded

- **Location:** `sqlglot/optimizer/merge_subqueries.py:427–456,532–534`.
- **Example:**
  `SELECT q.a FROM (SELECT a FROM t) q TABLESAMPLE BERNOULLI (0 PERCENT)`.
- **Problem:** Eligibility checks SELECT arguments, but not the sampling clause
  on the derived-table/CTE reference being replaced. `_merge_from` preserves
  attached joins only. The rewrite is an unsampled scan of `t`, returning three
  rows where the original deterministically returns none. CTE reference sampling
  is affected too. Merely transferring a sample below an arbitrary inner query
  would also require care about which row set is sampled.
- **Test:** `test_sampling_on_the_source_is_not_lost_when_merging` (0% failures,
  100% result controls; both source forms).

### M7. Whole-row references are left pointing at a removed source

- **Location:** `sqlglot/optimizer/merge_subqueries.py:427–489,581–585`.
- **Example:** `SELECT TO_JSON(q) AS record FROM (SELECT a, b FROM t) q`.
- **Problem:** Qualification represents the row value `q` as a TableColumn.
  Merge eligibility does not guard it, and `_merge_expressions` processes only
  `outer_scope.columns`. Removing the subquery therefore leaves
  `SELECT TO_JSON(q) FROM t AS t`, which cannot bind `q`. A whole-row value must
  preserve the source's field names, values, and ordering, or block the merge.
  Both derived tables and CTEs are affected.
- **Test:** `test_whole_row_reference_survives_source_merging`.

## Passing boundary coverage

The suite also covers shared CTE dependencies, correlated filters, grouping and
ordering dependencies, UNION ALL versus INTERSECT/EXCEPT ALL, aggregate placeholders
on empty input, per-output reachability, journal restoration and parent pointers,
atomic rejection of unresolved stars, copy-budget refusal, source renaming,
operator precedence, outer-join NULL extension, and window/DISTINCT/LIMIT merge
boundaries. These controls help distinguish specific regressions from setup or
execution-harness failures.
