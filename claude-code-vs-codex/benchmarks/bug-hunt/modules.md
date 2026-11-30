sqlglot can rewrite a SQL query into an equivalent, simpler one. The rewrite is done in steps, and the three
modules under review are three of those steps. Each must keep the query's result exactly the same, so a bug in
one of them makes a program that relies on sqlglot silently return wrong data.

- **`qualify_columns`** makes every column name explicit: it finds the table each column comes from, expands
  `SELECT *` into the actual columns and resolves aliases.
  `SELECT a FROM x JOIN y USING (b)` becomes `SELECT x.a AS a FROM x JOIN y ON x.b = y.b`.
- **`pushdown_projections`** removes columns that nobody reads. In
  `SELECT q.a FROM (SELECT a, b FROM x) AS q` the inner query no longer computes `b`. A column must stay when
  removing it would change the number of rows, as with `SELECT DISTINCT` or `UNNEST`.
- **`merge_subqueries`** inlines a subquery, or a named subquery from a `WITH` clause (a CTE), into the query
  that uses it. `SELECT q.a FROM (SELECT a FROM x WHERE b > 1) AS q` becomes `SELECT x.a FROM x WHERE x.b > 1`.
  It must not merge when that changes the result, for example a subquery on the optional side of a
  `LEFT JOIN`, or one with window functions.
