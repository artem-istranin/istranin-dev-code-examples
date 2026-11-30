"""Judges & scoring: grade one run's output in two stages.

Stage 1 "golden" (cheap model): which golden answers does the output contain?
Stage 2 "scorer" (expensive model): rate the output 1-5 per rubric metric
         (e.g. correctness, unbiasedness), looking at the images too.

Each stage runs with a Claude model AND an OpenAI model; scores are averaged.
Judges run on the host as one-shot calls: they only read the run's output folder.

Result: data/runs/<run_id>/judge.json
"""

import json
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agent_eval.benchmark import ReportBenchmark, load_benchmark
from agent_eval.config import JUDGE_EFFORT, JUDGES

# Points per golden answer, multiplied by its weight. Stating something wrong costs more than staying silent.
VERDICT_POINTS = {"hit": 1.0, "partial": 0.5, "miss": 0.0, "contradicted": -2.0}


# ---------- what the judges must answer (JSON schemas) ----------

GOLDEN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["results"],
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["id", "verdict", "evidence"],
                "properties": {
                    "id": {"type": "string"},
                    "verdict": {"type": "string", "enum": list(VERDICT_POINTS)},
                    "evidence": {"type": "string"},
                },
            },
        }
    },
}


def scorer_schema(metrics: list[str]) -> dict:
    score = {
        "type": "object",
        "additionalProperties": False,
        "required": ["score", "reason"],
        "properties": {"score": {"type": "integer", "minimum": 1, "maximum": 5}, "reason": {"type": "string"}},
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["scores", "problems"],
        "properties": {
            "scores": {"type": "object", "additionalProperties": False, "required": metrics,
                       "properties": {m: score for m in metrics}},
            "problems": {"type": "array", "items": {"type": "string"}},
        },
    }


# ---------- prompts ----------

def golden_prompt(bench: ReportBenchmark, output: str) -> str:
    items = "\n".join(
        f"- {g.id} ({g.kind}): {g.statement}\n  Counts as hit if: {g.accept}" for g in bench.judging.golden
    )
    return f"""You are grading the output of an AI coding agent against golden answers.
For EVERY golden answer decide:
- hit: the output clearly states it (numbers may differ slightly, see "counts as hit")
- partial: the output touches it, but incompletely or without the key number/nuance
- miss: the output does not mention it
- contradicted: the output states something that conflicts with it
Quote the sentence from the output you based your verdict on as evidence (empty for miss).

# Golden answers
{items}

# Output to grade
{output}
"""


def scorer_prompt(bench: ReportBenchmark, output: str) -> str:
    reference = "\n".join(f"- {g.id}: {g.statement}" for g in bench.judging.golden)
    return f"""{bench.judging.rubric}

# Reference: what is known about the data
Computed by the benchmark authors on the same files the agent saw (raw rows, no deduplication).
Use it to check the report's claims:
- A number that differs because of a stated, reasonable definition (another denominator, deduplicated
  rows, an ordered funnel, session-product pairs, another time window) is not an error.
- The list is not complete. A claim that is not covered here is not wrong for that reason; judge it on
  the report's own evidence.
- Do not lower a score because the report omits an item from this list; coverage is scored separately.
- Text after "Reading:" is the authors' interpretation, not a measured fact.
When a reference item matters for a score, cite its id.

{reference}

# Task the agent was given
{bench.prompt}

# Output to grade
{output}
"""


# ---------- calling a judge model through its CLI ----------

def ask(vendor: str, model: str, prompt: str, schema: dict, cwd: Path, images: list[Path]) -> dict:
    """One-shot, read-only call. The answer must be JSON matching `schema`."""
    if vendor == "claude":
        cmd = [
            "claude", "-p", "--model", model, "--effort", JUDGE_EFFORT, "--no-session-persistence",
            "--output-format", "json", "--json-schema", json.dumps(schema),
            "--tools", "Read" if images else "",  # Read is only for looking at images
        ]
        out = subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, check=True).stdout
        result = json.loads(out)
        return result.get("structured_output") or json.loads(result["result"])

    with tempfile.TemporaryDirectory() as tmp:
        schema_file, answer_file = Path(tmp, "schema.json"), Path(tmp, "answer.json")
        schema_file.write_text(json.dumps(schema))
        cmd = [
            "codex", "exec", "-", "--model", model, "--ephemeral", "--skip-git-repo-check",
            "--sandbox", "read-only", "-c", 'web_search="disabled"', "-c", f'model_reasoning_effort="{JUDGE_EFFORT}"',
            "--output-schema", str(schema_file), "--output-last-message", str(answer_file),
        ]
        for image in images:
            cmd += ["--image", str(image)]
        subprocess.run(cmd, input=prompt, cwd=cwd, capture_output=True, text=True, check=True)
        return json.loads(answer_file.read_text())


