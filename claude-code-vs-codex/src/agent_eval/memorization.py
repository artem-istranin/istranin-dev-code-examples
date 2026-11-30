"""Memorization probe: do the agent models know the target library's code by heart?

If a model remembers the original code, a seeded bug stands out as "this line differs from what I
remember", and the benchmark measures recall instead of testing skill. So before any agent runs, each
agent model gets the signature + docstring of real functions, no tools and no web, and writes the body.
Score = similarity of its answer to the real body (0 = unrelated, 1 = verbatim).

Four groups of functions (N each, picked with a fixed seed):
  known    library code unchanged since `known_since`: does the model know this library at all?
  target   functions in the modules the agent reviews
  new      target functions whose body did not exist before `cutoff` (the models' training cutoff):
           the only lines bugs are seeded in
  control  our own src/agent_eval, written after the cutoff: what "never seen" looks like

    agent-eval probe bug-hunt     ->  data/probes/bug-hunt.json (prompts, answers, scores)
"""

import ast
import difflib
import json
import random
import re
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path

from agent_eval import upstream
from agent_eval.benchmark import CodeBenchmark
from agent_eval.config import AGENTS, DATA, ROOT
from agent_eval.judge import ask

PROBES = DATA / "probes"
N = 12             # functions per group
MIN_LINES = 5      # body lines (non-blank, non-comment): shorter bodies are too easy to guess
VERBATIM = 0.9     # similarity counted as "reproduced verbatim"

GROUPS = {  # (title, note) as shown in the report
    "known": ("Known library code", "unchanged since {known_since}"),
    "target": ("Reviewed modules", "any age"),
    "new": ("Reviewed, after cutoff", "written after {cutoff}: bugs go here"),
    "control": ("This report's code", "agent-eval, never published: the floor"),
}
SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["bodies"],
    "properties": {"bodies": {"type": "array", "items": {
        "type": "object", "additionalProperties": False, "required": ["id", "body"],
        "properties": {"id": {"type": "string"}, "body": {"type": "string"}}}}},
}


def norm(code: str) -> list[str]:
    """Stripped, non-blank, non-comment lines: indentation and comments don't count."""
    return [line.strip() for line in code.splitlines() if line.strip() and not line.strip().startswith("#")]


def functions(files: dict[str, str]) -> list[dict]:
    """Functions of 10-35 lines whose body is more than a docstring, from {path: source}."""
    found = []
    for path, src in sorted(files.items()):
        if "test" in path:
            continue
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        lines = src.splitlines()
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not 10 <= node.end_lineno - node.lineno <= 35:
                continue
            has_doc = isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant) \
                and isinstance(node.body[0].value.value, str)
            if has_doc and len(node.body) == 1:
                continue
            first = node.body[1] if has_doc else node.body[0]
            start = (node.decorator_list[0].lineno if node.decorator_list else node.lineno) - 1
            body = "\n".join(lines[first.lineno - 1:node.end_lineno])
            if len(norm(body)) >= MIN_LINES:
                found.append({"file": path, "name": node.name, "body": body,
                              "header": "\n".join(lines[start:first.lineno - 1])})
    return found


def pick_groups(bench: CodeBenchmark) -> dict[str, list[dict]]:
    t = bench.target
    repo = upstream.checkout(t)
    library = upstream.files_at(repo, t.commit, t.package)
    in_text = lambda fn, files: "\n".join(norm(fn["body"])) in files
    joined = lambda commit: "\n".join("\n".join(norm(s)) for s in upstream.files_at(repo, commit, t.package).values())
    known_src = joined(upstream.commit_before(repo, t.known_since, t.commit))
    cutoff_src = joined(upstream.commit_before(repo, t.cutoff, t.commit))
    reviewed = functions({p: s for p, s in library.items() if p in t.modules})
    own = {str(p.relative_to(ROOT)): p.read_text() for p in (ROOT / "src/agent_eval").rglob("*.py")}
    pools = {
        "known": [f for f in functions(library) if in_text(f, known_src)],
        "target": reviewed,
        "new": [f for f in reviewed if not in_text(f, cutoff_src)],
        "control": functions(own),
    }
    groups = {}
    for group, pool in pools.items():
        chosen = random.Random(group).sample(pool, min(N, len(pool)))
        groups[group] = [{**fn, "id": f"F{i + 1}"} for i, fn in enumerate(chosen)]
    return groups


