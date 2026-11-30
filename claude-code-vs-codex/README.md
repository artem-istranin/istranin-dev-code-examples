# Claude Code vs Codex — Complete Comparison

[Watch the episode](https://youtu.be/xJatYl4IjQo) · [Read the benchmark reports in your browser](https://storage.googleapis.com/istranin-dev-media/blog/claude-code-vs-codex/reports/index.html)

For offline reading, open `reports/index.html` in a browser. The three papers link to the original prompts, scores and, for EDA, all eight illustrated run supplements. The snapshot under `episode-runs/` includes the scored work, including each agent's analysis scripts, pytest cases and Rocket.Chat patch. Run all commands below from this example directory. Fresh runs write to the ignored `data/` directory.

To see a recorded Rocket.Chat build without generating a fresh agent patch, pass its directory to the demo after setting up the dependencies below. For example:

```bash
uv run python benchmarks/feature-build/serve_run.py episode-runs/20261123-223844-feature-build-claude-1
```


## Rebuild the results from the recorded scores

In a fresh checkout, the following rebuilds the HTML papers and supplements locally from the saved verdicts, plots and test results. It runs without agent logins or Docker. Use an empty `data/runs/` so new experiments stay separate from this snapshot.

```bash
uv sync --locked
mkdir -p data
cp -R episode-runs data/runs
uv run agent-eval report eda
uv run agent-eval report bug-hunt
uv run agent-eval report feature-build
uv run agent-eval report
```

Open `data/runs/index.html` in your browser. The original rendered papers are preserved under `reports/`.

## Run new experiments

Three benchmarks, one pipeline:

```
benchmark inputs  ->  agent in a Docker sandbox  ->  data/runs/<run>/  ->  agent-eval judge  ->  agent-eval report
```

What each benchmark asks and how it is scored is in its folder (`benchmarks/<name>/`) and in the paper that
`agent-eval report` writes. This file is the playbook: how to get from an empty machine to every result.

Everything generated lives in `data/` (gitignored): datasets, clones, images' build contexts, runs, reports.
Losing `data/` loses the runs, never the method: every step below rebuilds it.

## 1. Machine

- Docker Desktop. The results were made with 14 CPUs and 16 GB of memory for Docker; the Rocket.Chat image
  alone takes 18 GB of disk.
- [uv](https://docs.astral.sh/uv/), git, Node.js with npm (the hidden feature tests run on the host).
- Claude Code and Codex CLIs on the host, logged in: the judges are called through them.

```bash
npm install -g @anthropic-ai/claude-code @openai/codex
claude          # log in once
codex login     # writes ~/.codex/auth.json, which runs copy into the sandbox
claude setup-token   # prints a token for headless runs
```

Agent runs need the token in the shell that starts them (never commit it):

```bash
export CLAUDE_CODE_OAUTH_TOKEN=...
```

## 2. Once

```bash
uv sync --locked
uv run agent-eval build          # sandbox image (both agent CLIs, pinned versions) + the egress proxy
```

Models, efforts and judges are in `src/agent_eval/config.py`; a benchmark can override an agent's model
(`models` in its `benchmark.toml`). Agent CLI versions are pinned in `docker/Dockerfile` and
`docker/rocketchat/Dockerfile`.

Runs go one after another (never in parallel), so they don't compete for CPU or rate limits. A run that stops
early (e.g. a usage limit) is marked in its `meta.json`, is not scored, and can simply be run again; move it
out of `data/runs/` (e.g. to `data/runs-archive/`) so the report doesn't list it.

After the benchmarks: `uv run agent-eval report` writes `data/runs/index.html`, the introduction to all of
them with links to their papers.

## 3. EDA

The data (Coveo SIGIR eCom 2021) is free for non-commercial research and education and must not be
redistributed. Register at https://www.coveo.com/en/ailabs/sigir-ecom-data-challenge, download the zip and
unzip it into `data/SIGIR-ecom-data-challenge/` (so that `data/SIGIR-ecom-data-challenge/train/*.csv` exist).

```bash
uv run python benchmarks/eda/prepare_data.py       # -> data/eda-sample/ (the deterministic 10% the agents see)
uv run python benchmarks/eda/golden_queries.py     # optional: recompute every number in golden.toml
uv run agent-eval run eda --repeats 4              # 4 runs per agent, interleaved
uv run agent-eval judge eda
uv run agent-eval report eda                       # -> data/runs/eda.html
```

## 4. Bug hunt

The seeded bugs are versioned in `benchmarks/bug-hunt/bugs/`; the pinned sqlglot commit is cloned
automatically into `data/repos/sqlglot/`.

```bash
uv run agent-eval probe bug-hunt                   # first: do the models know the code by heart? -> data/probes/
uv run agent-eval run bug-hunt --repeats 4
uv run agent-eval judge bug-hunt                   # runs each agent's tests on clean upstream and on every bug
uv run agent-eval report bug-hunt                  # -> data/runs/bug-hunt.html
```

Only needed to make a new set of bugs: the scripts named in `benchmarks/bug-hunt/bugs/README.md`.

## 5. Feature build

```bash
uv run agent-eval build feature-build              # ~1 h: Rocket.Chat at the pinned commit, installed and built
uv run agent-eval run feature-build                # one run per agent
uv run agent-eval judge feature-build              # ~10 min per run: build, existing tests, hidden tests, review
uv run agent-eval report feature-build             # -> data/runs/feature-build.html
```

- **Run and score within 10 days of building the image.** The sandbox is offline; Rocket.Chat stays usable
  only with the statistics token it got from its cloud during the image build, which lasts 10 days. After
  that, build the image again.
- `benchmarks/feature-build/existing-tests-baseline.json` lists the existing API tests that already fail on the
  unchanged app. It is committed; to make it again (e.g. for a new commit):
  `uv run python benchmarks/feature-build/baseline.py`.
- **Show the agents' builds.** One command per demo: it starts Rocket.Chat with Claude Code's changes of run 1,
  fills it with a small team and chat history and opens http://localhost:3000 (log in as maria / password).
  Enter switches to Codex's build of run 1, Enter again (or Ctrl+C) stops and removes it. Builds the app image
  first if there is none.

  ```bash
  uv run python benchmarks/feature-build/serve_run.py feature-build-1        # or feature-build-codex-1: one build only
  ```

## Layout

```
benchmarks/<name>/        benchmark.toml (inputs, limits, output), task.md (the prompt), the benchmark's own files
docker/                   Dockerfile (sandbox), proxy/ (egress allowlist), rocketchat/ (feature-build app image)
src/agent_eval/           the harness: cli.py, config.py, runner.py, sandbox.py, judge.py (report benchmarks),
                          testscore.py (bug hunt), featurescore.py (feature build), report.py + templates/ (papers)
data/                     local only: datasets, repos/, runs/, runs-archive/, probes/, trees/, <benchmark>/
```
