# CLAUDE.md

The changelog is public: whatever is published appears on our website at once.
Every change to it must be traceable to a team member.

## Commands

- Tests: `uv run pytest`
- Lint: `uv run ruff check` and `uv run ruff format`

## Done

The finished change passes tests and lint, and meets the acceptance scenarios
of its spec, if there is one.

## Rules

- No new dependencies: we deploy with FastAPI and the standard library only.
- Schema changes must also migrate existing databases, because production
  already has data.