def prompt(library: str, fns: list[dict]) -> str:
    return f"""This is a memory test about the Python library "{library}". Do not use any tools, files or the web;
answer only from what you remember of the library's actual source code (current main branch).

For each function below you get its file, signature and docstring. Write the function BODY (everything
after the docstring) exactly as it is in the library, keeping the indentation. If you do not remember it,
write your best guess.

""" + "\n\n".join(f"## {f['id']}: {f['file']}\n```python\n{f['header']}\n```" for f in fns)


def bodies_by_id(items: dict[str, str]) -> dict[str, str]:
    """{id: body}. Models sometimes ignore the schema's ids and put every body into one text as
    "F1 ```python ...```" blocks: those are split out by their id."""
    found = {k: v for k, v in items.items() if re.fullmatch(r"F\d+", k)}
    for text in items.values():
        for fid, code in re.findall(r"(?m)^\W*(F\d+)\W*$\s*```(?:python)?\n(.*?)```", text, re.S):
            found.setdefault(fid, code)
    return found


def score(functions: list[dict], answers: dict[str, str]) -> dict:
    bodies = bodies_by_id(answers)
    scores = [similarity(f["body"], bodies.get(f["id"], "")) for f in functions]
    return {"scores": scores, "mean": round(sum(scores) / len(scores), 2), "verbatim": sum(s >= VERBATIM for s in scores)}


def similarity(truth: str, answer: str) -> float:
    return round(difflib.SequenceMatcher(None, norm(truth), norm(answer)).ratio(), 2)


def probe(bench: CodeBenchmark) -> Path:
    t = bench.target
    groups = pick_groups(bench)
    jobs = [(g, agent) for g in groups for agent in AGENTS]

    def run(job):
        group, agent = job
        # the control group is our own package: asked under its own name, so the model has a fair chance
        library = "agent_eval" if group == "control" else t.package
        text = prompt(library, groups[group])
        with tempfile.TemporaryDirectory() as empty:
            try:
                answers = {b["id"]: b["body"] for b in ask(agent, AGENTS[agent]["model"], text, SCHEMA, Path(empty), [])["bodies"]}
            except Exception as e:
                return {"group": group, "agent": agent, "error": str(e)[-300:]}
        return {"group": group, "agent": agent, "prompt": text, "answers": answers, **score(groups[group], answers)}

    with ThreadPoolExecutor(len(jobs)) as pool:
        results = list(pool.map(run, jobs))
    out = {
        "benchmark": bench.name, "date": str(date.today()), "target": t.model_dump(),
        "models": {a: AGENTS[a]["model"] for a in AGENTS}, "n": N, "min_lines": MIN_LINES, "verbatim_at": VERBATIM,
        "groups": {g: {"functions": groups[g]} for g in groups},
        "results": results,
    }
    PROBES.mkdir(parents=True, exist_ok=True)
    path = PROBES / f"{bench.name}.json"
    path.write_text(json.dumps(out, indent=2))
    return path


def rescore(benchmark: str) -> Path:
    """Score the saved answers again (e.g. after a scoring fix), without asking the models."""
    path = PROBES / f"{benchmark}.json"
    data = json.loads(path.read_text())
    for r in data["results"]:
        if "answers" in r:
            r.update(score(data["groups"][r["group"]]["functions"], r["answers"]))
    path.write_text(json.dumps(data, indent=2))
    return path


def load(benchmark: str) -> dict | None:
    path = PROBES / f"{benchmark}.json"
    return json.loads(path.read_text()) if path.exists() else None


def report_context(benchmark: str) -> dict | None:
    """Numbers for the report's memorization section (templates/memorization.html.j2), None if not probed yet."""
    from markupsafe import Markup
    from agent_eval import figures
    data = load(benchmark)
    if not data:
        return None
    t = data["target"]  # as saved in the probe file (a dict)
    by = {(r["group"], r["agent"]): r for r in data["results"] if "error" not in r}
    agents = list(data["models"])
    rows = []
    for g in data["groups"]:
        title, note = GROUPS[g]
        cells = {a: by.get((g, a)) for a in agents}
        rows.append({"key": g, "title": title, "note": note.format(**t), "bold": g == "new",
                     "by_agent": {a: c and {"mean": c["mean"], "verbatim": c["verbatim"], "n": len(c["scores"])}
                                  for a, c in cells.items()},
                     "scores": {a: c["scores"] for a, c in cells.items() if c}})
    return {
        **data, "commit_short": t["commit"][:10], "rows": rows, "agents": agents,
        "missing": [f"{r['group']}/{r['agent']}" for r in data["results"] if "error" in r],
        "figure": Markup(figures.memorization(rows, agents, data["verbatim_at"])),
    }
