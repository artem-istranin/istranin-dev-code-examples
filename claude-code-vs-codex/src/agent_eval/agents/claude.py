"""Claude Code adapter."""

import json
import os
from pathlib import Path


def command(model: str, effort: str) -> list[str]:
    """Headless Claude Code. The prompt arrives on stdin."""
    return [
        "claude", "-p",
        "--model", model,
        "--effort", effort,
        "--dangerously-skip-permissions",  # no approval prompts: the container is the sandbox
        "--disallowedTools", "WebSearch,WebFetch",  # no looking things up online
        "--output-format", "stream-json", "--verbose",  # full transcript as JSON lines
    ]


def credentials(tmp: Path) -> list[str]:
    """Docker args that log Claude Code in. Create the token once with `claude setup-token`."""
    for var in ["CLAUDE_CODE_OAUTH_TOKEN", "ANTHROPIC_API_KEY"]:
        if os.environ.get(var):
            return ["-e", var]  # passes the variable's value from this shell into the container
    raise SystemExit("Claude needs CLAUDE_CODE_OAUTH_TOKEN (run `claude setup-token`) or ANTHROPIC_API_KEY")


def usage(transcript: Path) -> dict:
    """Totals from the last event of the stream ("result"). Its `modelUsage` covers the whole session (all
    models); its `usage` can cover only the last part of a long session, so it is the fallback."""
    for line in reversed(transcript.read_text().splitlines()):
        event = json.loads(line) if line.startswith("{") else {}
        if event.get("type") != "result":
            continue
        if models := event.get("modelUsage"):
            total = lambda key: sum(m.get(key, 0) for m in models.values())  # noqa: E731
            return {
                "input_tokens": total("inputTokens") + total("cacheCreationInputTokens"),
                "cached_input_tokens": total("cacheReadInputTokens"),
                "output_tokens": total("outputTokens"),
                "cost_usd": round(total("costUSD"), 4),  # list price; you may be on a subscription
            }
        u = event.get("usage", {})
        return {
            "input_tokens": u.get("input_tokens", 0) + u.get("cache_creation_input_tokens", 0),
            "cached_input_tokens": u.get("cache_read_input_tokens", 0),
            "output_tokens": u.get("output_tokens", 0),
            "cost_usd": event.get("total_cost_usd"),
        }
    return {}
