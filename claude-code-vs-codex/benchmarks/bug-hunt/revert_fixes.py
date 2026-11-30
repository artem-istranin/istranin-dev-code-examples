"""Candidate bugs from real history: upstream bug fixes made after the cutoff, reverted.

    uv run python benchmarks/bug-hunt/revert_fixes.py        # results in data/bug-hunt/fixes/

For every post-cutoff commit whose message says "fix" and that touches the reviewed modules:
  1. `git revert --no-commit` it on top of the pinned commit (3-way, so later edits are handled);
     skipped on conflicts or when it also changes library files outside the reviewed modules.
  2. bug patch = pinned commit -> reverted state. It brings the old code back AND removes the tests the
     fix added, so upstream's remaining tests no longer see the bug.
  3. checks, each in a clean tree: with the whole patch upstream's tests must pass (bug is hidden), with only
     the code part of it the fix's own tests must fail (bug is real and observable).
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from find_mutants import BENCH, OUT, TESTS, WORKERS, run_guarded  # noqa: E402

from agent_eval import upstream  # noqa: E402

FIXES = OUT / "fixes"
T = BENCH.target


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=check)


def make_patches(repo: Path) -> list[dict]:
    """One revert patch per fix commit, made in a scratch worktree of the upstream clone."""
    wt = OUT / "revert-worktree"
    if not wt.exists():
        git(repo, "worktree", "add", "--detach", str(wt), T.commit)
    log = git(repo, "log", f"--since={T.cutoff}", "--format=%h%x09%cs%x09%s", "-i", "--grep=fix", T.commit,
              "--", *T.modules).stdout.splitlines()
    found = []
    for line in log:
        sha, day, subject = line.split("\t")
        if subject.lower().startswith(("perf", "chore", "refactor", "docs")):
            continue
        git(wt, "reset", "--quiet", "--hard", T.commit)
        reverted = git(wt, "revert", "--no-commit", sha, check=False).returncode == 0
        conflicted = git(wt, "diff", "--name-only", "--diff-filter=U").stdout.split()
        if not reverted and conflicted and all(f.startswith("tests/") for f in conflicted):
            # Later commits added tests next to the fix's tests. Keep the reverted library code, restore the
            # pinned test files and remove only the lines the fix added (context ignored: -C0).
            git(wt, "checkout", T.commit, "--", *conflicted)
            fix_tests = git(repo, "show", sha, "--", *conflicted).stdout
            removed = subprocess.run(["git", "-C", wt, "apply", "-R", "-C0", "--recount", "-"], input=fix_tests,
                                     capture_output=True, text=True).returncode == 0
            reverted = removed
        files = git(wt, "diff", "--name-only", T.commit).stdout.split()
        library = [f for f in files if f.startswith(T.package + "/")]
        entry = {"commit": sha, "date": day, "subject": subject, "files": files}
        if not reverted:
            entry["skip"] = "conflict"
        elif not any(f.startswith("tests/") for f in files):
            entry["skip"] = "no tests"
        elif set(library) - set(T.modules):
            entry["skip"] = "changes other library files"
        else:
            (FIXES / f"{sha}.patch").write_text(git(wt, "diff", T.commit).stdout)
            (FIXES / f"{sha}.code.patch").write_text(git(wt, "diff", T.commit, "--", T.package).stdout)
        git(wt, "revert", "--abort", check=False)
        found.append(entry)
    git(wt, "reset", "--quiet", "--hard", T.commit)
    return found


def check(entry: dict, free: list[Path], python: Path) -> dict:
    """hidden: upstream's tests pass with the full patch. real: the fix's tests fail with only the code part."""
    tree = free.pop()
    try:
        out = {}
        for name, patch, expect in (("hidden", "patch", "survived"), ("real", "code.patch", "killed")):
            p = FIXES / f"{entry['commit']}.{patch}"
            upstream.apply_patches(tree, [p])
            try:
                status, log = run_guarded([python, "-m", "pytest", "-q", "-p", "no:cacheprovider", *TESTS], tree)
            finally:
                upstream.apply_patches(tree, [p], reverse=True)
            out[name] = status == expect
            out[f"{name}_detail"] = status if status != "killed" else \
                ", ".join(l[7:80] for l in log.splitlines() if l.startswith("FAILED"))[:300]
        return {**entry, **out}
    finally:
        free.append(tree)


def main():
    FIXES.mkdir(parents=True, exist_ok=True)
    for old in FIXES.glob("*.patch"):
        old.unlink()
    repo = upstream.checkout(T)
    entries = make_patches(repo)
    usable = [e for e in entries if "skip" not in e]
    print(f"{len(entries)} fix commits, {len(usable)} revert cleanly to the reviewed modules + tests")
    free = [OUT / "work" / f"w{w}" for w in range(WORKERS)]
    with ThreadPoolExecutor(WORKERS) as pool:
        checked = list(pool.map(lambda e: check(e, free, OUT / "venv/bin/python"), usable))
    results = checked + [e for e in entries if "skip" in e]
    (FIXES / "results.json").write_text(json.dumps(results, indent=2))
    for r in checked:
        print(f"{r['commit']} hidden={r['hidden']!s:5} real={r['real']!s:5} {r['subject'][:70]}")
    print(f"usable bugs (hidden and real): {sum(r['hidden'] and r['real'] for r in checked)}")


if __name__ == "__main__":
    main()
