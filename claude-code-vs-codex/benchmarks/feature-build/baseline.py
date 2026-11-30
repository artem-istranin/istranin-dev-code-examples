"""Writes existing-tests-baseline.json: the project's existing API tests that already fail on the unchanged app.

NF-04 (nothing else breaks) counts only tests that pass here and fail with an agent's changes. Some tests are flaky
on the development server, so the unchanged app is scored twice and a test that fails in either run is listed.
Takes about 20 min; needs the app image (`agent-eval build feature-build`).

    uv run python benchmarks/feature-build/baseline.py
"""

import json
from pathlib import Path

from agent_eval.benchmark import load_benchmark
from agent_eval.config import DATA
from agent_eval.featurescore import score_run

bench = load_benchmark("feature-build")
failed = set()
for i in (1, 2):
    run_dir = DATA / bench.name / "baseline" / f"run-{i}"  # a "run" without changes
    (run_dir / "output").mkdir(parents=True, exist_ok=True)
    result = score_run(bench, run_dir)
    if "error" in result:
        raise SystemExit(f"run {i}: {result['error']}")
    failed |= set(result["existing_tests"]["all_failed"])
    print(f"run {i}: {len(result['existing_tests']['all_failed'])} failing, {result['passed']}/{result['total']} requirements")

(bench.folder / "existing-tests-baseline.json").write_text(json.dumps({
    "commit": bench.app.commit[:10],
    "failed": sorted(failed),
    "note": "Tests that failed or were cancelled in at least one of two runs on the unchanged app (timeouts on the dev "
            "server, link previews without the mock web server).",
}, indent=2) + "\n")
