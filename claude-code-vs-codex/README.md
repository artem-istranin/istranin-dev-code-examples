[![istranin.dev](../.github/assets/wordmark.svg)](https://istranin.dev/)

# Claude Code vs Codex — Complete Comparison

> **Companion article:**
> [Claude Code vs Codex — Complete Comparison](https://istranin.dev/blog/claude-code-vs-codex/)
> by Artem Istranin on [istranin.dev](https://istranin.dev/).

## Overview

Compare Claude Code and Codex on three developer tasks. The example includes the prompts,
the agents’ work and the scores from all 18 recorded runs.

| Task | What the agent delivers | How it is scored |
| --- | --- | --- |
| Analyze shopping data | A report with plots from browsing, search and catalog data | Judges check 17 weighted findings and rate the quality of the report |
| Find SQLGlot bugs | Regression tests for three SQL optimizer modules | Each test runs on the original library and against individual planted bugs |
| Build a Rocket.Chat feature | A patch adding private to-dos | 41 acceptance checks exercise each build, and two judges review the patches |

[Read the benchmark reports](https://storage.googleapis.com/istranin-dev-media/blog/claude-code-vs-codex/reports/index.html) · [Watch the episode](https://youtu.be/xJatYl4IjQo)

## Requirements

- To read the recorded reports, open `reports/index.html` in a browser after cloning the repository.
- To rebuild the reports, use Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/)
  and Git. The first build downloads dependencies and the pinned SQLGlot revision.
- To run new agent sessions, install Docker and sign in to both agent CLIs. Feature scoring also
  uses Node.js and npm on the host. The recording used 14 CPUs and 16 GB of memory for Docker.
  The Rocket.Chat image takes about 18 GB of disk.

## Run the example

From the `claude-code-vs-codex/` directory in a fresh checkout, rebuild the reports from the
saved runs. This uses the recorded scores and requires no model calls.

```bash
uv sync --locked
mkdir -p data/runs
cp -R episode-runs/. data/runs/
uv run agent-eval report eda
uv run agent-eval report bug-hunt
uv run agent-eval report feature-build
uv run agent-eval report
```

Open `data/runs/index.html` in your browser. It links to three benchmark reports. Table 4 of
the data-analysis report opens all eight individual analyses with their plots and scores.
The recorded results show Claude Code leading on weighted analysis findings (94.4% to 81.3%),
Codex catching more planted bugs on average (10 of 19 to 7.5), and both feature builds
passing all 41 acceptance checks.

## Project files

```text
claude-code-vs-codex/
  benchmarks/eda/            Analysis prompt, sample preparation, reference queries and rubric
  benchmarks/bug-hunt/       Review prompt, SQLGlot bug patches and scoring inputs
  benchmarks/feature-build/  Rocket.Chat specification, acceptance tests and demo scripts
  docker/                    Agent sandbox, network proxy and Rocket.Chat image definitions
  src/agent_eval/            CLI, run orchestration, judges and HTML report generation
  episode-runs/              Recorded analysis scripts, test suites, feature patches and scores
  reports/                   Original HTML reports and supplements for offline reading
  pyproject.toml
  uv.lock
```

## Run new benchmarks

Use a fresh checkout or a separate worktree for new runs so their scores stay separate from
the recorded results. From the example directory, install the CLIs and authenticate:

```bash
npm install -g @anthropic-ai/claude-code @openai/codex
claude
codex login
claude setup-token
```

Export the token printed by `claude setup-token` as `CLAUDE_CODE_OAUTH_TOKEN` in the shell
that will start the benchmark. Then build the sandbox and its network proxy:

```bash
uv sync --locked
uv run agent-eval build
```

Agent and judge settings are in `src/agent_eval/config.py`. Each benchmark’s
`benchmark.toml` specifies its inputs, limits and any model override. The Dockerfiles pin the
agent CLI versions. Runs execute one at a time and save their results under `data/runs/`.
If a run stops at a usage limit, check its `meta.json`, move that run directory out of
`data/runs/` and retry when quota is available.

### Analyze shopping data

Request the [Coveo SIGIR eCom dataset](https://www.coveo.com/en/ailabs/sigir-ecom-data-challenge)
for non-commercial research or education. Extract the archive so the training CSVs are under
`data/SIGIR-ecom-data-challenge/train/`. The dataset is distributed separately under Coveo’s terms.

```bash
uv run python benchmarks/eda/prepare_data.py
uv run agent-eval run eda --repeats 4
uv run agent-eval judge eda
uv run agent-eval report eda
```

Preparation selects a deterministic 10% sample of sessions. To check the reference answers
against that sample, run `uv run python benchmarks/eda/golden_queries.py`.

### Find SQLGlot bugs

The harness fetches the pinned SQLGlot revision. The probe checks whether the models
recall the reviewed code. The judge scores each agent’s tests against 19 planted defects.

```bash
uv run agent-eval probe bug-hunt
uv run agent-eval run bug-hunt --repeats 4
uv run agent-eval judge bug-hunt
uv run agent-eval report bug-hunt
```

See the [bug-set README](benchmarks/bug-hunt/bugs/README.md) for the source of each defect
and instructions for generating a different set.

### Build a Rocket.Chat feature

```bash
uv run agent-eval build feature-build
uv run agent-eval run feature-build
uv run agent-eval judge feature-build
uv run agent-eval report feature-build
uv run agent-eval report
```

The recorded image build took about an hour. Run and score the benchmark within ten days
of building the image, while its Rocket.Chat statistics token is valid. The final command
writes the report index for the benchmarks you ran. If you change the pinned Rocket.Chat
revision, regenerate its existing-test baseline with `uv run python benchmarks/feature-build/baseline.py`.

## Try the recorded feature builds

To try either recorded patch, run one of these commands from the example directory after
installing the locked dependencies and starting Docker:

```bash
uv run python benchmarks/feature-build/serve_run.py episode-runs/20261123-223844-feature-build-claude-1
uv run python benchmarks/feature-build/serve_run.py episode-runs/20261124-064843-feature-build-codex-1
```

The script builds the image if needed, seeds a demo workspace and opens Rocket.Chat at
`http://localhost:3000`. Sign in as `maria` with the demo password `password`. Save a chat
message as a to-do and mark it complete. Press Enter in the terminal to stop the demo.
If both runs are under `data/runs/`, use `uv run python benchmarks/feature-build/serve_run.py feature-build-1`
to switch between them with Enter.

---

[All examples](../README.md#article-examples) · [istranin.dev](https://istranin.dev/) · [Apache-2.0 license](../LICENSE)
