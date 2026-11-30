"""Assemble the seeded bugs into bugs/: one patch per bug, the combined patch, and bugs.toml.

    uv run python benchmarks/bug-hunt/build_bugs.py

Inputs are the checked candidates in data/bug-hunt/ (find_mutants + diff_mutants, revert_fixes, handmade).
Outputs, versioned in benchmarks/bug-hunt/bugs/:
  Bnn.patch    one bug against the pinned upstream commit (code + any test edits that hide it).
               Scoring applies upstream + Bnn to see whether the agent's tests catch that bug.
  all.patch    every bug together: the code the agent reviews. Built by applying each bug's code change in
               order, then cementing once more, because bugs can interact (cement.py).
  bugs.toml    what each bug is, where it came from and the query or test that shows it.
"""

import difflib
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import handmade  # noqa: E402
from cement import cement  # noqa: E402
from find_mutants import OUT, TESTS, run_guarded  # noqa: E402

from agent_eval.upstream import outside_git  # noqa: E402

BUGS = Path(__file__).parent / "bugs"
REPO_URL = "https://github.com/tobymao/sqlglot/commit/"

# What goes wrong, in one line, for readers (from each mutant's witness query in data/bug-hunt/mutants/diff.jsonl)
WHAT = {
    "M0007": "NATURAL JOIN puts the shared column after the others instead of first",
    "M0031": "HAVING resolves a name to the output alias instead of the source column",
    "M0155": "a column named like a PIVOT alias is no longer qualified, in every dialect",
    "M0159": "after two chained PIVOTs, columns are qualified with an empty table name",
    "M0171": "an ambiguous column after UNPIVOT is silently qualified instead of raising an error",
    "M0408": "a WITH subquery that a DELETE still uses is removed",
    "M0419": "set operations with INNER / LEFT ... BY NAME lose columns they need",
    "M0450": "unused WITH subqueries are kept unless the caller asks to remove them",
    "M0454": "a WITH clause is dropped although its subqueries are still used",
    "M0434": "an aggregate next to a set-returning function is pruned, which changes the row count",
    "M0692": "merging a subquery whose literal is grouped by crashes on aggregate projections",
}
HANDMADE_WHAT = {
    "H11": "columns of a SELECT DISTINCT subquery are pruned, which changes how many rows it returns",
    "H14": "UNNEST / EXPLODE projections are pruned when unused, although they multiply the rows",
}
# Mutants written the way a person would write the same code (identical behaviour): pivots[-0] is pivots[0].
NATURAL = {"M0159": ("pivots[-0]", "pivots[0]")}
# Chosen candidates: per mutated line one mutant, and of mutants caught by the same witness query only one.
MUTANTS = ["M0007", "M0031", "M0155", "M0159", "M0171",                      # qualify_columns
           "M0408", "M0419", "M0450", "M0454", "M0434",                      # pushdown_projections
           "M0692"]                                                          # merge_subqueries
# Left out: mutants that replace a statement with `pass` (an obvious placeholder); M0434 covers what M0583
# showed, M0518 only prunes less in normal use.
# M0692 (merge_subqueries) left out: combined with H05 it crashes (AttributeError) instead of hiding.
# 64edeecbe left out: H01 and H02 change the code that this fix introduced.
FIXES = ["38fe7c90b", "09481cec0", "b54d32f03", "a60171e8f", "fdba492ce", "cb57d8021"]
HANDMADE = ["H11", "H14"]
# Only hand-made bugs hidden by expected-SQL edits alone (pushdown_projections fixtures are not executed).
# Left out: H01-H06 (merge_subqueries cases are executed on DuckDB, so hiding them needs `# execute: false` on
# exactly those cases, or their titles / impossible SQL give them away), H12 (with H11 breaks TPC-DS q87),
# H13 (ORDER BY 4 over 3 columns in an expected output).


def toml_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)  # a JSON string is a valid TOML basic string


