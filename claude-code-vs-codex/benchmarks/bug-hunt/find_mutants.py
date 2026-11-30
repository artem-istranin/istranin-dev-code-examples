"""Candidate bugs: small mutations of post-cutoff lines that upstream's own tests do not notice.

    uv run python benchmarks/bug-hunt/find_mutants.py            # resumable; results in data/bug-hunt/mutants/

For every reviewed module, each line that exists nowhere in the library before the cutoff gets mutants:
  - operator / keyword swaps:  <  <=   ==  !=   and  or   True  False   any  all   is  is not   ...
  - statement removal:         a one-line statement replaced by `pass`
Each mutant is run against upstream's optimizer + executor tests (stop at first failure). A mutant that
survives is a candidate bug; it becomes a real one (a patch in bugs/) only after review, with an input
showing that its behaviour differs from upstream (equivalent mutants are not bugs).
"""

import ast
import difflib
import io
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import tokenize
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_eval import upstream
from agent_eval.benchmark import load_benchmark
from agent_eval.config import DATA

BENCH = load_benchmark("bug-hunt")
OUT = DATA / "bug-hunt"
TESTS = ["tests/test_optimizer.py", "tests/test_executor.py"]
WORKERS = int(os.environ.get("WORKERS", 6))
TIMEOUT_S = 120   # the clean test suite takes ~32 s
MAX_MB = 3000     # per test process; the clean suite stays well below
SWAPS = {"<": "<=", "<=": "<", ">": ">=", ">=": ">", "==": "!=", "!=": "==", "and": "or", "or": "and",
         "True": "False", "False": "True", "any": "all", "all": "any", "is": "is not", "in": "not in",
         "+": "-", "-": "+", "continue": "break", "break": "continue", "0": "1", "1": "0"}
SIMPLE = (ast.Expr, ast.Assign, ast.AugAssign, ast.AnnAssign, ast.Continue, ast.Break)


def new_lines(repo: Path) -> set[str]:
    t = BENCH.target
    before = upstream.commit_before(repo, t.cutoff, t.commit)
    return {line.strip() for src in upstream.files_at(repo, before, t.package).values() for line in src.splitlines()}


def mutants(path: str, src: str, old: set[str]) -> list[dict]:
    lines = src.splitlines(keepends=True)
    is_new = lambda i: lines[i].strip() and lines[i].strip() not in old and not lines[i].strip().startswith("#")
    found = []

    def add(row: int, new_line: str, kind: str):
        mutated = lines[:row] + [new_line] + lines[row + 1:]
        try:
            ast.parse("".join(mutated))
        except SyntaxError:
            return
        found.append({"file": path, "line": row + 1, "kind": kind, "before": lines[row].rstrip("\n"),
                      "after": new_line.rstrip("\n"), "source": "".join(mutated)})

    for tok in tokenize.generate_tokens(io.StringIO(src).readline):
        row, col = tok.start[0] - 1, tok.start[1]
        if tok.type in (tokenize.OP, tokenize.NAME, tokenize.NUMBER) and tok.string in SWAPS and is_new(row) \
                and tok.start[0] == tok.end[0]:
            line = lines[row]
            if tok.string == "is" and line[tok.end[1]:].startswith(" not"):
                continue  # "is not" -> "is not not": skip
            add(row, line[:col] + SWAPS[tok.string] + line[tok.end[1]:], f"swap {tok.string} -> {SWAPS[tok.string]}")
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, SIMPLE) and node.lineno == node.end_lineno and is_new(node.lineno - 1):
            line = lines[node.lineno - 1]
            if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
                continue  # docstrings
            indent = line[:len(line) - len(line.lstrip())]
            add(node.lineno - 1, f"{indent}pass\n", "remove statement")
    return found


def patch(m: dict, original: str) -> str:
    return "".join(difflib.unified_diff(original.splitlines(keepends=True), m["source"].splitlines(keepends=True),
                                        f"a/{m['file']}", f"b/{m['file']}"))


