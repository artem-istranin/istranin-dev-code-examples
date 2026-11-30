"""A benchmark = one folder in benchmarks/ with a benchmark.toml, validated into one of two kinds.

The contract every benchmark follows:

    data  ->  agent (in a sandbox)  ->  output  ->  judges & scoring  ->  report

Every benchmark.toml has the shared fields, plus the sections of its kind (anything else is an error):

    kind = "report" | "code"
    title = "..."                    # for the report
    description = "..."              # one sentence for the report's abstract
    citation = "..."                 # data source or library, cited in the report
    prompt = "task.md"               # what the agent is asked to do
    time_limit_min = 45
    [sandbox]                        # optional
    network = "open"                 # "open", "model-apis" (only the agents' own APIs) or "none"
    strip = []                       # files removed from the agent's workspace

kind = "report": the agent analyses read-only data and writes a report; model judges grade it.

    [inputs]                         # repo path -> path in the agent's workspace (read-only)
    "data/eda-sample" = "data"
    [output]
    report = "report.md"             # the file the judges read
    images = "plots/*.png"           # images the expensive scorer looks at
    [judging]
    golden = "golden.toml"           # golden answers for the cheap judge
    rubric = "rubric.md"             # how the expensive scorer rates the output
    metrics = ["correctness", ...]   # the rubric metrics (each scored 1-5)

kind = "code": the agent reviews and tests a real library with seeded bugs; its tests are run.

    [target]
    name = "sqlglot"                 # local clone in data/repos/<name>
    repo = "https://..."             # upstream git URL
    docs = "https://..."             # library documentation, linked from the report
    commit = "<full hash>"           # pinned: bugs are patches against exactly this commit
    package = "sqlglot"              # the library's source folder
    modules = ["sqlglot/..."]        # what the agent reviews
    cutoff = "2026-07-01"            # newest training cutoff of the agent models
    known_since = "2024-01-01"       # "old" code for the memorization probe
    bugs = "bugs/all.patch"          # applied to the pinned commit = the code the agent works on
    explain = "modules.md"           # optional: what the reviewed modules do, in plain words (for the report)
    [output]
    report = "REVIEW.md"             # the agent's written review
    tests = "tests/agent"            # where the agent's tests go; these are what gets scored

kind = "feature": the agent implements a specified feature in a real application; hidden tests and judges score it.

    spec = "SPEC.md"                 # the specification, given to the agent as SPEC.md
    [app]
    name = "rocket.chat"             # local clone in data/repos/<name>
    repo = "https://..."
    commit = "<full hash>"           # pinned
    image = "agent-eval-rocketchat"  # the app at `commit`, installed and built, plus the agents
    dockerfile = "docker/rocketchat/Dockerfile"
    [output]
    patch = "changes.patch"          # the agent's changes against the baseline commit
"""

import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from agent_eval.config import BENCHMARKS, ROOT


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)  # a typo in benchmark.toml fails loudly


class Sandbox(Strict):
    network: Literal["open", "model-apis", "none"] = "open"
    strip: list[str] = []


class BenchmarkBase(Strict):
    name: str
    folder: Path
    title: str
    short_title: str = ""  # for lists of benchmarks (the introduction page)
    description: str
    citation: str
    prompt: str           # the text of the prompt file
    time_limit_min: int
    sandbox: Sandbox = Sandbox()
    models: dict[str, str] = {}  # per-agent model for this benchmark only, e.g. {codex = "..."}; default: config.AGENTS


# ---------------------------------------------------------------- kind = "report"

class GoldenAnswer(Strict):
    id: str
    title: str
    aim: int
    kind: Literal["finding", "pitfall"]
    weight: int
    statement: str
    accept: str


class ReportOutput(Strict):
    report: str
    images: str = ""


class Judging(Strict):
    golden: list[GoldenAnswer]  # read from the golden file
    rubric: str                 # the text of the rubric file
    metrics: list[str]


class ReportBenchmark(BenchmarkBase):
    kind: Literal["report"]
    inputs: dict[Path, str]     # host path -> path inside the workspace
    output: ReportOutput
    judging: Judging


# ---------------------------------------------------------------- kind = "code"

class Target(Strict):
    name: str
    repo: str
    docs: str = ""
    commit: str
    package: str
    modules: list[str]
    cutoff: str
    model_cutoffs: dict[str, str] = {}  # agent key -> its model's published training data cutoff (for readers)
    known_since: str
    bugs: str
    explain: str = ""  # the text of the explain file: what the reviewed modules do, for readers of the report


class CodeOutput(Strict):
    report: str
    tests: str


class CodeBenchmark(BenchmarkBase):
    kind: Literal["code"]
    target: Target
    output: CodeOutput


# ---------------------------------------------------------------- kind = "feature"

class App(Strict):
    name: str
    repo: str
    docs: str = ""
    commit: str
    image: str     # sandbox image with the app at `commit`, installed and built
    dockerfile: str  # how that image is built, relative to the repo root (`agent-eval build <benchmark>`)


class FeatureOutput(Strict):
    patch: str     # the agent's changes against the baseline, written into the run's output folder


class FeatureBenchmark(BenchmarkBase):
    kind: Literal["feature"]
    app: App
    spec: str      # the text of the spec file, given to the agent as SPEC.md
    output: FeatureOutput


Benchmark = Annotated[ReportBenchmark | CodeBenchmark | FeatureBenchmark, Field(discriminator="kind")]


def load_benchmark(name: str) -> ReportBenchmark | CodeBenchmark | FeatureBenchmark:
    folder = BENCHMARKS / name
    cfg = tomllib.loads((folder / "benchmark.toml").read_text())
    # File references become their content, so the rest of the code never opens benchmark files itself.
    cfg.update(name=name, folder=folder, prompt=(folder / cfg["prompt"]).read_text())
    if "inputs" in cfg:
        cfg["inputs"] = {ROOT / host: inside for host, inside in cfg["inputs"].items()}
    if "spec" in cfg:
        cfg["spec"] = (folder / cfg["spec"]).read_text()
    if (target := cfg.get("target")) and "explain" in target:
        target["explain"] = (folder / target["explain"]).read_text()
    if judging := cfg.get("judging"):
        judging["golden"] = tomllib.loads((folder / judging["golden"]).read_text())["golden"]
        judging["rubric"] = (folder / judging["rubric"]).read_text()
    return TypeAdapter(Benchmark).validate_python(cfg)