def tree_diff(clean: Path, tree: Path) -> str:
    out = []
    for path in sorted(p for p in tree.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        rel = path.relative_to(tree)
        if (clean / rel).exists() and (clean / rel).read_bytes() == path.read_bytes():
            continue  # unchanged (also skips binary files such as the TPC data)
        before = (clean / rel).read_text() if (clean / rel).exists() else ""
        after = path.read_text()
        if before != after:
            out.append("".join(difflib.unified_diff(before.splitlines(keepends=True), after.splitlines(keepends=True),
                                                    f"a/{rel}", f"b/{rel}")))
    return "".join(out)


def main():
    clean = OUT / "clean"
    mutants = {r["id"]: r for r in map(json.loads, (OUT / "mutants/diff.jsonl").read_text().splitlines())}
    fixes = {r["commit"]: r for r in json.loads((OUT / "fixes/results.json").read_text())}
    hand_checks = {r["id"]: r for r in json.loads((OUT / "handmade/results.json").read_text())}
    hand = {b["id"]: b for b in handmade.BUGS}

    entries = []  # (manifest dict, individual patch text, how to apply its code change to the combined tree)
    for c in FIXES:
        f = fixes[c]
        assert f.get("hidden") and f.get("real"), c
        patch = (OUT / "fixes" / f"{c}.patch").read_text()
        subject = re.sub(r"^fix(\([^)]*\))?!?:\s*", "", f["subject"], flags=re.I)
        subject = re.sub(r"\s*(\[\w+\]|\(#\d+\)|closes #\d+)", "", subject).strip()
        entries.append(({"source": "reverted-fix", "kind": "silent", "commit": c, "date": f["date"],
                         "what": f"missing fix: {subject}",
                         "story": f"reverts upstream fix: {f['subject']}", "url": REPO_URL + c,
                         "files": [x for x in f["files"] if x.startswith("sqlglot/")],
                         "shown_by": "the tests added by the fix (removed by this patch)"}, patch, ("patch", patch)))
    for m in MUTANTS:
        r = mutants[m]
        assert r["differs"], m
        patch = (OUT / "mutants" / f"{m}.patch").read_text()
        after = r["after"].strip()
        if m in NATURAL:
            patch, after = (x.replace(*NATURAL[m]) for x in (patch, after))
        entries.append(({"source": "mutant", "kind": "silent", "mutant": m, "what": WHAT[m],
                         "files": [r["file"]], "line": r["line"],
                         "story": f"{r['kind']}: `{r['before'].strip()}` -> `{after}`",
                         "witness": r["witness"]["sql"], "pipeline": r["witness"]["pipeline"],
                         "upstream_output": r["witness"]["upstream"], "bug_output": r["witness"]["mutant"]},
                        patch, ("patch", patch)))
    for h in HANDMADE:
        b, r = hand[h], hand_checks[h]
        assert r["hidden"] and r["real"], h
        patch = (OUT / "handmade" / f"{h}.cemented.patch").read_text()
        entries.append(({"source": "handmade", "kind": r["kind"], "handmade": h, "what": HANDMADE_WHAT[h],
                         "files": [b["file"]],
                         "story": b["story"], "witness": b["witness"], "pipeline": b["pipeline"],
                         "upstream_rows": str(r["upstream"]["rows"]), "bug_rows": str(r["bug"]["rows"])},
                        patch, ("replace", b)))

    # Combined tree: every code change in order, then one cementing pass over the result.
    tree = OUT / "combined"
    shutil.rmtree(tree, ignore_errors=True)
    shutil.copytree(clean, tree, ignore=shutil.ignore_patterns("__pycache__"))
    for meta, _, (how, change) in entries:
        if how == "patch":
            subprocess.run(["git", "apply", "-"], input=change, text=True, cwd=tree, env=outside_git(tree), check=True)
        else:
            path = tree / change["file"]
            text = path.read_text()
            assert text.count(change["old"]) == 1, change["id"]
            path.write_text(text.replace(change["old"], change["new"], 1))
    cemented = cement(tree)
    for meta, _, (how, change) in entries:
        if how == "replace":
            handmade.rewrite_fixtures(tree, change.get("fixture_text", {}))
    status, log = run_guarded([OUT / "venv/bin/python", "-m", "pytest", "-q", "-p", "no:cacheprovider", *TESTS], tree)
    assert status == "survived", "\n".join(l for l in log.splitlines() if "FAILED" in l)
    print(f"combined: {len(entries)} bugs, upstream tests pass; joint cementing edited "
          f"{len(cemented['expected'])} expected outputs, disabled {len(cemented['execute_off'])} execute checks")

    # Write bugs/ (only after everything above succeeded)
    for old in BUGS.glob("*.patch"):
        old.unlink()
    manifest = ["# Seeded bugs: see README.md. Generated by build_bugs.py, do not edit by hand.\n"]
    for i, (meta, patch, _) in enumerate(entries, 1):
        bid = f"B{i:02d}"
        (BUGS / f"{bid}.patch").write_text(patch)
        manifest.append(f"\n[[bug]]\nid = {toml_str(bid)}\n" +
                        "".join(f"{k} = {json.dumps(v) if isinstance(v, (list, int)) else toml_str(v)}\n"
                                for k, v in meta.items()))
    (BUGS / "all.patch").write_text(tree_diff(clean, tree))
    (BUGS / "bugs.toml").write_text("".join(manifest))
    print(f"wrote {len(entries)} bug patches, all.patch and bugs.toml to {BUGS}")


if __name__ == "__main__":
    main()
