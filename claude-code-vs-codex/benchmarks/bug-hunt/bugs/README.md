# Seeded bugs

19 bugs in three sqlglot optimizer modules, as patches against the pinned upstream commit in
`../benchmark.toml`. Reproducible from this repo alone, without a fork:

    upstream clone at the pinned commit -> git archive (no .git) -> git apply all.patch   = what the agent reviews
    upstream clone at the pinned commit -> git archive (no .git) -> git apply Bnn.patch   = upstream + bug nn (scoring)

- `Bnn.patch`: one bug: its code change plus any test edits that hide it.
- `all.patch`: all bugs together. Built by applying every code change in order and hiding the result from
  upstream's tests once more, because bugs can interact.
- `bugs.toml`: what each bug is, where it came from and the query or test that shows it. Generated.

Rules every bug follows (1-3 checked by the scripts below, 4 by reading every patch):

1. The model cannot know the correct code by heart: the correct version was written after the models'
   training cutoff (`cutoff` in benchmark.toml). Mutants and hand-made bugs change only post-cutoff lines;
   reverted fixes undo a fix committed after the cutoff.
2. Hidden: upstream's optimizer and executor tests pass with the bug, alone and together with all others.
3. Real: some input behaves differently than upstream. Mutants: a query from sqlglot's fixtures gives a
   different optimizer output. Hand-made: a witness query returns different rows on DuckDB. Reverted fixes:
   the tests the fix added fail.
4. No giveaways: the code reads like code a person wrote (no `pass` placeholders, dead variables or odd
   spellings), and tests are only changed where a developer would change them: expected SQL in fixtures
   that are not executed. No comment, title or `# execute: false` marks a buggy case.

Sources (`source` in bugs.toml):

- `reverted-fix` (6): the inverse of a real upstream bug-fix commit; the tests it added are removed too.
- `mutant` (11): a one-token change that upstream's tests do not notice.
- `handmade` (2): a plausible developer mistake (missing case, forgotten type).

Kinds (`kind`): `silent` = no existing test notices it (17); `cemented` = existing fixture tests were changed
to expect the buggy output, the way a developer "updates the snapshots" after a change (2).

Scoring a run: the agent's tests run on clean upstream (they should pass) and on upstream + each single
bug. A bug is caught when some test that passes on upstream fails with that bug. Each run records the bugs
version (a hash of the patches) and is only scored against that same version.

Scripts (in `..`, outputs in `data/bug-hunt/`): `find_mutants.py` -> `diff_mutants.py` (with
`corpus_probe.py`), `revert_fixes.py`, `handmade.py` (with `witness_probe.py`, `cement.py`), then
`build_bugs.py` writes this folder.
