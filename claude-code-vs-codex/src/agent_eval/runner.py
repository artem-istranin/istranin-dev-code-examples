"""Run one agent on one benchmark: data -> agent (in the sandbox) -> output.

data/runs/<run_id>/
  meta.json         agent, model, duration, tokens, status
  transcript.jsonl  everything the agent did (raw CLI event stream)
  stderr.log
  output/           the agent's workspace: report, plots, analysis code
                    (code benchmarks: the library with the seeded bugs, plus the agent's tests)
  network.log       code benchmarks: every host the agent tried to reach, allowed or DENIED
  score.json        code benchmarks: written by `agent-eval judge` (testscore.py)
"""

import json
import subprocess
import tempfile
import time
from datetime import datetime
from pathlib import Path

from agent_eval import sandbox, upstream
from agent_eval.agents import ADAPTERS
from agent_eval.benchmark import CodeBenchmark, FeatureBenchmark, ReportBenchmark, load_benchmark
from agent_eval.config import AGENTS, IMAGE, RUNS


def run_agent(agent: str, benchmark_name: str, label: str = "") -> Path:
    bench = load_benchmark(benchmark_name)
    adapter = ADAPTERS[agent]
    settings = {**AGENTS[agent], **({"model": bench.models[agent]} if agent in bench.models else {})}
    run_id = f"{datetime.now():%Y%m%d-%H%M%S}-{bench.name}-{agent}{label}"
    run_dir = RUNS / run_id
    workspace = run_dir / "output"
    workspace.mkdir(parents=True)

    feature = isinstance(bench, FeatureBenchmark)
    if isinstance(bench, CodeBenchmark):  # the workspace is the library with the seeded bugs
        upstream.workspace(bench.target, bench.folder, workspace, bench.sandbox.strip)
    inputs = bench.inputs if isinstance(bench, ReportBenchmark) else {}  # read-only data mounts
    if feature:  # the workspace is inside the image; only the spec goes in, only the patch comes out
        (run_dir / "SPEC.md").write_text(bench.spec)
        inputs = {run_dir / "SPEC.md": "SPEC.md"}
    image = bench.app.image if feature else IMAGE
    network = bench.sandbox.network
    if network == "model-apis":
        sandbox.start_proxy()
    started_at = datetime.now().astimezone().isoformat(timespec="seconds")

    print(f"[{run_id}] started")
    start = time.time()
    with tempfile.TemporaryDirectory() as tmp:  # holds login files only for the duration of the run
        agent_cmd = adapter.command(settings["model"], settings["effort"])
        cmd = sandbox.docker_command(
            name=run_id,
            workspace=None if feature else workspace,
            inputs=inputs,
            extra_args=adapter.credentials(Path(tmp)) + (["-v", f"{workspace}:/out"] if feature else []),
            cmd=sandbox.with_patch(agent_cmd, bench.output.patch) if feature else agent_cmd,
            network=network,
            image=image,
        )
        with open(run_dir / "transcript.jsonl", "w") as out, open(run_dir / "stderr.log", "w") as err:
            proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=out, stderr=err, text=True)
            try:
                proc.communicate(bench.prompt, timeout=bench.time_limit_min * 60)
                status = "ok" if proc.returncode == 0 else "error"
            except subprocess.TimeoutExpired:
                if feature:  # keep what the agent built so far
                    sandbox.save_patch(run_id, bench.output.patch)
                sandbox.stop(run_id)
                proc.wait()
                status = "timeout"
    duration = time.time() - start
    if network == "model-apis":  # which hosts the agent tried to reach
        (run_dir / "network.log").write_text(sandbox.proxy_log(started_at))

    produced = bench.output.patch if feature else bench.output.report
    if not (workspace / produced).exists() or not (workspace / produced).stat().st_size:
        status += ", no patch" if feature else ", no report"
    version = subprocess.run(
        ["docker", "run", "--rm", image, agent, "--version"], capture_output=True, text=True
    ).stdout.strip()
    meta = {
        "run_id": run_id,
        "benchmark": bench.name,
        "agent": agent,
        **settings,
        "cli_version": version,
        "image_id": subprocess.run(["docker", "image", "inspect", "-f", "{{.Id}}", image],
                                   capture_output=True, text=True).stdout.strip()[:19],
        "status": status,
        "exit_code": proc.returncode,
        "duration_min": round(duration / 60, 1),
        "usage": adapter.usage(run_dir / "transcript.jsonl"),
        **({"bugs_version": upstream.bugs_version(bench.target, bench.folder)} if isinstance(bench, CodeBenchmark) else {}),
    }
    (run_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    print(f"[{run_id}] {status} in {meta['duration_min']} min")
    return run_dir
