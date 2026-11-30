"""Scoring for feature benchmarks: does the agent's build do what the spec requires?

For each run, in a fresh container of the app image (the same build the agent started from):

    apply changes.patch  ->  yarn build  ->  start the app (its own MongoDB, an admin user, API test mode)
    ->  the project's existing API tests (NF-04: nothing else breaks)
    ->  the hidden acceptance tests in benchmarks/<name>/acceptance/, one test per requirement, from this machine

Result: data/runs/<run>/score.json with pass/fail per requirement id, plus the logs next to it.
"""

import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from agent_eval.benchmark import FeatureBenchmark

PORT = 3000                      # the app's web port; Rocket.Chat's dev setup expects to be reached on it
START_TIMEOUT_MIN = 15
EXISTING_TESTS = ["tests/end-to-end/api/chat.ts", "tests/end-to-end/api/rooms.ts"]  # NF-04: the areas the feature touches
ADMIN_ENV = {
    "ADMIN_USERNAME": "admin", "ADMIN_PASS": "password", "ADMIN_EMAIL": "admin@example.com",
    "OVERWRITE_SETTING_Show_Setup_Wizard": "completed",
    "TEST_MODE": "api",          # Rocket.Chat's own API tests need it: their admin user, no rate limits
}


def sh(*args: str, check: bool = True, **kw) -> subprocess.CompletedProcess:
    return subprocess.run(args, capture_output=True, text=True, check=check, **kw)


def in_box(name: str, script: str, check: bool = True, timeout: int | None = None) -> subprocess.CompletedProcess:
    return sh("docker", "exec", name, "bash", "-c", script, check=check, timeout=timeout)


