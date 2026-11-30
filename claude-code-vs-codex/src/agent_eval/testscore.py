"""Scoring for code benchmarks: which seeded bugs do the agent's tests catch?

The agent's tests (`[output] tests` in benchmark.toml, e.g. tests/agent/) run, in the sandbox with no network, against:
  clean      the pinned upstream commit, no bugs           -> a correct test passes here
  B01..Bnn   upstream + one bug                            -> bug k is CAUGHT if a test that passes on
                                                              clean fails here
  all        upstream + all bugs (what the agent worked on)

    false alarm   a test that fails on clean: it asserts something upstream does not do (a wrong
                  expectation, or the buggy behaviour cemented into the test)
    detection     caught bugs / all bugs

Result: data/runs/<run>/score.json. Trees are built once per benchmark in data/trees/<benchmark>/.
"""

import json
import shutil
import subprocess
import tomllib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_eval import upstream
from agent_eval.benchmark import CodeBenchmark
from agent_eval.config import DATA, IMAGE

TIMEOUT_MIN = 15            # per test-suite run
PARALLEL = 4                # test runs at once (each container ~1 GB)


def bugs(bench: CodeBenchmark) -> list[dict]:
    return tomllib.loads((bench.folder / "bugs" / "bugs.toml").read_text())["bug"]


def trees(bench: CodeBenchmark) -> dict[str, Path]:
    """{name: source tree}; built on first use and reused for every run."""
    root = DATA / "trees" / bench.name / upstream.bugs_version(bench.target, bench.folder)
    repo = upstream.checkout(bench.target)
    out = {}
    for name, patches in [("clean", []), *[(b["id"], [bench.folder / "bugs" / f"{b['id']}.patch"]) for b in bugs(bench)],
                          ("all", [bench.folder / bench.target.bugs])]:
        tree = root / name
        if not (tree / ".built").exists():
            shutil.rmtree(tree, ignore_errors=True)
            upstream.export(repo, bench.target.commit, tree)
            upstream.apply_patches(tree, patches)
            (tree / ".built").touch()
        out[name] = tree
    return out


def run_tests(tree: Path, tests: Path, tests_dir: str, name: str) -> dict:
    """Copy the agent's tests into `tree`, run them in the sandbox (no network), return {test id: outcome}."""
    target = tree / tests_dir
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(tests, target)
    junit = tree / ".junit.xml"
    junit.unlink(missing_ok=True)
    cmd = ["docker", "run", "--rm", "--network", "none", "--name", f"agent-eval-score-{name}",
           "-v", f"{tree}:/workspace", IMAGE, "timeout", str(TIMEOUT_MIN * 60),
           "python", "-m", "pytest", "-q", "-p", "no:cacheprovider", tests_dir, "--junitxml=/workspace/.junit.xml"]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    try:
        if not junit.exists():
            return {"error": f"no results (exit {proc.returncode}): {proc.stdout[-300:]}{proc.stderr[-300:]}"}
        outcomes = {}
        for case in ET.parse(junit).getroot().iter("testcase"):
            test_id = f"{case.get('classname')}::{case.get('name')}"
            kinds = {child.tag for child in case}
            outcomes[test_id] = ("failed" if "failure" in kinds else "error" if "error" in kinds
                                 else "skipped" if "skipped" in kinds else "passed")
        return {"tests": outcomes, "timeout": proc.returncode == 124}
    finally:
        shutil.rmtree(target, ignore_errors=True)
        junit.unlink(missing_ok=True)


def score_run(bench: CodeBenchmark, run_dir: Path) -> dict:
    tests = run_dir / "output" / bench.output.tests
    meta = json.loads((run_dir / "meta.json").read_text()) if (run_dir / "meta.json").exists() else {}
    current = upstream.bugs_version(bench.target, bench.folder)
    if meta and meta.get("bugs_version") != current:
        result = {"error": f"run made with bugs version {meta.get('bugs_version')}, current is {current}"}
    elif not tests.is_dir() or not any(tests.rglob("test*.py")):
        result = {"error": f"no tests in {bench.output.tests}"}
    else:
        all_trees = trees(bench)
        with ThreadPoolExecutor(PARALLEL) as pool:
            runs = dict(zip(all_trees, pool.map(lambda kv: run_tests(kv[1], tests, bench.output.tests, f"{run_dir.name}-{kv[0]}"),
                                                 all_trees.items())))
        result = {"bugs_version": current, **summarize(bench, runs)}
    (run_dir / "score.json").write_text(json.dumps(result, indent=2))
    return result


def summarize(bench: CodeBenchmark, runs: dict[str, dict]) -> dict:
    clean = runs["clean"].get("tests", {})
    passing = {t for t, o in clean.items() if o == "passed"}
    per_bug = {}
    for b in bugs(bench):
        r = runs[b["id"]]
        failing = sorted(t for t, o in r.get("tests", {}).items() if t in passing and o in ("failed", "error"))
        per_bug[b["id"]] = {"caught": bool(failing), "by": failing[:10], "error": r.get("error")}
    caught = sum(v["caught"] for v in per_bug.values())
    by_group = {}
    for b in bugs(bench):
        for key in (f"source:{b['source']}", f"kind:{b['kind']}", f"module:{b['files'][0].rsplit('/', 1)[-1]}"):
            g = by_group.setdefault(key, {"caught": 0, "total": 0})
            g["total"] += 1
            g["caught"] += per_bug[b["id"]]["caught"]
    all_tests = runs["all"].get("tests", {})
    return {
        "tests": len(clean),
        "passing_on_clean": len(passing),
        "false_alarms": sorted(t for t, o in clean.items() if o in ("failed", "error")),
        "failing_on_buggy_code": sum(o in ("failed", "error") for o in all_tests.values()),
        "caught": caught,
        "bugs": len(per_bug),
        "detection": round(100 * caught / len(per_bug), 1),
        "by_group": by_group,
        "per_bug": per_bug,
        "errors": {name: r["error"] for name, r in runs.items() if "error" in r},
    }
