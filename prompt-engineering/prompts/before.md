# CLAUDE.md

IMPORTANT: This is a production API. You MUST be extremely careful with every change.

## Workflow

ALWAYS follow these steps for every task:

1. Read every file in `src/` and `tests/` before changing anything.
2. Make the change.
3. After EVERY edit, run `uv run pytest` and `uv run ruff check`.
4. Re-read every file you changed and double-check it for mistakes.
5. Run all tests again before you finish.

## Rules

- NEVER add dependencies.
- NEVER change the database schema.
