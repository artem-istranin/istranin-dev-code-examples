"""The real library a code benchmark works on: pinned upstream commit + our versioned bug patches.

Reproducible from git alone: benchmark.toml pins the upstream repo and commit, and every seeded bug is
a patch file in benchmarks/<name>/bugs/. Anyone can rebuild the exact code the agents saw:

    upstream clone at `commit`  ->  git archive (no .git, no history)  ->  git apply bugs/*.patch

Nothing is pushed anywhere: the buggy code exists only in local workspaces built from these patches.
"""

import hashlib
import io
import os
import subprocess
import tarfile
from pathlib import Path

from agent_eval.config import DATA

REPOS = DATA / "repos"  # full upstream clones (gitignored)


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True, check=True).stdout


def checkout(target: dict) -> Path:
    """Full clone of the upstream repo (once), with the pinned commit available. Never modified."""
    repo = REPOS / target.name
    if not repo.exists():
        REPOS.mkdir(parents=True, exist_ok=True)
        subprocess.run(["git", "clone", "--quiet", target.repo, repo], check=True)
    try:
        git(repo, "cat-file", "-e", f"{target.commit}^{{commit}}")
    except subprocess.CalledProcessError:
        git(repo, "fetch", "--quiet", "origin")
    return repo


def commit_before(repo: Path, date: str, commit: str) -> str:
    """Last commit before `date` in the history of the pinned commit."""
    return git(repo, "rev-list", "-1", f"--before={date}", commit).strip()


def files_at(repo: Path, commit: str, folder: str) -> dict[str, str]:
    """{path: text} of every .py file under `folder` at `commit`."""
    paths = [p for p in git(repo, "ls-tree", "-r", "--name-only", commit, folder).split() if p.endswith(".py")]
    return {p: git(repo, "show", f"{commit}:{p}") for p in paths}


def export(repo: Path, commit: str, dest: Path) -> Path:
    """The source tree at `commit`, without .git (so no history and no upstream fixes to peek at)."""
    dest.mkdir(parents=True, exist_ok=True)
    archive = subprocess.run(["git", "-C", repo, "archive", commit], capture_output=True, check=True).stdout
    tarfile.open(fileobj=io.BytesIO(archive)).extractall(dest, filter="data")
    return dest


def workspace(target: dict, folder: Path, dest: Path, strip: list[str]) -> Path:
    """The agent's copy of the library: pinned commit + the benchmark's bug patch, without .git and `strip`."""
    export(checkout(target), target.commit, dest)
    apply_patches(dest, [folder / target.bugs])
    for rel in strip:
        (dest / rel).unlink(missing_ok=True)
    return dest


def bugs_version(target: dict, folder: Path) -> str:
    """Short hash of the bug patches: runs and scores record it, so results of different bug sets never mix."""
    digest = hashlib.sha256()
    for patch in sorted((folder / target.bugs).parent.glob("*.patch")):
        digest.update(patch.name.encode() + patch.read_bytes())
    return digest.hexdigest()[:12]


def apply_patches(tree: Path, patches: list[Path], reverse: bool = False) -> None:
    for patch in patches:
        subprocess.run(["git", "apply", "--whitespace=nowarn", *(["-R"] if reverse else []), patch],
                       cwd=tree, check=True, env=outside_git(tree))


def outside_git(tree: Path) -> dict:
    """Environment in which git does not see a repository around `tree`. Without it, `git apply` inside a
    gitignored folder of another repo (like data/) resolves paths against that repo and silently skips them."""
    return {**os.environ, "GIT_CEILING_DIRECTORIES": str(tree.resolve().parent)}