# ---------- grading a run ----------

def is_complete(judge: dict) -> bool:
    """True if every judge of both stages answered (no errors, none missing)."""
    return all(vendor in judge.get(stage, {}) and "error" not in judge[stage][vendor]
               for stage, by_vendor in JUDGES.items() for vendor in by_vendor)


def judge_run(run_dir: Path, again: bool = False) -> dict:
    """Grade one run. Judges that already answered are kept, so a run can be finished later
    (e.g. after a usage limit); again=True asks every judge anew."""
    meta = json.loads((run_dir / "meta.json").read_text())
    bench = load_benchmark(meta["benchmark"])
    workspace = run_dir / "output"
    report = workspace / bench.output.report
    if not report.exists():
        result = {"error": f"no {bench.output.report}"}
        (run_dir / "judge.json").write_text(json.dumps(result, indent=2))
        return result
    output = report.read_text()
    images = sorted(workspace.glob(bench.output.images)) if bench.output.images else []

    previous = {}
    if (run_dir / "judge.json").exists() and not again:
        previous = json.loads((run_dir / "judge.json").read_text())
    answers: dict[str, dict] = {"golden": {}, "scorer": {}}
    for stage in answers:
        for vendor, answer in previous.get(stage, {}).items():
            if "error" not in answer and vendor in JUDGES[stage]:
                answers[stage][vendor] = answer  # already answered: keep

    jobs = {}
    with ThreadPoolExecutor() as pool:
        for vendor, model in JUDGES["golden"].items():
            if vendor not in answers["golden"]:
                jobs["golden", vendor] = pool.submit(
                    ask, vendor, model, golden_prompt(bench, output), GOLDEN_SCHEMA, workspace, []
                )
        for vendor, model in JUDGES["scorer"].items():
            if vendor not in answers["scorer"]:
                jobs["scorer", vendor] = pool.submit(
                    ask, vendor, model, scorer_prompt(bench, output), scorer_schema(bench.judging.metrics), workspace, images
                )
    for (stage, vendor), job in jobs.items():
        try:
            answers[stage][vendor] = job.result()
        except Exception as e:  # one failing judge should not lose the others
            # A failed CLI call: keep what the CLI printed (e.g. a usage limit), not just the command line.
            detail = "\n".join(x for x in (getattr(e, "stderr", None), getattr(e, "stdout", None)) if x)
            answers[stage][vendor] = {"error": (detail or str(e))[-2000:]}

    result = {"judges": JUDGES, **answers, "summary": summarize(bench, answers)}
    (run_dir / "judge.json").write_text(json.dumps(result, indent=2))
    return result


def summarize(bench: ReportBenchmark, answers: dict) -> dict:
    """Golden score = sum(weight x verdict points) / sum(weights), in %. Metrics = mean over scorers."""
    weights = {g.id: g.weight for g in bench.judging.golden}
    golden_scores = {}
    for vendor, answer in answers["golden"].items():
        if "results" in answer:
            points = sum(weights.get(r["id"], 0) * VERDICT_POINTS[r["verdict"]] for r in answer["results"])
            golden_scores[vendor] = round(100 * points / sum(weights.values()), 1)

    metrics = {}
    for m in bench.judging.metrics:
        scores = [a["scores"][m]["score"] for a in answers["scorer"].values() if "scores" in a]
        metrics[m] = round(sum(scores) / len(scores), 2) if scores else None

    return {
        "golden_score_by_judge": golden_scores,
        "golden_score": round(sum(golden_scores.values()) / len(golden_scores), 1) if golden_scores else None,
        "metrics": metrics,
    }
