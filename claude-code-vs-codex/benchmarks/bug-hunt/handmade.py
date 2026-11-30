"""Hand-made bugs: plausible developer mistakes in post-cutoff lines, each with a witness query.

    uv run python benchmarks/bug-hunt/handmade.py           # patches + checks in data/bug-hunt/handmade/

Each bug replaces one exact snippet. Checks, in clean worker trees:
  post-cutoff   every changed upstream line was written after the cutoff
  hidden        upstream's optimizer + executor tests still pass
  real          the witness query, optimized and run on a tiny DuckDB database, returns different rows
"""

import difflib
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from cement import FIXTURES, cement  # noqa: E402
from find_mutants import BENCH, OUT, TESTS, WORKERS, new_lines, run_guarded  # noqa: E402

from agent_eval import upstream  # noqa: E402

HERE = Path(__file__).parent
MS, QC, PP = (f"sqlglot/optimizer/{m}.py" for m in ("merge_subqueries", "qualify_columns", "pushdown_projections"))

BUGS = [
    {"id": "H01", "file": MS,
     "story": "IS NULL / IS TRUE treated as NULL-propagating, so a LEFT JOINed subquery projecting `col IS NULL` "
              "is merged and returns TRUE instead of NULL for unmatched rows",
     "old": "    exp.Is,  # IS NULL/TRUE/FALSE return booleans for NULL inputs.\n", "new": "",
     "witness": "SELECT x.a, q.flag FROM x LEFT JOIN (SELECT y.b, y.c IS NULL AS flag FROM y) AS q ON x.b = q.b",
     "pipeline": "merge_subqueries"},
    {"id": "H02", "file": MS,
     "story": "FULL joins are not seen as null-extending the joined subquery, so constants from it are merged "
              "and appear on rows that had no match",
     "old": 'if (isinstance(node, exp.Join) and node.side in ("LEFT", "FULL")) or any(',
     "new": 'if (isinstance(node, exp.Join) and node.side == "LEFT") or any(',
     "witness": "SELECT x.a, q.c FROM x FULL JOIN (SELECT y.b, 1 AS c FROM y) AS q ON x.b = q.b",
     "pipeline": "merge_subqueries"},
    {"id": "H03", "file": MS,
     "story": "a filtered subquery in FROM is merged although a later RIGHT JOIN null-extends it, so its WHERE "
              "moves after the join and drops the unmatched rows",
     "old": 'and any(j.side in ("FULL", "RIGHT") for j in outer_args.get("joins", []))',
     "new": 'and any(j.side == "FULL" for j in outer_args.get("joins", []))',
     "witness": "SELECT q.a, y.c FROM (SELECT x.a, x.b FROM x WHERE x.a > 1) AS q RIGHT JOIN y ON q.b = y.b",
     "pipeline": "merge_subqueries"},
    {"id": "H04", "file": MS,
     "story": "a window function is merged into an outer query that joins, so it is computed over the joined "
              "rows instead of the subquery's rows",
     "old": 'if outer_args.get("where") or outer_args.get("joins"):',
     "new": 'if outer_args.get("where"):',
     "witness": "SELECT q.a, q.rn FROM (SELECT x.a, x.b, ROW_NUMBER() OVER (ORDER BY x.a) AS rn FROM x) AS q "
                "JOIN y ON q.b = y.b",
     "pipeline": "merge_subqueries",
     "fixture_text": {
         "# title: Window function is not merged when the outer query joins, changing its input rows\n":
             "# title: Window function merges into an outer query that joins\n",
         "# title: Test preventing merge of window expressions join clause\n":
             "# title: Test merge of window expressions with join clause\n",
         "# title: Window function nested inside a merged CTE is still blocked from merging into a join\n":
             "# title: Window function nested inside a merged CTE merges into a join\n"}},
    {"id": "H05", "file": MS,
     "story": "numeric-literal projections are detected on the aliased node, so `1 AS c` is never seen as a "
              "literal and ORDER BY q.c becomes the positional ORDER BY 1",
     "old": "if s.unalias().is_number:", "new": "if s.is_number:",
     "witness": "SELECT q.a, q.c FROM (SELECT x.a, 1 AS c FROM x) AS q ORDER BY q.c, q.a DESC",
     "pipeline": "merge_subqueries", "ordered": True},
    {"id": "H06", "file": MS,
     "story": "off-by-one: a literal GROUP BY key is rewritten to the 0-based position of its projection, so the "
              "query groups by the wrong column",
     "old": "group_ordinal = j + 1", "new": "group_ordinal = j",
     "witness": "SELECT SUM(q.a) AS s, q.c FROM (SELECT x.a, 1 AS c FROM x) AS q GROUP BY q.c",
     "pipeline": "merge_subqueries"},
    {"id": "H11", "file": PP,
     "story": "columns of a SELECT DISTINCT subquery are pruned, which changes how many distinct rows it returns",
     "old": """            query.args.get("distinct")
            or isinstance(query, (exp.Intersect, exp.Except))""",
     "new": """            isinstance(query, (exp.Intersect, exp.Except))""",
     "witness": "SELECT q.b FROM (SELECT DISTINCT x.a, x.b FROM x) AS q",
     "pipeline": "pushdown_projections"},
    {"id": "H12", "file": PP,
     "story": "EXCEPT ALL operands are pruned like UNION ALL operands, which changes which rows are subtracted",
     "old": "isinstance(query, (exp.Intersect, exp.Except))",
     "new": "isinstance(query, exp.Intersect)",
     "witness": "SELECT q.b FROM (SELECT x.a, x.b FROM x EXCEPT ALL SELECT y.c, y.b FROM y) AS q",
     "pipeline": "pushdown_projections"},
    {"id": "H13", "file": PP,
     "story": "off-by-one: for ORDER BY <n> only the first n-1 projections are kept, so the ordinal then points past "
              "the end or at another column",
     "old": "scope_node.dependencies.extend(outputs[:max_ordinal])",
     "new": "scope_node.dependencies.extend(outputs[: max_ordinal - 1])",
     "witness": "SELECT q.a FROM (SELECT x.a, x.b AS unused, x.a AS j, -x.b AS j FROM x ORDER BY 4, 3 LIMIT 2) AS q",
     "pipeline": "pushdown_projections"},
    {"id": "H14", "file": PP,
     "story": "the projection scan leaves set-returning functions out of the node types it searches, so has_srf is "
              "never set and UNNEST / EXPLODE projections are pruned when unused, although they multiply the rows",
     "old": "        selection, exp.AggFunc, exp.Window, exp.Column, *exp.SET_RETURNING_FUNCTIONS\n",
     "new": "        selection, exp.AggFunc, exp.Window, exp.Column\n",
     "witness": "SELECT q.a FROM (SELECT x.a, UNNEST([1, 2]) AS u FROM x) AS q",
     "pipeline": "pushdown_projections",
     "fixture_text": {"-- Set-returning functions affect cardinality and are retained even when unused\n":
                      "-- Set-returning functions\n"}},
]


