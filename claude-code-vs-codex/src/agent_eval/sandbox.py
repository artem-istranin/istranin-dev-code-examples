"""The sandbox: a Docker container that only sees the agent's workspace.

Inside the container the agent can do whatever it wants (no permission prompts),
but it cannot see this repo (golden answers!), your home folder or other runs.
"""

import re
import shutil
import subprocess
from pathlib import Path

from agent_eval.config import ALLOWED_HOSTS, DATA, IMAGE, ROOT

NETWORK = "agent-eval-internal"  # internal Docker network: no route to the internet
PROXY = "agent-eval-proxy"       # container and image name of the egress proxy (docker/proxy)
PROXY_URL = f"http://{PROXY}:8888"


def build_image() -> None:
    subprocess.run(["docker", "build", "-t", IMAGE, ROOT / "docker"], check=True)
    subprocess.run(["docker", "build", "-t", PROXY, ROOT / "docker" / "proxy"], check=True)


def app_source(name: str, repo_url: str, commit: str) -> Path:
    """data/repos/<name>: the app's repository with the pinned commit (fetched alone, without history)."""
    repo = DATA / "repos" / name
    git = lambda *a, check=True: subprocess.run(["git", "-C", repo, *a], capture_output=True, text=True, check=check)
    if not repo.exists():
        repo.mkdir(parents=True)
        git("init", "-q")
        git("remote", "add", "origin", repo_url)
    if git("cat-file", "-e", f"{commit}^{{commit}}", check=False).returncode:
        git("fetch", "-q", "--depth", "1", "origin", commit)
    return repo


def build_app_image(bench) -> None:
    """Feature benchmarks: the app at its pinned commit, installed and built, as the image `bench.app.image`.
    Build context data/<benchmark>/image/: the pinned source without history; the Claude-only .claude/ folders
    (skills) removed and every CLAUDE.md mirrored to AGENTS.md, so both agents get the same repository guide."""
    from agent_eval import upstream
    app = bench.app
    context = DATA / bench.name / "image"
    shutil.rmtree(context, ignore_errors=True)
    workspace = upstream.export(app_source(app.name, app.repo, app.commit), app.commit, context / "workspace")
    for folder in sorted(workspace.rglob(".claude"), reverse=True):
        shutil.rmtree(folder) if folder.is_dir() and not folder.is_symlink() else folder.unlink()
    for guide in workspace.rglob("CLAUDE.md"):
        shutil.copy(guide, guide.with_name("AGENTS.md"))
    shutil.copy(ROOT / app.dockerfile, context / "Dockerfile")
    subprocess.run(["docker", "build", "-t", app.image, context], check=True)


def start_proxy() -> None:
    """Internal network + proxy container that is on both that network and the normal one (idempotent)."""
    docker = lambda *a, check=True: subprocess.run(["docker", *a], capture_output=True, text=True, check=check)
    if docker("network", "inspect", NETWORK, check=False).returncode:
        docker("network", "create", "--internal", NETWORK)
    allow = DATA / "proxy-allow.txt"
    allow.parent.mkdir(parents=True, exist_ok=True)
    allow.write_text("".join(f"^{re.escape(h)}$\n" for h in ALLOWED_HOSTS))
    running = docker("inspect", "-f", "{{.State.Running}}", PROXY, check=False).stdout.strip() == "true"
    if running and docker("exec", PROXY, "cat", "/etc/tinyproxy/allow").stdout != allow.read_text():
        docker("rm", "-f", PROXY)  # allowlist changed: start a fresh proxy
        running = False
    if not running:
        docker("rm", "-f", PROXY, check=False)
        docker("run", "-d", "--name", PROXY, "-v", f"{allow}:/etc/tinyproxy/allow:ro", PROXY)
        docker("network", "connect", NETWORK, PROXY)


def proxy_args() -> list[str]:
    """Docker args for a container whose only way out is the proxy."""
    env = [f"{k}={PROXY_URL}" for k in ("HTTPS_PROXY", "HTTP_PROXY", "https_proxy", "http_proxy")]
    return ["--network", NETWORK, *[x for e in env for x in ("-e", e)], "-e", "NO_PROXY=localhost,127.0.0.1"]


def proxy_log(since: str) -> str:
    """Hosts requested through the proxy since `since` (an RFC 3339 time), each marked allowed or DENIED."""
    out = subprocess.run(["docker", "logs", "--since", since, PROXY], capture_output=True, text=True)
    lines = []
    for line in (out.stdout + out.stderr).splitlines():
        if m := re.search(r"Request \(file descriptor \d+\): \w+ (\S+)", line):
            lines.append(f"allowed {m.group(1)}")
        elif m := re.search(r'refused on filtered domain "([^"]+)"', line):
            lines[-1:] = [f"DENIED  {m.group(1)}"]  # the request line before it was this host
    return "".join(f"{line}\n" for line in lines)


def docker_command(name: str, workspace: Path | None, inputs: dict[Path, str], extra_args: list[str], cmd: list[str],
                   network: str = "open", image: str = IMAGE) -> list[str]:
    """workspace=None: the workspace is inside the image (feature benchmarks), nothing is mounted over it."""
    mounts = ["-v", f"{workspace}:/workspace"] if workspace else []  # read-write: where the agent works
    for host, inside in inputs.items():
        mounts += ["-v", f"{host}:/workspace/{inside}:ro"]  # read-only inputs (e.g. the dataset)
    net = {"open": [], "model-apis": proxy_args(), "none": ["--network", "none"]}[network]
    return ["docker", "run", "--rm", "-i", "--name", name, *mounts, *net, *extra_args, image, *cmd]


# Feature benchmarks: the agent's changes against the image's baseline commit, written to /out (a mounted folder).
# Run after the agent exits, or through `docker exec` when it hits the time limit.
# Left out: the mounted spec, and test artifacts (Playwright traces and videos are not code, and can be many MB).
EXCLUDE = ["SPEC.md", "test-results/", "playwright-report/", "blob-report/"]
SAVE_PATCH = ("cd /workspace && for x in " + " ".join(EXCLUDE) + "; do grep -qxF \"$x\" .git/info/exclude || "
              "echo \"$x\" >> .git/info/exclude; done; "
              "git rm -r -q --cached --ignore-unmatch " + " ".join(f"':(glob)**/{x}**'" for x in EXCLUDE[1:]) + "; "
              "git add -A && git diff --cached --binary baseline > /out/{patch}")


def with_patch(cmd: list[str], patch: str) -> list[str]:
    """Run `cmd`, then save the patch, keeping the agent's exit code."""
    return ["bash", "-c", f'"$@"; rc=$?; {SAVE_PATCH.format(patch=patch)}; exit $rc', "_", *cmd]


def save_patch(name: str, patch: str) -> None:
    subprocess.run(["docker", "exec", name, "bash", "-c", SAVE_PATCH.format(patch=patch)], capture_output=True)


def stop(name: str) -> None:
    subprocess.run(["docker", "kill", name], capture_output=True)
