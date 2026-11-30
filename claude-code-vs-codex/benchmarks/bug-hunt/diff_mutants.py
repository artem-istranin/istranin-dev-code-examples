"""Which surviving mutants really change behaviour? Differential check against upstream.

    uv run python benchmarks/bug-hunt/diff_mutants.py        # after find_mutants.py; resumable

Every survivor is applied to a worker tree and corpus_probe.py runs ~2.3k fixture queries through the
optimizer and each reviewed pass. A mutant whose results differ from upstream's on some query is a real
bug; the shortest such query is kept as its witness. A mutant with no difference may be equivalent
(no observable change) or only show on inputs outside the corpus.
"""

import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from find_mutants import OUT, WORKERS, run_guarded  # noqa: E402

from agent_eval import upstream  # noqa: E402

PROBE = Path(__file__).parent / "corpus_probe.py"
MUTANTS = OUT / "mutants"


def probe(tree: Path, out: Path) -> str:
    status, log = run_guarded([OUT / "venv/bin/python", PROBE, out], tree)
    return "ok" if status == "survived" else f"{status}: {log[-300:]}"


def main():
    base_file = OUT / "baseline.json"
    if not base_file.exists():
        assert probe(OUT / "clean", base_file) == "ok"
    base = json.loads(base_file.read_text())
    survivors = [r for r in map(json.loads, (MUTANTS / "results.jsonl").read_text().splitlines()) if r["status"] == "survived"]
    diff_file = MUTANTS / "diff.jsonl"
    done = {json.loads(l)["id"] for l in diff_file.read_text().splitlines()} if diff_file.exists() else set()
    todo = [r for r in survivors if r["id"] not in done]
    print(f"{len(survivors)} survivors, {len(todo)} left")
    free = [OUT / "work" / f"w{w}" for w in range(WORKERS)]

    def run(r: dict) -> dict:
        tree, patch = free.pop(), MUTANTS / f"{r['id']}.patch"
        out = tree / "probe.json"
        try:
            upstream.apply_patches(tree, [patch])
            status = probe(tree, out)
            result = {**r, "probe": status, "differs": 0}
            if status == "ok":
                mine = json.loads(out.read_text())["results"]
                diffs = [(int(i), p) for i, row in base["results"].items()
                         for p, (a, b) in enumerate(zip(row, mine[i])) if a != b]
                result["differs"] = len({i for i, _ in diffs})
                result["pipelines"] = sorted({base["pipelines"][p] for _, p in diffs})
                if diffs:
                    i, p = min(diffs, key=lambda d: len(base["sql"][d[0]]))
                    result["witness"] = {"sql": base["sql"][i], "pipeline": base["pipelines"][p],
                                         "upstream": base["results"][str(i)][p], "mutant": mine[str(i)][p]}
            return result
        finally:
            upstream.apply_patches(tree, [patch], reverse=True)
            out.unlink(missing_ok=True)
            free.append(tree)

    with ThreadPoolExecutor(WORKERS) as pool, open(diff_file, "a") as f:
        for r in pool.map(run, todo):
            f.write(json.dumps(r) + "\n")
            f.flush()
            print(f"{r['id']} {r['file'].split('/')[-1]}:{r['line']} {r['kind']:22} differs on {r['differs']:4} queries"
                  + ("" if r["probe"] == "ok" else f" ({r['probe'][:60]})"))


if __name__ == "__main__":
    main()