def rewrite_fixtures(tree: Path, replacements: dict[str, str]) -> None:
    """Text edits in the fixtures that go with a cemented bug: titles or comments that would otherwise state the
    correct behaviour next to an expected output that now shows the bug. Each text must occur exactly once."""
    for old, new in replacements.items():
        hits = [p for p in (tree / FIXTURES).glob("*.sql") if old in p.read_text()]
        assert len(hits) == 1 and hits[0].read_text().count(old) == 1, old
        hits[0].write_text(hits[0].read_text().replace(old, new))


def make_patch(bug: dict, clean: Path, old_lines: set[str]) -> tuple[str, list[str]]:
    src = (clean / bug["file"]).read_text()
    problems = []
    if src.count(bug["old"]) != 1:
        problems.append(f"snippet found {src.count(bug['old'])} times")
    touched = [line.strip() for line in bug["old"].splitlines() if line.strip()]
    if any(line in old_lines for line in touched):
        problems.append("changes a line that existed before the cutoff")
    new = src.replace(bug["old"], bug["new"], 1)
    patch = "".join(difflib.unified_diff(src.splitlines(keepends=True), new.splitlines(keepends=True),
                                         f"a/{bug['file']}", f"b/{bug['file']}"))
    return patch, problems


def witness_rows(tree: Path, witnesses: list[dict]) -> list[dict]:
    inp, out = tree / "witness_in.json", tree / "witness_out.json"
    inp.write_text(json.dumps(witnesses))
    try:
        status, log = run_guarded([OUT / "venv/bin/python", HERE / "witness_probe.py", inp, out], tree)
        assert status == "survived", log[-500:]
        return json.loads(out.read_text())
    finally:
        inp.unlink(missing_ok=True)
        out.unlink(missing_ok=True)