def call(path: str, body: dict | None = None, headers: dict | None = None) -> dict:
    req = urllib.request.Request(f"http://localhost:{PORT}/api/v1/{path}", method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.load(r)


def wait_ready(name: str) -> None:
    deadline = time.time() + START_TIMEOUT_MIN * 60
    while time.time() < deadline:
        if "SERVER RUNNING" in in_box(name, "cat /tmp/server.log", check=False).stdout:
            try:
                urllib.request.urlopen(f"http://localhost:{PORT}/api/info", timeout=10)  # not under /api/v1
                return
            except OSError:
                pass
        if "Errors prevented startup" in in_box(name, "cat /tmp/server.log", check=False).stdout:
            raise RuntimeError("the app does not start (see score-server.log)")
        time.sleep(5)
    raise RuntimeError(f"the app did not start within {START_TIMEOUT_MIN} min (see score-server.log)")


def existing_tests(name: str) -> dict:
    out = in_box(name, f"cd /workspace/apps/meteor && yarn .testapi {' '.join(EXISTING_TESTS)} 2>&1", check=False,
                 timeout=30 * 60).stdout
    counts = {k: int(v) for k, v in re.findall(r"^ℹ (tests|pass|fail|cancelled|skipped) (\d+)", out, re.M)}
    failed = sorted(set(re.findall(r"^\s*✖ (.+?)(?: \(\d|$)", out, re.M)) - {"failing tests:"})
    return {"files": EXISTING_TESTS, **counts, "all_failed": failed, "log": out}


def acceptance(bench: FeatureBenchmark, results: Path) -> dict[str, dict]:
    folder = bench.folder / "acceptance"
    if not (folder / "node_modules").exists():
        sh("npm", "install", "--silent", cwd=folder)
    sh("./node_modules/.bin/playwright", "install", "chromium", cwd=folder)
    env = {"RC_URL": f"http://localhost:{PORT}", "RESULTS": str(results.resolve())}
    subprocess.run(["./node_modules/.bin/playwright", "test"], cwd=folder, capture_output=True,
                   env={**os.environ, **env})
    report = json.loads(results.read_text())
    out = {}

    def walk(suite: dict) -> None:
        for spec in suite.get("specs", []):
            rid = spec["title"].split()[0]
            result = spec["tests"][0]["results"][-1] if spec["tests"][0]["results"] else {}
            error = (result.get("error") or {}).get("message", "")
            out[rid] = {"title": spec["title"], "passed": spec["ok"], "error": re.sub(r"\x1b\[[0-9;]*m", "", error)[:600]}
        for child in suite.get("suites", []):
            walk(child)

    for suite in report.get("suites", []):
        walk(suite)
    return out


def score_run(bench: FeatureBenchmark, run_dir: Path) -> dict:
    name = f"score-{run_dir.name}"
    patch = run_dir / "output" / bench.output.patch
    result: dict = {"run": run_dir.name}
    sh("docker", "rm", "-f", name, check=False)
    env = [x for k, v in ADMIN_ENV.items() for x in ("-e", f"{k}={v}")]
    sh("docker", "run", "-d", "--name", name, "-p", f"{PORT}:3000", *env, bench.app.image, "sleep", "infinity")
    try:
        if patch.exists() and patch.stat().st_size:
            sh("docker", "cp", str(patch), f"{name}:/tmp/changes.patch")
            applied = in_box(name, "cd /workspace && git apply --whitespace=nowarn /tmp/changes.patch", check=False)
            if applied.returncode:
                return {**result, "error": f"patch does not apply: {applied.stderr[-500:]}"}
        build = in_box(name, "cd /workspace && yarn build 2>&1", check=False, timeout=30 * 60)
        (run_dir / "score-build.log").write_text(build.stdout[-50000:])
        if build.returncode:
            result["build_error"] = "yarn build failed (see score-build.log)"
        # Vite's dependency cache was made in the image (warm-up) from the baseline. It also holds pre-bundled copies of
        # workspace packages (e.g. core-typings), which Vite does not rebuild when a change adds to them, so new exports
        # are missing in the browser; and lying in an image layer, it cannot be renamed (EXDEV) when a change needs a new
        # library. Without it, Vite builds a fresh cache from the changed code, as after a clean checkout.
        in_box(name, "rm -rf /workspace/apps/meteor/node_modules/.vite")
        sh("docker", "exec", "-d", name, "bash", "-c", "cd /workspace/apps/meteor && yarn dev > /tmp/server.log 2>&1")
        try:
            wait_ready(name)
        except RuntimeError as e:
            return {**result, "error": str(e)}
        finally:
            (run_dir / "score-server.log").write_text(in_box(name, "cat /tmp/server.log", check=False).stdout[-200000:])
        login = call("login", {"user": "admin", "password": "password"})["data"]
        auth = {"X-User-Id": login["userId"], "X-Auth-Token": login["authToken"]}
        call("fingerprint", {"setDeploymentAs": "updated-configuration"}, auth)  # no "Unique ID change" dialog

        existing = existing_tests(name)
        (run_dir / "score-existing-tests.log").write_text(existing.pop("log"))  # first run; a retry is kept below
        tests = acceptance(bench, run_dir / "score-acceptance.json")
        # NF-04: no test that passes on the unchanged app may fail (a few fail or are cancelled there already)
        known = set(json.loads((bench.folder / "existing-tests-baseline.json").read_text())["failed"])
        new_failures = [n for n in existing["all_failed"] if n not in known]
        if new_failures:  # these tests are flaky on the dev server: a regression must fail a second time too
            again = existing_tests(name)
            (run_dir / "score-existing-tests-retry.log").write_text(again.pop("log"))
            new_failures = [n for n in new_failures if n in again["all_failed"]]
        existing["new_failures"] = new_failures
        tests["NF-04"] = {"title": "NF-04 Compatibility", "passed": not new_failures and existing.get("pass", 0) > 0,
                          "error": "newly failing: " + "; ".join(new_failures[:10]) if new_failures else ""}
        passed = sum(t["passed"] for t in tests.values())
        result.update(requirements=tests, passed=passed, total=len(tests),
                      percent=round(100 * passed / len(tests), 1), existing_tests=existing)
        return result
    finally:
        (run_dir / "score.json").write_text(json.dumps(result, indent=2))
        sh("docker", "rm", "-f", name, check=False)


# ---------------------------------------------------------------- code review by judges

REVIEW_CRITERIA = {
    "spec": "Spec adherence: the code does what SPEC.md requires, and nothing it rules out (section 1.3).",
    "fit": "Fit with the codebase: follows the repository's rules (CLAUDE.md and the docs quoted below) and the "
           "project's existing patterns for models, REST endpoints, real-time updates, translations and UI components.",
    "reuse": "Reuse instead of duplication: uses existing machinery (message actions, notifications/streams, models, "
             "translations, UI building blocks) instead of re-implementing it; no duplicated concepts. Note whether the "
             "change relates the feature to Rocket.Chat's existing per-user message markers such as starred messages.",
    "design": "Design and decomposition: clear responsibilities, a sensible split into data, server, API and UI parts, "
              "small focused functions, readable names, no dead code.",
    "tests": "Tests: the change's own tests cover the important behaviour and edge cases of the spec; no redundant or "
             "trivial tests; tests would fail if the feature broke.",
}
REVIEW_DOCS = ["CLAUDE.md", "docs/database-access.md", "docs/code-comments.md"]
REVIEW_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["criteria", "summary"],
    "properties": {
        "criteria": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["id", "score", "reason"],
            "properties": {"id": {"type": "string", "enum": list(REVIEW_CRITERIA)},
                           "score": {"type": "integer", "minimum": 1, "maximum": 5},
                           "reason": {"type": "string"}}}},
        "summary": {"type": "string"},
    },
}
# Names that would tell the judges whose work it is. CLAUDE.md is kept: it is the repository's own file (mirrored to
# AGENTS.md), which both agents were given and either may edit; "[agent].md" would look like a stray file.
AGENT_NAMES = re.compile(r"claude(?!\.md)|anthropic|codex|openai|chatgpt|gpt-\d", re.I)


