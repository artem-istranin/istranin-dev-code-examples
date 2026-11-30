# The sandbox every agent runs in. Same image for every agent = same tools for everyone.
# Build: uv run agent-eval build
FROM python:3.12-slim

RUN apt-get update \
 && apt-get install -y --no-install-recommends nodejs npm git ripgrep curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The agents (pinned to the versions we compare)
ARG CLAUDE_CODE_VERSION=2.1.325
ARG CODEX_VERSION=0.169.0
RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} @openai/codex@${CODEX_VERSION}

# A typical data/dev toolbox, preinstalled so nobody wastes time on setup
RUN pip install --no-cache-dir pandas numpy duckdb pyarrow matplotlib seaborn scipy pytest

# Agents refuse to skip permissions as root, and they should not be root anyway
RUN useradd --create-home agent
USER agent
WORKDIR /workspace
