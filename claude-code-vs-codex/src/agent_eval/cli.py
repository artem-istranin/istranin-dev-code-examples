"""agent-eval: data -> agent (in a sandbox) -> output -> judges & scoring -> report

    agent-eval build                                  # build the sandbox image (once)
    agent-eval build feature-build                    # feature benchmarks: the app image (pinned source, built)
    agent-eval probe bug-hunt                         # code benchmarks: do the models know the library by heart?
    agent-eval run eda --repeats 3                    # agents produce output, one run after another
    agent-eval judge eda                              # judges score the output
    agent-eval report eda                             # a benchmark's paper: data/runs/eda.html
    agent-eval report                                 # the introduction to all benchmarks: data/runs/index.html
"""

import argparse
import json

from agent_eval.benchmark import CodeBenchmark, FeatureBenchmark, load_benchmark
from agent_eval.config import AGENTS, JUDGES, RUNS


def main() -> None:
    parser = argparse.ArgumentParser(prog="agent-eval", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    build = sub.add_parser("build", help="build the Docker sandbox image, or with a feature benchmark its app image")
    build.add_argument("benchmark", nargs="?")
    run = sub.add_parser("run", help="run agents on a benchmark, one run after another")
    run.add_argument("benchmark")
    run.add_argument("--agent", choices=list(AGENTS), action="append", help="default: all agents")
    run.add_argument("--repeats", type=int, default=1)
    judge = sub.add_parser("judge", help="score all runs of a benchmark that are not fully judged yet")
    judge.add_argument("benchmark")
    judge.add_argument("--again", action="store_true", help="ask every judge anew, also for runs that already have scores")
    probe = sub.add_parser("probe", help="memorization probe of a code benchmark's target library (one call per group and agent)")
    probe.add_argument("benchmark")
    probe.add_argument("--rescore", action="store_true", help="score the saved answers again, without asking the models")
    report = sub.add_parser("report", help="write a benchmark's paper; without a benchmark, the introduction to all")
    report.add_argument("benchmark", nargs="?")
    args = parser.parse_args()

    if args.cmd == "build" and args.benchmark:
        from agent_eval.sandbox import build_app_image
        build_app_image(load_benchmark(args.benchmark))

    elif args.cmd == "build":
        from agent_eval.sandbox import build_image
        build_image()

    elif args.cmd == "run":
        from agent_eval.runner import run_agent
        agents = args.agent or list(AGENTS)
        # Interleaved (claude, codex, claude, codex, ...) so no agent gets all the "early" or "late" slots.
        # Sequential, so runs never compete for CPU or rate limits.
        jobs = [agent for _ in range(args.repeats) for agent in agents]
        for i, agent in enumerate(jobs):
            n = len(list(RUNS.glob(f"*-{args.benchmark}-{agent}-*"))) + 1  # continue numbering: claude-2, claude-3, ...
            run_dir = run_agent(agent, args.benchmark, label=f"-{n}")
            status = json.loads((run_dir / "meta.json").read_text())["status"]
            if status != "ok":  # e.g. usage limit reached: stop instead of burning through the queue
                left = jobs[i + 1:]
                print(f"stopped: {run_dir.name} ended with '{status}'. Not started: {', '.join(left) or 'nothing'}")
                raise SystemExit(1)  # so `run && judge` does not score an unfinished run

    elif args.cmd == "judge" and isinstance(load_benchmark(args.benchmark), FeatureBenchmark):
        # feature benchmark: build the agent's changes and run the hidden acceptance tests (featurescore.py)
        # and two judges review the patch blind (review.json)
        from agent_eval.featurescore import review_run, score_run
        bench = load_benchmark(args.benchmark)
        for meta_file in sorted(RUNS.glob("*/meta.json")):
            run_dir = meta_file.parent
            meta = json.loads(meta_file.read_text())
            if meta["benchmark"] != args.benchmark:
                continue
            if meta["status"] not in ("ok", "timeout"):  # e.g. stopped by a usage limit: not a result
                print(f"skipping {run_dir.name}: {meta['status']}")
                continue
            if not (run_dir / "score.json").exists() or args.again:
                print(f"testing {run_dir.name} ...")
                r = score_run(bench, run_dir)
                print(r.get("error") or f"{r['passed']}/{r['total']} requirements met ({r['percent']}%)")
            review = json.loads((run_dir / "review.json").read_text()) if (run_dir / "review.json").exists() else {}
            if args.again or not review.get("mean") or any("error" in v for v in review.values() if isinstance(v, dict)):
                print(f"reviewing {run_dir.name} ...")
                r = review_run(bench, run_dir, again=args.again)
                print(r.get("error") or f"review: {r['mean']}")

    elif args.cmd == "judge" and isinstance(load_benchmark(args.benchmark), CodeBenchmark):
        # code benchmark: run the agent's tests against clean upstream and every seeded bug (testscore.py)
        from agent_eval.testscore import score_run
        bench = load_benchmark(args.benchmark)
        for meta_file in sorted(RUNS.glob("*/meta.json")):
            run_dir = meta_file.parent
            if json.loads(meta_file.read_text())["benchmark"] != args.benchmark:
                continue
            if (run_dir / "score.json").exists() and not args.again:
                continue
            print(f"scoring {run_dir.name} ...")
            r = score_run(bench, run_dir)
            print(r.get("error") or f"caught {r['caught']}/{r['bugs']} bugs ({r['detection']}%), "
                  f"{r['tests']} tests, {len(r['false_alarms'])} false alarms")

    elif args.cmd == "judge":
        from agent_eval.judge import is_complete, judge_run
        for meta_file in sorted(RUNS.glob("*/meta.json")):
            run_dir = meta_file.parent
            if json.loads(meta_file.read_text())["benchmark"] != args.benchmark:
                continue
            judge_file = run_dir / "judge.json"
            if judge_file.exists() and is_complete(json.loads(judge_file.read_text())) and not args.again:
                continue
            print(f"judging {run_dir.name} ...")
            result = judge_run(run_dir, again=args.again)
            missing = [f"{stage}/{v}" for stage in JUDGES for v in JUDGES[stage] if "error" in result.get(stage, {}).get(v, {})]
            print(result.get("summary"), f"| still missing: {', '.join(missing)}" if missing else "")

    elif args.cmd == "probe":
        from agent_eval.memorization import probe, rescore
        path = rescore(args.benchmark) if args.rescore else probe(load_benchmark(args.benchmark))
        data = json.loads(path.read_text())
        for r in data["results"]:
            print(f"{r['group']:8} {r['agent']:7}", r.get("error") or f"recall {r['mean']:.2f}, verbatim {r['verbatim']}/{len(r['scores'])}")

    elif args.cmd == "report":
        from agent_eval.report import build_intro, build_report
        print(build_report(args.benchmark) if args.benchmark else build_intro())