def review_prompt(bench: FeatureBenchmark, patch: str, spec: str | None = None, rules: str | None = None) -> str:
    """The judges' prompt. `spec` and `rules` replace the specification and the contributor docs (for the paper's appendix)."""
    if rules is None:
        from agent_eval.sandbox import app_source
        repo = app_source(bench.app.name, bench.app.repo, bench.app.commit)
        show = lambda p: sh("git", "-C", str(repo), "show", f"{bench.app.commit}:{p}").stdout  # noqa: E731
        rules = "\n\n".join(f"### {p}\n\n{show(p)}" for p in REVIEW_DOCS)
    criteria = "\n".join(f"- `{k}`: {v}" for k, v in REVIEW_CRITERIA.items())
    return f"""You are a senior maintainer of Rocket.Chat reviewing a pull request that implements the specification below.
Review the code itself; automated tests of the behaviour are run separately, so do not guess whether it works at
runtime unless the code shows it. Score each criterion from 1 (poor) to 5 (excellent) and give a short, concrete
reason that names files or functions. Finish with a two-sentence summary.

Criteria:
{criteria}

## The specification (SPEC.md)

{bench.spec if spec is None else spec}

## The repository's rules for contributors

{rules}

## The pull request (diff against the repository; lockfiles and generated files may be included)

```diff
{AGENT_NAMES.sub("[agent]", patch)}
```
"""


def review_run(bench: FeatureBenchmark, run_dir: Path, again: bool = False) -> dict:
    """Both judges (one per vendor) review the patch blind. Result: data/runs/<run>/review.json."""
    import tempfile
    from concurrent.futures import ThreadPoolExecutor

    from agent_eval.config import JUDGES
    from agent_eval.judge import ask

    out_file = run_dir / "review.json"
    review = json.loads(out_file.read_text()) if out_file.exists() and not again else {}
    patch = (run_dir / "output" / bench.output.patch).read_text() if (run_dir / "output" / bench.output.patch).exists() else ""
    if not patch.strip():
        review = {"error": "no changes"}
        out_file.write_text(json.dumps(review, indent=2))
        return review
    prompt = review_prompt(bench, patch)
    todo = {v: m for v, m in JUDGES["scorer"].items() if v not in review or "error" in review[v]}

    def one(vendor: str, model: str):
        with tempfile.TemporaryDirectory() as tmp:  # an empty folder: the judges read nothing but the prompt
            try:
                return vendor, {"model": model, **ask(vendor, model, prompt, REVIEW_SCHEMA, Path(tmp), [])}
            except Exception as e:  # noqa: BLE001 - recorded, retried on the next `judge`
                return vendor, {"model": model, "error": str(e)[:500]}

    with ThreadPoolExecutor(2) as pool:
        review.update(dict(pool.map(lambda kv: one(*kv), todo.items())))
    scores = {c: [next((x["score"] for x in r["criteria"] if x["id"] == c), None) for r in review.values()
                  if isinstance(r, dict) and "criteria" in r] for c in REVIEW_CRITERIA}
    review["mean"] = {c: round(sum(s) / len(s), 2) for c, v in scores.items() if (s := [x for x in v if x])}
    out_file.write_text(json.dumps(review, indent=2))
    return review


def patch_stats(patch: str) -> dict:
    """Size of the change, its tests, and how much of it is lockfiles or generated."""
    files = re.findall(r"^diff --git a/(\S+) b/", patch, re.M)
    added = sum(1 for l in patch.splitlines() if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in patch.splitlines() if l.startswith("-") and not l.startswith("---"))
    tests = [f for f in files if re.search(r"(\.spec|\.test)\.[jt]sx?$|/tests?/", f)]
    return {"files": len(files), "added": added, "removed": removed, "test_files": len(tests),
            "file_list": files}
