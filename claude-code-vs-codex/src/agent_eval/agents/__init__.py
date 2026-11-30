"""Agent adapters. Each module answers three questions for its CLI:

    command(model, effort) -> how to start it headless (prompt on stdin)
    credentials(tmp)       -> docker args that log it in inside the sandbox
    usage(transcript)      -> tokens / cost from its JSON event stream

Adding another agent (e.g. Gemini CLI) = one more module + one line in ADAPTERS.
"""

from agent_eval.agents import claude, codex

ADAPTERS = {"claude": claude, "codex": codex}