def run_guarded(cmd: list, cwd: Path, env: dict | None = None) -> tuple[str, str]:
    """Run the tests, but kill them on TIMEOUT_S or above MAX_MB of memory: some mutants loop forever
    and grow a list without bound (an unguarded run reached >140 GB). Returns (status, stdout)."""
    with tempfile.TemporaryFile("w+") as out:
        # own process group: some tests start worker processes, and killing only pytest would orphan them
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=out, stderr=subprocess.STDOUT, text=True, start_new_session=True,
                                env={**os.environ, **(env or {})})
        start, status = time.time(), None
        while proc.poll() is None:
            time.sleep(0.5)
            rss = subprocess.run(["ps", "-o", "rss=", "-p", str(proc.pid)], capture_output=True, text=True).stdout.strip()
            if rss and int(rss) > MAX_MB * 1024:
                status = "memory"
            elif time.time() - start > TIMEOUT_S:
                status = "timeout"
            if status:
                break
        try:  # always clear the whole group, also leftovers of a run that finished normally
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait()
        out.seek(0)
        return status or ("survived" if proc.returncode == 0 else "killed"), out.read()


def venv() -> Path:
    env = OUT / "venv"
    if not (env / "bin/python").exists():
        subprocess.run(["uv", "venv", "--quiet", "--python", "3.12", env], check=True)
        subprocess.run(["uv", "pip", "install", "--quiet", "--python", env / "bin/python", "pytest", "duckdb", "pandas"], check=True)
    return env / "bin/python"


def main():
    repo = upstream.checkout(BENCH.target)
    clean = OUT / "clean"
    if not clean.exists():
        upstream.export(repo, BENCH.target.commit, clean)
    python = venv()
    old = new_lines(repo)
    originals = {m: (clean / m).read_text() for m in BENCH.target.modules}
    todo = [m for path, src in originals.items() for m in mutants(path, src, old)]
    for i, m in enumerate(todo):
        m["id"] = f"M{i + 1:04d}"
    results_file = OUT / "mutants" / "results.jsonl"
    results_file.parent.mkdir(parents=True, exist_ok=True)
    done = {json.loads(l)["id"] for l in results_file.read_text().splitlines()} if results_file.exists() else set()
    todo_left = [m for m in todo if m["id"] not in done]
    print(f"{len(todo)} mutants in {len(originals)} modules, {len(todo_left)} left, {WORKERS} workers")

    # one copy of the clean tree per worker; a mutant overwrites one file and restores it afterwards
    trees = []
    for w in range(WORKERS):
        tree = OUT / "work" / f"w{w}"
        if not tree.exists():
            shutil.copytree(clean, tree)
        trees.append(tree)
    free = list(trees)

    def run(m: dict) -> dict:
        tree = free.pop()
        target = tree / m["file"]
        try:
            target.write_text(m["source"])
            start = time.time()
            status, stdout = run_guarded([python, "-m", "pytest", "-x", "-q", "-p", "no:cacheprovider", *TESTS], tree)
            failed = next((l for l in stdout.splitlines() if l.startswith("FAILED")), "")
            result = {k: m[k] for k in ("id", "file", "line", "kind", "before", "after")}
            result.update(status=status, failed=failed[:200], seconds=round(time.time() - start, 1))
            if status == "survived":
                (results_file.parent / f"{m['id']}.patch").write_text(patch(m, originals[m["file"]]))
            return result
        finally:
            target.write_text(originals[m["file"]])
            free.append(tree)

    with ThreadPoolExecutor(WORKERS) as pool, open(results_file, "a") as out:
        for n, r in enumerate(pool.map(run, todo_left), 1):
            out.write(json.dumps(r) + "\n")
            out.flush()
            if r["status"] != "killed":
                print(f"[{n}/{len(todo_left)}] {r['id']} {r['status']}: {r['file'].split('/')[-1]}:{r['line']} {r['kind']}")


if __name__ == "__main__":
    sys.exit(main())
