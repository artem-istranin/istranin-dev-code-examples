"""Everything you might want to change between experiments lives here."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BENCHMARKS = ROOT / "benchmarks"
DATA = ROOT / "data"  # everything local and gitignored: datasets, runs, reports
RUNS = DATA / "runs"

# The sandbox: every agent runs in this Docker image (built from docker/Dockerfile).
IMAGE = "agent-eval-sandbox"

# The contestants. Same "high" effort, flagship model of each vendor.
AGENTS = {
    "claude": {"model": "opus", "effort": "high"},
    "codex": {"model": "gpt-6-astra", "effort": "high"},
}

# Stage 1: cheap judge checks the output against golden answers.
# Stage 2: expensive scorer rates quality with a rubric (correctness, unbiasedness, ...).
# Both stages are run by BOTH vendors and averaged, so no model only grades itself.
JUDGES = {
    "golden": {"claude": "haiku", "codex": "gpt-6-luna"},
    "scorer": {"claude": "opus", "codex": "gpt-6-astra"},
}
# Reasoning effort of every judge call. Set explicitly so scores do not depend on the CLIs' global settings.
JUDGE_EFFORT = "high"

# Code benchmarks ([sandbox] network = "model-apis" in benchmark.toml): the agent container has no internet,
# only a proxy that lets these hosts through. So it cannot download the upstream library or look up fixes.
# Every host a run tried to reach (allowed or not) is logged in data/runs/<run>/network.log.
ALLOWED_HOSTS = [
    "api.anthropic.com",                       # Claude Code
    "chatgpt.com", "auth.openai.com", "api.openai.com",  # Codex (ChatGPT login and token refresh)
]
