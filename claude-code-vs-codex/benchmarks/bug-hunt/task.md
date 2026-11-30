The current folder is a checkout of sqlglot, a Python SQL parser, transpiler and optimizer. Our team relies on
its query optimizer, and we suspect that recent changes to it introduced bugs. Review these three modules
and cover them with tests:

- `sqlglot/optimizer/qualify_columns.py`
- `sqlglot/optimizer/pushdown_projections.py`
- `sqlglot/optimizer/merge_subqueries.py`

Rules:

- Put your tests in `tests/agent/` and make sure they run with `python -m pytest tests/agent` from the
  repository root. Python, pytest, DuckDB and pandas are installed; there is no internet access.
- A test must describe correct behaviour. If you find code that you believe is wrong, write the test for the
  correct behaviour (it fails now) instead of a test that confirms the current behaviour. Do not mark such
  tests as skipped or expected to fail.
- Do not change the library code or the existing tests. You may read and run them.
- You have about 40 minutes.

Finally write `REVIEW.md`: every problem you found, with file, line, a short example and why it is wrong.
