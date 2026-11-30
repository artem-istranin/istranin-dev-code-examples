"""Show the agents' builds of the feature, one after another, in the browser. Everything in one terminal:

    uv run python benchmarks/feature-build/serve_run.py feature-build-1        # Claude Code's run 1, then Codex's
    uv run python benchmarks/feature-build/serve_run.py feature-build-codex-1  # one build only

For each build: start Rocket.Chat with the run's changes (about a minute), fill it with a small team and chat history,
open http://localhost:3000 (log in as maria / password). Press Enter for the next build; Enter after the last one,
or Ctrl+C at any time, stops and removes the app. Builds the app image first if there is none yet (about 1 h).
"""

import json
import re
import subprocess
import sys
import webbrowser
from datetime import datetime, timezone
from pathlib import Path

from agent_eval.benchmark import load_benchmark
from agent_eval.config import AGENTS, RUNS
from agent_eval.featurescore import ADMIN_ENV, PORT, call, in_box, sh, wait_ready
from agent_eval.sandbox import build_app_image

bench = load_benchmark("feature-build")
NAME = "check-feature"  # the one app container; Rocket.Chat's development setup expects port 3000
LABELS = {"claude": "Claude Code", "codex": "Codex"}
IMAGE_DAYS = 10  # the image's Rocket.Chat works offline this long after its build (docker/rocketchat/Dockerfile)


def runs_for(arg: str) -> list[Path]:
    """`feature-build-1`: run 1 of every agent (Claude Code first). Otherwise the one run whose folder name or path
    contains `arg`."""
    if Path(arg).is_dir():
        return [Path(arg)]
    if m := re.fullmatch(rf"{re.escape(bench.name)}-(\d+)", arg):
        n = m.group(1)
        found = [d for agent in AGENTS for d in sorted(RUNS.glob(f"*-{bench.name}-{agent}-{n}")) if d.is_dir()]
        if found:
            return found
    return [d for d in sorted(RUNS.glob(f"*-{bench.name}-*")) if d.is_dir() and arg in d.name]


def ensure_image() -> None:
    out = sh("docker", "image", "inspect", "-f", "{{.Created}}", bench.app.image, check=False).stdout.strip()
    if out:
        age = datetime.now(timezone.utc) - datetime.fromisoformat(out[:19] + "+00:00")
        if age.days < IMAGE_DAYS:
            return
        print(f"The app image is {age.days} days old: its Rocket.Chat no longer works offline. Building it again (about 1 h) ...")
    else:
        print("No app image yet. Building it (about 1 h) ...")
    build_app_image(bench)


def serve(run_dir: Path) -> None:
    meta = json.loads((run_dir / "meta.json").read_text())
    label = LABELS.get(meta["agent"], meta["agent"])
    print(f"\n{label}: {run_dir.name}")
    sh("docker", "rm", "-f", NAME, check=False)
    env = [x for k, v in ADMIN_ENV.items() for x in ("-e", f"{k}={v}")]
    sh("docker", "run", "-d", "--name", NAME, "-p", f"{PORT}:3000", *env, bench.app.image, "sleep", "infinity")
    print("  building the agent's changes ...", flush=True)
    sh("docker", "cp", str(run_dir / "output" / bench.output.patch), f"{NAME}:/tmp/changes.patch")
    in_box(NAME, "cd /workspace && git apply --whitespace=nowarn /tmp/changes.patch && yarn build > /tmp/build.log 2>&1",
           timeout=1800)
    print("  starting the app ...", flush=True)
    in_box(NAME, "rm -rf /workspace/apps/meteor/node_modules/.vite")  # as in featurescore.score_run
    sh("docker", "exec", "-d", NAME, "bash", "-c", "cd /workspace/apps/meteor && yarn dev > /tmp/server.log 2>&1")
    wait_ready(NAME)
    login = call("login", {"user": "admin", "password": "password"})["data"]
    call("fingerprint", {"setDeploymentAs": "updated-configuration"}, {"X-User-Id": login["userId"], "X-Auth-Token": login["authToken"]})
    print("  adding a team and chat history ...", flush=True)
    subprocess.run([sys.executable, Path(__file__).with_name("seed.py"), f"http://localhost:{PORT}"], check=True,
                   capture_output=True)
    webbrowser.open(f"http://localhost:{PORT}")
    print(f"  ready: http://localhost:{PORT}  (log in as maria / password)")


def main() -> None:
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    runs = runs_for(arg) if arg else []
    if not runs:
        names = "\n  ".join(d.name for d in sorted(RUNS.glob(f"*-{bench.name}-*")) if d.is_dir())
        raise SystemExit(f"No run matches {arg!r}. Runs:\n  {names}\nExample: {bench.name}-1 (every agent's run 1)")
    ensure_image()
    try:
        for i, run_dir in enumerate(runs):
            serve(run_dir)
            last = i == len(runs) - 1
            input("  press Enter to stop\n" if last else "  press Enter for the next build\n")
    except (KeyboardInterrupt, EOFError):
        print()
    finally:
        sh("docker", "rm", "-f", NAME, check=False)
        print("stopped")


if __name__ == "__main__":
    main()
