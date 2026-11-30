"""Report: the comparison as a short arXiv-style paper (static HTML, no JavaScript).

data/runs/<benchmark>.html   the paper: abstract, setup, results, limitations, task prompt
data/runs/<id>/report.html   supplement per run: judge verdicts, scorer reasons, the agent's report

Python computes the numbers; the Jinja2 templates in templates/ lay them out:

    paper_context()       ->  templates/paper.html.j2
    supplement_context()  ->  templates/supplement.html.j2
    (both extend templates/base.html.j2, which inlines templates/paper.css)

Every number on the page is read from meta.json / judge.json of the runs.
"""

import base64
import json
import re
from datetime import datetime
from pathlib import Path
from statistics import mean

import markdown
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from agent_eval import figures, memorization, testscore, upstream
from agent_eval.benchmark import CodeBenchmark, FeatureBenchmark, ReportBenchmark, load_benchmark
from agent_eval.config import AGENTS, BENCHMARKS, JUDGE_EFFORT, JUDGES, RUNS
from agent_eval.figures import style
from agent_eval.judge import VERDICT_POINTS, golden_prompt, scorer_prompt, summarize

VERDICT_MARK = {"hit": "✓", "partial": "½", "miss": "·", "contradicted": "✗"}


# ---------------------------------------------------------------- templates

def num(value, digits: int = 1) -> str:
    """12345.6 -> '12,346' (digits=0); None -> '–'."""
    return "–" if value is None else f"{value:,.{digits}f}"


