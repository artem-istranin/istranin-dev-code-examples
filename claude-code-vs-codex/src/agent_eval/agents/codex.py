"""Codex CLI adapter."""

import json
import shutil
from pathlib import Path


def command(model: str, effort: str) -> list[str]:
    """Headless Codex. The prompt arrives on stdin ("-")."""
    return [
        "codex", "exec", "-",
        "--model", model,
        "-c", f'model_reasoning_effort="{effort}"',
        "--dangerously-bypass-approvals-and-sandbox",  # no approval prompts: the container is the sandbox
        "-c", 'web_search="disabled"',  # no looking things up online (it is ON by default!)
        "--skip-git-repo-check",
        "--json",  # full transcript as JSON lines
    ]


def credentials(tmp: Path) -> list[str]:
    """Docker args that log Codex in: a throwaway copy of ~/.codex/auth.json (nothing else)."""
    auth = Path.home() / ".codex" / "auth.json"
    if not auth.exists():
        raise SystemExit("Codex is not logged in: run `codex login` first")
    home = tmp / "codex-home"
    home.mkdir()
    shutil.copy(auth, home / "auth.json")
    return ["-v", f"{home}:/home/agent/.codex"]


def usage(transcript: Path) -> dict:
    """Codex reports usage per turn ("turn.completed"); add them up."""
    total = {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, "cost_usd": None}
    for line in transcript.read_text().splitlines():
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("type") == "turn.completed":
            u = event.get("usage", {})
            total["input_tokens"] += u.get("input_tokens", 0) - u.get("cached_input_tokens", 0)
            total["cached_input_tokens"] += u.get("cached_input_tokens", 0)
            total["output_tokens"] += u.get("output_tokens", 0)
    return total
