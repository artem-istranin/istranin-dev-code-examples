[![istranin.dev](../.github/assets/wordmark.svg)](https://istranin.dev/)

# Prompt Engineering for Coding Agents

Companion to *Prompt Engineering for Coding Agents* by [Artem Istranin](https://istranin.dev/).

## Overview

Start with a FastAPI changelog that lets anyone write. Replay two recorded changes to
the same application. One prompt asks for API keys. The other points to a specification
that explains who can publish a release and how to withdraw access.

You can inspect both results without a model, an account or a real API key.
Use disposable local data only. The starting app has no authentication.

## Requirements

- Python 3.12, [uv](https://docs.astral.sh/uv/getting-started/installation/), Git and a POSIX shell.
- curl for the optional HTTP walkthrough.

## Run the example

From `prompt-engineering/` in a fresh checkout, run the original tests and prepare
each change in its own directory.

```bash
uv sync --locked
uv run pytest -q
sh scripts/prepare 1
sh scripts/prepare 2
(cd run-1 && uv run --locked pytest -q)
(cd run-2 && uv run --locked pytest -q)
```

Expect 9, 23 and 40 passing tests respectively. The two suites make different assertions.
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

In one terminal, start the second implementation with a fresh local database.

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