env = Environment(loader=FileSystemLoader(Path(__file__).parent / "templates"),
                  autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
env.filters["num"] = num
LIST_ITEM = re.compile(r"\s*([-*+]|\d+[.)])\s")


def prompt_markdown(text: str) -> Markup:
    """A prompt as HTML. Prompts are markdown written for models, which read a list right after a line of text as a list;
    Python-Markdown needs a blank line before it, so one is added (outside code blocks). The text is otherwise unchanged."""
    out, fence = [], False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fence = not fence
        elif (not fence and LIST_ITEM.match(line) and out and out[-1].strip() and not LIST_ITEM.match(out[-1])
              and not out[-1].startswith((" ", "\t"))):
            out.append("")
        out.append(line)
    return Markup(markdown.markdown("\n".join(out), extensions=["fenced_code", "tables", "sane_lists"]))


env.filters["markdown"] = prompt_markdown


# ---------------------------------------------------------------- data

def load_runs(benchmark: str) -> list[dict]:
    """All runs of a benchmark, ordered by agent (as in config.AGENTS), then by time."""
    bench = load_benchmark(benchmark)
    runs = []
    for meta_file in sorted(RUNS.glob("*/meta.json")):
        meta = json.loads(meta_file.read_text())
        if meta["benchmark"] != benchmark:
            continue
        judge_file = meta_file.parent / "judge.json"
        judge = json.loads(judge_file.read_text()) if judge_file.exists() else {}
        # Scores are recomputed from the stored verdicts, so a change to the scoring
        # (e.g. VERDICT_POINTS or golden weights) needs no new judge calls.
        summary = summarize(bench, judge) if "golden" in judge and "scorer" in judge else None
        runs.append({"dir": meta_file.parent, "meta": meta, "judge": judge, "summary": summary})
    rank = {a: i for i, a in enumerate(AGENTS)}
    runs.sort(key=lambda r: (rank.get(r["meta"]["agent"], len(rank)), r["meta"]["run_id"]))
    # "Claude Code 1", "Claude Code 2", ... numbered per agent
    for r in runs:
        same = [x for x in runs if x["meta"]["agent"] == r["meta"]["agent"]]
        r["label"] = f'{style(r["meta"]["agent"])["label"]} {same.index(r) + 1}'
    return runs


def agent_info(agent: str) -> dict:
    """What the templates need to draw an agent: name, colour, marker shape, model."""
    s, cfg = style(agent), AGENTS.get(agent, {})
    return {"key": agent, "label": s["label"], "color": s["color"], "circle": s["marker"] == "circle",
            "model": cfg.get("model", "?"), "effort": cfg.get("effort", "?")}


def combined_verdict(judge: dict, golden_id: str) -> tuple[str, str]:
    """Both judges' verdicts merged into one cell: (verdict, tooltip)."""
    verdicts, notes = [], []
    for vendor, answer in judge.get("golden", {}).items():
        for r in answer.get("results", []):
            if r["id"] == golden_id:
                verdicts.append(r["verdict"])
                notes.append(f"{vendor} judge: {r['verdict']}. {r['evidence']}")
    if not verdicts:
        return "", "not judged"
    if "contradicted" in verdicts:
        return "contradicted", "\n".join(notes)
    points = mean(VERDICT_POINTS[v] for v in verdicts)
    return ("hit" if points == 1 else "miss" if points == 0 else "partial"), "\n".join(notes)


def tokens_k(meta: dict) -> dict:
    """Fresh input, cached input and output tokens, in thousands."""
    u = meta.get("usage", {})
    return {"fresh": u.get("input_tokens", 0) / 1e3, "cached": u.get("cached_input_tokens", 0) / 1e3,
            "output": u.get("output_tokens", 0) / 1e3}


# ---------------------------------------------------------------- the paper

def judge_prompts(bench: ReportBenchmark) -> dict:
    """The judges' prompts exactly as judge.py builds them; only the per-run parts are placeholders.
    They are Markdown and rendered like the task prompt. Placeholders use ⟨⟩, since <...> would be read as HTML."""
    output = f"*⟨the agent's {bench.output.report}, as written⟩*"
    without_task = bench.model_copy(update={"prompt": "*⟨the task prompt from Appendix A⟩*"})
    golden = golden_prompt(bench, output)
    # Display only: put each golden answer's "counts as hit" rule on its own line (Markdown would join them).
    golden = golden.replace("\n  Counts as hit if:", "  \n  *Counts as hit if:*")
    golden = golden.replace("decide:\n-", "decide:\n\n-").replace("\nQuote the", "\n\nQuote the")
    return {"golden": golden, "scorer": scorer_prompt(without_task, output)}


def paper_context(bench: ReportBenchmark, runs: list[dict]) -> dict:
    judged = [r for r in runs if r["summary"]]
    keys = list(AGENTS) + sorted({r["meta"]["agent"] for r in runs} - set(AGENTS))

    # per agent: run count, golden scores, rubric scores, minutes
    agents = []
    for key in keys:
        mine = [r for r in judged if r["meta"]["agent"] == key]
        golden = [r["summary"]["golden_score"] for r in mine if r["summary"]["golden_score"] is not None]
        metrics = {m: [r["summary"]["metrics"][m] for r in mine if r["summary"]["metrics"].get(m) is not None]
                   for m in bench.judging.metrics}
        versions = sorted({r["meta"].get("cli_version", "") for r in runs if r["meta"]["agent"] == key})
        agents.append({
            **agent_info(key),
            "versions": ", ".join(versions) or "–",
            "n": len(mine),
            "golden": golden,
            "metrics": metrics,
            "golden_mean": mean(golden) if golden else None,
            "rubric_mean": mean(v for vals in metrics.values() for v in vals) if golden else None,
            "minutes": mean(r["meta"]["duration_min"] for r in mine) if golden else None,
        })

    # judge agreement: Claude judge (x) vs OpenAI judge (y), per run and per rubric metric
    pts_golden, pts_rubric, gaps = [], [], []
    for r in judged:
        a, label = r["meta"]["agent"], r["label"]
        by = r["summary"].get("golden_score_by_judge", {})
        if "claude" in by and "codex" in by:
            pts_golden.append((a, by["claude"], by["codex"], f"{label}: Claude judge {by['claude']}%, OpenAI judge {by['codex']}%"))
        c, o = (r["judge"].get("scorer", {}).get(v, {}) for v in ("claude", "codex"))
        if "scores" in c and "scores" in o:
            for m in bench.judging.metrics:
                cs, os_ = c["scores"][m]["score"], o["scores"][m]["score"]
                gaps.append(os_ - cs)
                pts_rubric.append((a, cs, os_, f"{label} · {m}: Claude {cs}, OpenAI {os_}"))

    # Table 2: one row per golden answer, one cell per judged run
    golden_rows, all_found, none_found = [], [], []
    for g in bench.judging.golden:
        cells = []
        for r in judged:
            verdict, note = combined_verdict(r["judge"], g.id)
            cells.append({"verdict": verdict, "note": note, "mark": VERDICT_MARK.get(verdict, "")})
        verdicts = [c["verdict"] for c in cells]
        if verdicts and all(v == "hit" for v in verdicts):
            all_found.append(g.id)
        if verdicts and all(v in ("miss", "contradicted") for v in verdicts):
            none_found.append(g.id)
        golden_rows.append({"id": g.id, "title": g.title, "kind": g.kind,
                            "weight": g.weight, "cells": cells})

    # Table 3: mean score each judge gave each agent (does a vendor favour its own agent?)
    judge_matrix = []
    for stage, name in (("golden", "Golden judge"), ("scorer", "Rubric scorer")):
        for vendor in JUDGES[stage]:
            values = {}
            for a in agents:
                mine = [r for r in judged if r["meta"]["agent"] == a["key"]]
                if stage == "golden":
                    vals = [r["summary"]["golden_score_by_judge"][vendor] for r in mine
                            if vendor in r["summary"].get("golden_score_by_judge", {})]
                else:
                    vals = [mean(s["score"] for s in r["judge"]["scorer"][vendor]["scores"].values()) for r in mine
                            if "scores" in r["judge"].get("scorer", {}).get(vendor, {})]
                values[a["key"]] = mean(vals) if vals else None
            judge_matrix.append({"stage": stage, "name": name, "vendor": vendor, "by_agent": values,
                                 "complete": None not in values.values(), "digits": 1 if stage == "golden" else 2})

    # Table 4: one row per run
    run_rows = []
    for r in runs:
        s = r["summary"]
        run_rows.append({
            "agent": agent_info(r["meta"]["agent"]), "label": r["label"], "folder": r["dir"].name,
            "status": r["meta"]["status"], "minutes": r["meta"]["duration_min"], "tokens": tokens_k(r["meta"]),
            "golden": s["golden_score"] if s else None,
            "rubric": mean(v for v in s["metrics"].values() if v is not None) if s else None,
        })

    # Table 4, last rows: the mean of every column per agent
    avg = lambda vals: mean(v) if (v := [x for x in vals if x is not None]) else None  # noqa: E731
    run_means = []
    for a in agents:
        mine = [row for row in run_rows if row["agent"]["key"] == a["key"]]
        if mine:
            run_means.append({"agent": agent_info(a["key"]), "n": len(mine), "minutes": avg(r["minutes"] for r in mine),
                              "tokens": {k: avg(r["tokens"][k] for r in mine) for k in ("fresh", "cached", "output")},
                              "golden": avg(r["golden"] for r in mine), "rubric": avg(r["rubric"] for r in mine)})

    counts = {a["key"]: a["n"] for a in agents}
    dates = [datetime.strptime(r["meta"]["run_id"][:8], "%Y%m%d") for r in runs] or [datetime.now()]
    return {
        "run_means": run_means,
        "bench": bench,
        "names": " and ".join(a["label"] for a in agents),
        "date": max(dates).strftime("%-d %B %Y"),
        "agents": agents,
        "judges": JUDGES,
        "judge_effort": JUDGE_EFFORT,
        "max_n": max(counts.values(), default=0),
        "total_weight": sum(g.weight for g in bench.judging.golden),
        "judge_matrix": judge_matrix,
        "gaps": {"total": len(gaps), "above": sum(d > 0 for d in gaps),
                 "below": sum(d < 0 for d in gaps), "equal": sum(d == 0 for d in gaps)},
        "judged": [{"label": r["label"], "number": r["label"].rsplit(" ", 1)[1],
                    "golden": r["summary"]["golden_score"]} for r in judged],
        "judged_groups": [{"agent": a, "n": a["n"]} for a in agents if a["n"]],
        "golden_rows": golden_rows,
        "all_found": all_found,
        "none_found": none_found,
        "runs": run_rows,
        "judge_prompts": judge_prompts(bench),
        "figures": {  # SVG strings from figures.py, inserted as they are
            "scores": Markup(figures.scores(keys, {a["key"]: a["golden"] for a in agents}, bench.judging.metrics,
                                            {a["key"]: a["metrics"] for a in agents}, counts)),
            "judges": Markup(figures.judges(pts_golden, pts_rubric, keys, counts)),
        },
    }


# ---------------------------------------------------------------- supplement per run

def render_agent_report(report: Path) -> str:
    """The agent's markdown as HTML, with images embedded so the file is self-contained."""
    html = markdown.markdown(report.read_text(), extensions=["tables", "fenced_code"])

    def embed(match: re.Match) -> str:
        img = report.parent / match.group(1)
        if not img.is_file():
            return match.group(0)
        return f'src="data:image/png;base64,{base64.b64encode(img.read_bytes()).decode()}"'

    return re.sub(r'src="([^"]+\.png)"', embed, html)


def supplement_context(bench: ReportBenchmark, run: dict) -> dict:
    judge, summary = run["judge"], run["summary"] or {}
    golden = judge.get("golden", {})
    scorer = judge.get("scorer", {})

    # Table S2: per golden answer, each judge's verdict and quoted evidence (None if the judge failed)
    golden_rows = []
    for g in bench.judging.golden:
        verdicts = []
        for answer in golden.values():
            r = next((x for x in answer.get("results", []) if x["id"] == g.id), None)
            verdicts.append(r and {**r, "mark": VERDICT_MARK[r["verdict"]]})
        golden_rows.append({"id": g.id, "title": g.title, "verdicts": verdicts})

    report_file = run["dir"] / "output" / bench.output.report
    return {
        "bench": bench,
        "label": run["label"],
        "meta": {"cli_version": "", **run["meta"]},
        "agent": agent_info(run["meta"]["agent"]),
        "usage": {"input_tokens": 0, "cached_input_tokens": 0, "output_tokens": 0, **run["meta"].get("usage", {})},
        "summary": {"golden_score": summary.get("golden_score"),
                    "golden_score_by_judge": summary.get("golden_score_by_judge", {})},
        "golden_vendors": list(golden),
        "golden_rows": golden_rows,
        "scorer": {v: {"scores": a.get("scores"), "error": a.get("error")} for v, a in scorer.items()},
        "problems": [(v, p) for v, a in scorer.items() for p in a.get("problems", [])],
        "agent_report": Markup(render_agent_report(report_file)) if report_file.exists() else None,
    }


# ---------------------------------------------------------------- build

SOURCE_LABEL = {"reverted-fix": "Real bug (fix undone)", "mutant": "Small change (mutant)", "handmade": "Hand-made"}
SOURCE_SHORT = {"reverted-fix": "Real bugs", "mutant": "Small changes", "handmade": "Hand-made"}  # figure labels


def stop_reason(run_dir: Path) -> str:
    """Why an unfinished run stopped, in a few words (from the end of its transcript)."""
    text = (run_dir / "transcript.jsonl").read_text()[-4000:] if (run_dir / "transcript.jsonl").exists() else ""
    return "usage limit reached" if "usage limit" in text.lower() else "stopped early"


def code_paper_context(bench: CodeBenchmark) -> dict:
    """Code benchmarks (with a [target]): setup, memorization check, and the scores of every run."""
    memo = memorization.report_context(bench.name)
    if memo:
        memo["agent_infos"] = [agent_info(a) for a in memo["agents"]]
        memo["example_prompt"] = next((r["prompt"] for r in memo["results"] if r["group"] == "new" and "prompt" in r), "")
    version = upstream.bugs_version(bench.target, bench.folder)
    bug_list = testscore.bugs(bench)

    # runs scored against the current bug set (others were made with another version of the bugs)
    # Counted: finished runs (status ok) scored against the current bug set. Unfinished runs (e.g. a usage
    # limit hit mid-run) are named in the paper but not counted; runs on other bug sets are left out.
    runs, unfinished = [], []
    for r in load_runs(bench.name):
        score_file = r["dir"] / "score.json"
        score = json.loads(score_file.read_text()) if score_file.exists() else {}
        if r["meta"].get("bugs_version") != version or "per_bug" not in score:
            continue
        if r["meta"]["status"] == "ok":
            runs.append({**r, "score": score})
        else:
            unfinished.append({"run_id": r["meta"]["run_id"], "agent": agent_info(r["meta"]["agent"])["label"],
                               "status": r["meta"]["status"], "minutes": r["meta"]["duration_min"],
                               "reason": stop_reason(r["dir"])})

    agents = []
    for key in AGENTS:
        mine = [r for r in runs if r["meta"]["agent"] == key]
        info = agent_info(key)
        info.update(n=len(mine), runs=mine,
                    detection=[r["score"]["detection"] for r in mine],
                    minutes=mean(r["meta"]["duration_min"] for r in mine) if mine else None,
                    versions=", ".join(sorted({r["meta"].get("cli_version", "").split(" ")[0] for r in mine})) or "–")
        info["detection_mean"] = mean(info["detection"]) if mine else None
        agents.append(info)

    def pct(rs: list[dict], ids: list[str]) -> list[float]:
        return [100 * sum(r["score"]["per_bug"][i]["caught"] for i in ids) / len(ids) for r in rs]

    groups = []
    for source in ("reverted-fix", "mutant", "handmade"):
        ids = [b["id"] for b in bug_list if b["source"] == source]
        groups.append((f"{SOURCE_SHORT[source]}\nn = {len(ids)}",
                       {a["key"]: pct(a["runs"], ids) for a in agents if a["runs"]}))

    bug_rows = [{"id": b["id"], "source": SOURCE_LABEL[b["source"]], "short": SOURCE_SHORT[b["source"]].removesuffix("s"),
                 "kind": b["kind"],
                 "module": b["files"][0].rsplit("/", 1)[-1], "what": b["what"], "url": b.get("url"),
                 "by_agent": {a["key"]: [r["score"]["per_bug"][b["id"]]["caught"] for r in a["runs"]] for a in agents}}
                for b in bug_list]
    run_rows = [{"label": r["label"], "agent": agent_info(r["meta"]["agent"]), "minutes": r["meta"]["duration_min"],
                 "tokens": tokens_k(r["meta"]), "tests": r["score"]["tests"], "caught": r["score"]["caught"],
                 "bugs": r["score"]["bugs"], "detection": r["score"]["detection"],
                 "upstream_failures": r["score"]["false_alarms"]}
                for r in runs]
    run_means = [{"agent": agent_info(a["key"]), "minutes": mean(r["minutes"] for r in mine),
                  "output": mean(r["tokens"]["output"] for r in mine), "tests": mean(r["tests"] for r in mine),
                  "caught": mean(r["caught"] for r in mine), "bugs": mine[0]["bugs"],
                  "detection": mean(r["detection"] for r in mine),
                  "upstream_failures": mean(len(r["upstream_failures"]) for r in mine)}
                 for a in agents if (mine := [r for r in run_rows if r["agent"]["key"] == a["key"]])]
    counts = {a["key"]: a["n"] for a in agents}
    dates = [datetime.strptime(r["meta"]["run_id"][:8], "%Y%m%d") for r in runs] or [datetime.now()]
    return {
        "bench": bench, "names": " and ".join(a["label"] for a in agents), "date": max(dates).strftime("%-d %B %Y"),
        "commit_date": datetime.strptime(upstream.git(upstream.checkout(bench.target), "log", "-1", "--format=%cs",
                                                      bench.target.commit).strip(), "%Y-%m-%d").strftime("%-d %B %Y"),
        "cutoff_date": datetime.strptime(bench.target.cutoff, "%Y-%m-%d").strftime("%-d %B %Y"),
        "model_cutoffs": " and ".join(f'{bench.target.model_cutoffs.get(a["key"], "?")} for {a["model"]} ({a["label"]})'
                                      for a in agents),
        "memo": memo, "version": version, "bugs": bug_list, "agents": agents, "max_n": max(counts.values(), default=0),
        "bug_rows": bug_rows, "runs": run_rows, "run_means": run_means, "unfinished": unfinished,
        "kinds": {k: sum(b["kind"] == k for b in bug_list) for k in ("silent", "cemented")},
        "sources": {SOURCE_LABEL[k]: sum(b["source"] == k for b in bug_list) for k in SOURCE_LABEL},
        "figures": {"detection": Markup(figures.detection([a["key"] for a in agents],
                                                          {a["key"]: a["detection"] for a in agents if a["runs"]},
                                                          groups, counts))},
    }


def build_report(benchmark: str) -> Path:
    bench = load_benchmark(benchmark)
    out = RUNS / f"{bench.name}.html"
    if isinstance(bench, FeatureBenchmark):
        RUNS.mkdir(parents=True, exist_ok=True)
        out.write_text(env.get_template("feature_paper.html.j2").render(feature_paper_context(bench)))
        return out
    if isinstance(bench, CodeBenchmark):  # code benchmark: its own paper (for now setup + memorization check)
        RUNS.mkdir(parents=True, exist_ok=True)
        out.write_text(env.get_template("code_paper.html.j2").render(code_paper_context(bench)))
        return out
    runs = load_runs(benchmark)
    for run in runs:
        html = env.get_template("supplement.html.j2").render(supplement_context(bench, run))
        (run["dir"] / "report.html").write_text(html)
    out.write_text(env.get_template("paper.html.j2").render(paper_context(bench, runs)))
    return out


# ---------------------------------------------------------------- the introduction to all benchmarks

def build_intro() -> Path:
    """data/runs/index.html: why these benchmarks, the setup they share, and one row per benchmark with its paper."""
    benches = [load_benchmark(f.parent.name) for f in BENCHMARKS.glob("*/benchmark.toml")]
    metas = [json.loads(f.read_text()) for f in RUNS.glob("*/meta.json")]
    metas = [m for m in metas if m["status"] in ("ok", "timeout")]
    first = {b.name: min((m["run_id"] for m in metas if m["benchmark"] == b.name), default="~") for b in benches}
    benches.sort(key=lambda b: first[b.name])  # in the order they were run
    rows = [{"bench": b, "kind": type(b).__name__, "paper": (RUNS / f"{b.name}.html").exists(),
             "runs": {a: sum(m["benchmark"] == b.name and m["agent"] == a for m in metas) for a in AGENTS}}
            for b in benches]
    agents = []
    for key, cfg in AGENTS.items():
        mine = [m for m in metas if m["agent"] == key]
        other = {b.name: b.models[key] for b in benches if key in b.models}  # a benchmark may use another model
        agents.append({**agent_info(key), "versions": ", ".join(sorted({v.group() for m in mine if (v := re.search(r"\d+\.\d+\.\d+", m.get("cli_version", "")))})) or "–",
                       "exceptions": [(next(b for b in benches if b.name == n), model) for n, model in other.items()]})
    steps = [("Task", "benchmark folder", "prompt + inputs"), ("Agent", "Docker sandbox", "Claude Code, Codex"),
             ("Output", "what it made", "transcript, time, tokens"), ("Scoring", "tests or judges", "one judge per vendor"),
             ("Paper", "one per benchmark", "results, limitations")]
    dates = [datetime.strptime(m["run_id"][:8], "%Y%m%d") for m in metas] or [datetime.now()]
    RUNS.mkdir(parents=True, exist_ok=True)
    out = RUNS / "index.html"
    out.write_text(env.get_template("index.html.j2").render(
        rows=rows, agents=agents, names=" and ".join(a["label"] for a in agents),
        date=max(dates).strftime("%-d %B %Y"), pipeline=Markup(figures.pipeline(steps))))
    return out


# ---------------------------------------------------------------- feature benchmarks

REQ_GROUPS = {"FR": "Functional", "IF": "Interfaces", "NF": "Non-functional", "DM": "Domain model"}


def spec_requirements(spec: str) -> list[dict]:
    """Every requirement of SPEC.md: id, group, its EARS sentence and the short name of its scenario (section 4)."""
    names = dict(re.findall(r"^\s*Scenario: ((?:FR|IF|NF|DM)-\d+) (.+)$", spec, re.M))
    reqs = [{"id": rid, "group": REQ_GROUPS[rid[:2]], "text": re.sub(r"\*\*", "", text).strip(), "name": names.get(rid, "")}
            for rid, text in re.findall(r"^- \*\*((?:FR|IF|NF|DM)-\d+)\*\*(?: \([^)]*\))?: (.+)$", spec, re.M)]
    return reqs


def feature_paper_context(bench: FeatureBenchmark) -> dict:
    """Feature benchmarks: setup, then per run the requirements its build meets and the judges' code review."""
    from agent_eval.featurescore import EXISTING_TESTS, REVIEW_CRITERIA, REVIEW_DOCS, patch_stats, review_prompt

    reqs = spec_requirements(bench.spec)
    runs, unfinished = [], []
    for r in load_runs(bench.name):
        score_file, review_file = r["dir"] / "score.json", r["dir"] / "review.json"
        score = json.loads(score_file.read_text()) if score_file.exists() else {}
        review = json.loads(review_file.read_text()) if review_file.exists() else {}
        if r["meta"]["status"] not in ("ok", "timeout") or "requirements" not in score:
            unfinished.append({"agent": agent_info(r["meta"]["agent"])["label"], "status": r["meta"]["status"],
                               "minutes": r["meta"]["duration_min"],
                               "reason": score.get("error") or stop_reason(r["dir"])})
            continue
        patch_file = r["dir"] / "output" / bench.output.patch
        stats = patch_stats(patch_file.read_text() if patch_file.exists() else "")
        runs.append({**r, "score": score, "review": review, "stats": stats})

    agents = []
    for key in AGENTS:
        mine = [r for r in runs if r["meta"]["agent"] == key]
        info = agent_info(key)
        if models := sorted({r["meta"]["model"] for r in mine}):  # the model the runs used (a benchmark may override it)
            info["model"] = ", ".join(models)
        info.update(n=len(mine), runs=mine, met=[r["score"]["percent"] for r in mine],
                    minutes=mean(r["meta"]["duration_min"] for r in mine) if mine else None,
                    review={c: mean(v) if (v := [r["review"]["mean"][c] for r in mine if c in r["review"].get("mean", {})]) else None
                            for c in REVIEW_CRITERIA})
        info["met_mean"] = mean(info["met"]) if mine else None
        scored = [v for v in info["review"].values() if v is not None]
        info["review_mean"] = mean(scored) if scored else None
        agents.append(info)

    criteria = {c: c.capitalize() for c in REVIEW_CRITERIA}
    review_values = {a["key"]: {criteria[c]: [r["review"]["mean"][c] for r in a["runs"] if c in r["review"].get("mean", {})]
                                for c in REVIEW_CRITERIA} for a in agents}
    req_rows = [{**q, "by_agent": {a["key"]: [r["score"]["requirements"].get(q["id"], {}) for r in a["runs"]] for a in agents}}
                for q in reqs]
    req_rows = [q for q in req_rows if not all(res.get("passed") for rs in q["by_agent"].values() for res in rs)]  # Table 4
    # Under Table 4: why each run missed each requirement. A note from reading the failure by hand
    # (data/runs/<run>/score-notes.json, {"FR-11": "..."}) wins over the first line of the test's error.
    missed_notes = []
    for a in agents:
        for i, r in enumerate(a["runs"], 1):
            notes_file = r["dir"] / "score-notes.json"
            notes = json.loads(notes_file.read_text()) if notes_file.exists() else {}
            for q in req_rows:
                res = r["score"]["requirements"].get(q["id"], {})
                if not res.get("passed"):
                    error = next((ln.strip() for ln in (res.get("error") or "").splitlines() if ln.strip()), "no result")
                    missed_notes.append({"agent": a, "run": i, "id": q["id"], "name": q["name"],
                                         "note": notes.get(q["id"]) or re.sub(r"\x1b\[[0-9;]*m", "", error)[:200]})
    run_rows = [{"label": r["label"], "agent": agent_info(r["meta"]["agent"]), "minutes": r["meta"]["duration_min"],
                 "status": r["meta"]["status"], "tokens": tokens_k(r["meta"]), "passed": r["score"]["passed"],
                 "total": r["score"]["total"], "stats": r["stats"], "review": r["review"].get("mean", {}),
                 "reviews": {v: r["review"][v] for v in JUDGES["scorer"] if isinstance(r["review"].get(v), dict)},
                 "existing": r["score"].get("existing_tests", {})}
                for r in runs]
    counts = {a["key"]: a["n"] for a in agents}
    dates = [datetime.strptime(r["meta"]["run_id"][:8], "%Y%m%d") for r in runs] or [datetime.now()]
    review_template = review_prompt(  # Appendix C: the judges' prompt, with its three long inputs as placeholders
        bench, "⟨the agent's changes: git diff against the pinned commit⟩",
        spec="⟨the specification from Appendix B⟩",
        rules="⟨the full text of " + ", ".join(REVIEW_DOCS) + " at the pinned commit⟩",
    )
    return {
        "review_prompt": review_template,
        "bench": bench, "names": " and ".join(a["label"] for a in agents), "date": max(dates).strftime("%-d %B %Y"),
        "app": bench.app, "reqs": reqs, "groups": {n: sum(q["group"] == n for q in reqs) for n in REQ_GROUPS.values()},
        "agents": agents, "max_n": max(counts.values(), default=0), "runs": run_rows, "req_rows": req_rows, "n_reqs_all_met": len(reqs) - len(req_rows), "missed_notes": missed_notes,
        "unfinished": unfinished, "criteria": REVIEW_CRITERIA, "existing_tests": EXISTING_TESTS,
        "judges": JUDGES["scorer"], "judge_effort": JUDGE_EFFORT,
        "figures": {"met": Markup(figures.scores([a["key"] for a in agents], {a["key"]: a["met"] for a in agents if a["runs"]},
                                                 list(criteria.values()), review_values, counts, ylabel_a="Requirements met (%)",
                                                 ylabel_b="Code review (1–5)", fmt_a="{:.0f}"))},
    }