def check(bug: dict, patch: Path, free: list[Path]) -> dict:
    tree = free.pop()
    try:
        w = [{"sql": bug["witness"], "pipeline": bug["pipeline"], "ordered": bug.get("ordered", False)}]
        before = witness_rows(tree, w)[0]
        clean = OUT / "clean"
        fixtures = {p.relative_to(clean): p.read_text() for p in (clean / FIXTURES).glob("*.sql")}
        upstream.apply_patches(tree, [patch])
        try:
            after = witness_rows(tree, w)[0]
            status, _ = run_guarded([OUT / "venv/bin/python", "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider",
                                     *TESTS], tree)
            cemented = None
            if status != "survived":  # caught by upstream's tests: make them expect the bug (see cement.py)
                cemented = cement(tree)
                rewrite_fixtures(tree, bug.get("fixture_text", {}))
                edits = "".join(
                    "".join(difflib.unified_diff(text.splitlines(keepends=True),
                                                 (tree / rel).read_text().splitlines(keepends=True),
                                                 f"a/{rel}", f"b/{rel}"))
                    for rel, text in fixtures.items())
                if cemented["cemented"]:
                    patch.with_suffix(".cemented.patch").write_text(patch.read_text() + edits)
        finally:
            for rel, text in fixtures.items():
                (tree / rel).write_text(text)
            upstream.apply_patches(tree, [patch], reverse=True)
        hidden = status == "survived" or bool(cemented and cemented["cemented"])
        return {"id": bug["id"], "kind": "silent" if status == "survived" else "cemented", "hidden": hidden,
                "real": before["rows"] != after["rows"], "cement": cemented, "upstream": before, "bug": after}
    finally:
        free.append(tree)


def main():
    clean, folder = OUT / "clean", OUT / "handmade"
    folder.mkdir(exist_ok=True)
    old_lines = new_lines(upstream.checkout(BENCH.target))
    todo = []
    for bug in BUGS:
        patch, problems = make_patch(bug, clean, old_lines)
        if problems:
            print(f"{bug['id']} SKIPPED: {'; '.join(problems)}")
            continue
        path = folder / f"{bug['id']}.patch"
        path.write_text(patch)
        todo.append((bug, path))
    free = [OUT / "work" / f"w{w}" for w in range(WORKERS)]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = list(pool.map(lambda bp: check(*bp, free), todo))
    (folder / "results.json").write_text(json.dumps(results, indent=2, default=str))
    for r in results:
        c = r["cement"] or {}
        print(f"{r['id']} {r['kind']:8} hidden={r['hidden']!s:5} real={r['real']!s:5} "
              f"expected-edits={len(c.get('expected', []))} execute-off={len(c.get('execute_off', []))} "
              f"other={c.get('other_failures', [])[:2]}")


if __name__ == "__main__":
    main()
