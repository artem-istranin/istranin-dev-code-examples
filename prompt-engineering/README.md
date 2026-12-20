[![istranin.dev](../.github/assets/wordmark.svg)](https://istranin.dev/)

# Prompt Engineering for Coding Agents in 5 Practical Steps

> **Companion article:**
> [Prompt Engineering for Coding Agents in 5 Practical Steps](https://istranin.dev/blog/prompt-engineering-for-coding-agents/)
> by Artem Istranin on [istranin.dev](https://istranin.dev/).

## Overview

Ask the same coding agent to protect a FastAPI changelog twice. First, describe the task
in a short prompt. Then give the agent a specification. Can you tell who published a
release? Can you revoke one person's access without restarting the service?

[Read the specification](prompts/SPEC.md) · [Watch the episode](https://youtu.be/f_mHBLlAqlo)

## Requirements

- Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/), Git and a POSIX shell.
- A coding agent for your own runs. You can replay the recorded changes without an account.
- curl for the optional HTTP walkthrough.

## Run the example

From `prompt-engineering/`, run the original tests and make two clean copies of the app
outside the repository. The starting API has no authentication. Use disposable local data.

```bash
uv sync --locked
uv run pytest -q
work=$(mktemp -d)
echo "$work"
for project in first second; do
  mkdir "$work/$project"
  cp -R src tests pyproject.toml uv.lock .python-version "$work/$project/"
done
cp prompts/SPEC.md "$work/second/"
```

Expect 9 passing tests. Open the two directories under the printed path in separate
sessions with the same agent.

1. In `first/`, send the [first prompt](prompts/1-prompt.md). Trace a publish request
   and check how the service identifies the caller, stores keys and revokes access.
2. In `second/`, review or adapt `SPEC.md` before sending the [second prompt](prompts/2-prompt.md).
   Which decisions can you trace back to a requirement?

Run `uv run pytest -q` in each copy and compare the behavior your tests cover.

### Optional replay

To compare your results with the recorded implementations, run these commands from
`prompt-engineering/`. The patches apply to separate copies of the original app.

```bash
sh scripts/prepare 1
sh scripts/prepare 2
(cd run-1 && uv run --locked pytest -q)
(cd run-2 && uv run --locked pytest -q)
```

Expect 23 passing tests in `run-1/` and 40 in `run-2/`. The two suites make different assertions.
Compare the handling of the caller in `src/changelog/dependencies.py` and
`src/changelog/entries/router.py` in each copy.

Preparation refuses to overwrite an existing directory. To repeat a run, reuse its directory
or move it aside first. Run `./scripts/check` to lint and test the baseline and both changes
in one go. It creates fresh temporary copies for the replays.

## Project files

| Path | Purpose |
| --- | --- |
| `src/changelog/` and `tests/` | Original service and behavior tests |
| `prompts/1-prompt.md` and `prompts/2-prompt.md` | Instructions for the two runs |
| [prompts/SPEC.md](prompts/SPEC.md) | Requirements and Gherkin examples for run 2 |
| `prompts/1-result.patch` and `prompts/2-result.patch` | Recorded changes, adjusted for this directory and SQL line wrapping |
| [prompts/before.md](prompts/before.md) and [prompts/after.md](prompts/after.md) | Two versions of repository guidance for discussion |
| `pyproject.toml` and `uv.lock` | Project definition and locked dependencies |

## Try a release

The commands below use the recorded `run-2/` from the optional replay. To try your own
implementation, open both terminals in your `second/` directory, skip each `cd run-2`
and adapt the commands if you changed the interface.

In the first terminal, start the server with a fresh local database.

```bash
cd run-2
export CHANGELOG_DB="$PWD/release.db"
uv run uvicorn changelog.main:app --port 8765
```

In a second terminal, start from `prompt-engineering/` and use the same database.
Keep the generated keys local.

```bash
cd run-2
export CHANGELOG_DB="$PWD/release.db"
alice=$(uv run changelog-keys create alice)
bob=$(uv run changelog-keys create bob)
api=http://127.0.0.1:8765/entries
curl -i "$api" -H "Authorization: Bearer $alice" \
  -H 'Content-Type: application/json' \
  -d '{"version":"1.4.0","title":"Dark mode","body":"Settings got a dark theme."}'
```

Expect a 201 response. Use the returned ID below if it differs from 1.
Try to reread the draft, revoke Alice's key and attempt publication with each key.

```bash
curl -i "$api/1" -H "Authorization: Bearer $alice"
uv run changelog-keys revoke alice
curl -i -X POST "$api/1/publish" -H "Authorization: Bearer $alice"
curl -i -X POST "$api/1/publish" -H "Authorization: Bearer $bob"
curl -i "$api/1"
```

The public read returns 404 for the draft, even with Alice's key. Her revoked key gets
401 on publication. Bob gets 200 with both names. The last request gets 200 without
either name. How would you let Bob review a draft before publishing while keeping
the public endpoint unchanged?

Stop the server with Ctrl+C. For another session, choose a new database filename in both terminals.

---

[All examples](../README.md#article-examples) · [istranin.dev](https://istranin.dev/) · [Apache-2.0 license](../LICENSE)
