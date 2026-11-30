# Sandbox for the feature-build benchmark: Rocket.Chat at the pinned commit, installed and built, plus the agents.
# The agent works in /workspace inside the image (5 GB of node_modules would be slow on a mounted folder);
# its changes are taken out as a patch against the "baseline" commit. The build context is prepared by
# `agent-eval build feature-build` (pinned source without history, without the Claude-only .claude/ folders,
# every CLAUDE.md mirrored to AGENTS.md).
FROM node:24.15-bookworm

RUN apt-get update \
 && apt-get install -y --no-install-recommends git python3 build-essential ripgrep curl ca-certificates \
 && rm -rf /var/lib/apt/lists/*

# The agents, pinned to the same versions as in docker/Dockerfile
ARG CLAUDE_CODE_VERSION=2.1.325
ARG CODEX_VERSION=0.169.0
RUN npm install -g @anthropic-ai/claude-code@${CLAUDE_CODE_VERSION} @openai/codex@${CODEX_VERSION} && corepack enable

RUN useradd --create-home agent && mkdir /workspace && chown agent /workspace
USER agent
ENV PATH=/home/agent/.meteor:$PATH CI=1
RUN curl -fsSL "https://install.meteor.com/?release=3.5.2" | sh

COPY --chown=agent workspace/ /workspace/
WORKDIR /workspace
RUN yarn install --immutable && yarn build

# Browser for Playwright tests (the sandbox has no internet at run time)
USER root
RUN cd apps/meteor && ./node_modules/.bin/playwright install-deps chromium && rm -rf /var/lib/apt/lists/*
USER agent
RUN cd apps/meteor && ./node_modules/.bin/playwright install chromium

# One commit without history: the agent's changes are `git diff baseline` at the end of the run.
# Created before the warm-up below, because the app reads the commit hash when it starts.
RUN git init -q -b main && git config user.name agent && git config user.email agent@localhost \
 && git add -A && git commit -q -m baseline

# Start the app once while the build still has internet:
# - Meteor downloads what it needs on its first run (warehouse.meteor.com), which the sandbox could not.
# - The app reports usage statistics to Rocket.Chat's cloud and keeps the token it gets back. Without that token an
#   offline workspace is "restricted" at once (no sending messages, a blocking dialog); with it, the workspace stays
#   usable for 10 days after this build. So the database of this start is kept: Rocket.Chat's initial data and the
#   token, no users and no messages.
# Anything the start generated outside .gitignore becomes part of the baseline.
RUN cd apps/meteor && (yarn dev > /tmp/warm.log 2>&1 &) \
 && ok=; for i in $(seq 1 180); do grep -q "SERVER RUNNING" /tmp/warm.log && ok=1 && break; sleep 5; done; \
    pkill -f meteor; pkill -f vite; pkill -f mongod; sleep 5; \
    if [ -z "$ok" ]; then tail -40 /tmp/warm.log; exit 1; fi; \
    rm -f /tmp/warm.log \
 && cd /workspace && git add -A && git commit -q --amend --no-edit && git tag baseline
